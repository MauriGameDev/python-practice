"""HustleTrack weekly submissions. Requires Phase 8.2 database.py."""
import asyncio
import logging
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
import database as db

CENTRAL = ZoneInfo("America/Chicago")
log = logging.getLogger(__name__)


def parse_cents(text):
    value = text.strip().removeprefix("$")
    if not re.fullmatch(r"[0-9]{1,17}(?:[.][0-9]{1,2})?", value):
        raise ValueError("Enter $0.00 or more, with up to two decimal places.")
    cents = int(Decimal(value) * 100)
    if cents > 2**63 - 1:
        raise ValueError("Amount exceeds the database limit.")
    return cents


def prompt(cents, goal):
    if cents >= goal:
        return "next_level", "What is your next objective to go to the next level?"
    return "meet_goal", "What is your next objective to meet the goal?"


def available(member_id):
    member = db.get_member(member_id)
    if not member or not member["is_active"]:
        raise ValueError("Active enrollment is required.")
    return db.get_available_reporting_periods(member_id)


def save_checkin(member_id, period, cents, objective):
    objective = objective.strip()
    if not objective or len(objective) > 500:
        raise ValueError("Enter an objective of 1–500 characters or N/A.")
    if type(cents) is not int or not 0 <= cents <= 2**63 - 1:
        raise ValueError("Invalid earnings amount.")
    with closing(db.get_connection()) as con, con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN IMMEDIATE")
        now = db.current_central_time()
        today = now.date().isoformat()
        row = con.execute("""
            SELECT s.*, g.goal_amount, m.joined_at
            FROM goals g JOIN sessions s ON s.session_id=g.session_id
            JOIN campaigns c ON c.campaign_id=s.campaign_id
            JOIN members m ON m.member_id=?
            WHERE g.goal_id=? AND m.is_active=1 AND s.is_locked=1
            AND ? BETWEEN s.session_start AND s.session_end
            AND ? BETWEEN c.start_date AND c.end_date
        """, (str(member_id), period["goal_id"], today, today)).fetchone()
        if not row or row["goal_amount"] != period["goal_amount"]:
            raise ValueError("Membership, session or goal changed. Reopen /submit-earnings.")
        week = next((w for w in db.generate_reporting_periods(dict(row))
                     if w["week_ending"] == period["week_ending"]), None)
        joined = datetime.fromisoformat(row["joined_at"]).replace(
            tzinfo=timezone.utc).astimezone(CENTRAL).date()
        if (not week or now < week["opens_at"]
                or date.fromisoformat(week["week_ending"]) < joined):
            raise ValueError("This week is unavailable.")
        late = int(now >= week["late_at"])
        result = con.execute("""
            INSERT INTO earnings
                (member_id, goal_id, week_start, week_ending, earnings_amount, is_late)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(member_id, week_ending) DO NOTHING
        """, (str(member_id), period["goal_id"], week["week_start"],
              week["week_ending"], cents, late))
        if result.rowcount != 1:
            raise ValueError("You already submitted for this week.")
        kind, question = prompt(cents, row["goal_amount"])
        status = "not_applicable" if objective.upper() == "N/A" else "pending"
        con.execute("""
            INSERT INTO objectives
                (earnings_id, prompt_type, prompt_text, objective_text, objective_status)
            VALUES (?, ?, ?, ?, ?)
        """, (result.lastrowid, kind, question, objective, status))
    return "Late" if late else "On time"


class ObjectiveModal(discord.ui.Modal, title="Weekly objective"):
    def __init__(self, owner, period, cents):
        super().__init__(timeout=600)
        self.owner, self.period, self.cents = owner, period, cents
        self.answer = discord.ui.TextInput(
            style=discord.TextStyle.paragraph, required=True, max_length=500,
            placeholder="Enter your objective or N/A")
        self.add_item(discord.ui.Label(
            text="Your next objective",
            description=prompt(cents, period["goal_amount"])[1],
            component=self.answer))

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True)
        if interaction.user.id != self.owner:
            await interaction.edit_original_response(content="Open your own check-in.")
            return
        try:
            status = await asyncio.to_thread(
                save_checkin, self.owner, self.period, self.cents, self.answer.value)
            message = (f"**Check-in saved • {status}**\n"
                       f'{self.period["week_start"]} through {self.period["week_ending"]}\n'
                       f"Earnings: ${Decimal(self.cents)/100:,.2f}\nObjective saved.")
        except ValueError as error:
            message = str(error)
        except sqlite3.Error:
            log.exception("Check-in transaction failed")
            message = "Unable to save the check-in. Please retry or contact the administrator."
        await interaction.edit_original_response(content=message)


class AmountModal(discord.ui.Modal, title="Weekly earnings"):
    def __init__(self, owner, period):
        super().__init__(timeout=600)
        self.owner, self.period = owner, period
        self.amount = discord.ui.TextInput(placeholder="90.00", max_length=21)
        self.add_item(discord.ui.Label(
            text=f'{period["week_start"]} to {period["week_ending"]} ($)',
            component=self.amount))

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message("Open your own check-in.", ephemeral=True)
        try:
            cents = parse_cents(self.amount.value)
        except ValueError as error:
            return await interaction.response.send_message(str(error), ephemeral=True)
        view = discord.ui.View(timeout=600)
        button = discord.ui.Button(label="Enter Objective", style=discord.ButtonStyle.primary)

        async def proceed(click):
            if click.user.id != self.owner:
                return await click.response.send_message("Open your own check-in.", ephemeral=True)
            await click.response.send_modal(ObjectiveModal(self.owner, self.period, cents))

        button.callback = proceed
        view.add_item(button)
        await interaction.response.send_message(
            f'Week ending **{self.period["week_ending"]}** • ${Decimal(cents)/100:,.2f}\n'
            f'{prompt(cents, self.period["goal_amount"])[1]}\n'
            "Nothing is saved until you submit your objective.",
            ephemeral=True, view=view)


async def open_checkin(interaction):
    """Shared entry point for the command and a future scheduled button."""
    await interaction.response.defer(ephemeral=True)
    owner = interaction.user.id
    try:
        periods = await asyncio.to_thread(available, owner)
    except ValueError as error:
        return await interaction.edit_original_response(content=str(error))
    except sqlite3.Error:
        log.exception("Could not load check-in periods")
        return await interaction.edit_original_response(content="Unable to load reporting weeks.")
    if not periods:
        return await interaction.edit_original_response(
            content="No open, unsubmitted weeks are available in the active session.")
    # Each option carries the actual week ending, even if another submission is saved.
    view = discord.ui.View(timeout=600)
    for index in range(0, len(periods), 25):
        group = periods[index:index+25]
        menu = discord.ui.Select(
            placeholder=f"Choose a week ({index+1}–{index+len(group)})",
            options=[discord.SelectOption(
                label=f'{p["week_start"]} to {p["week_ending"]}',
                value=p["week_ending"], description="Late" if p["is_late"] else "Open")
                for p in group])

        async def choose(click, select=menu):
            if click.user.id != owner:
                return await click.response.send_message("Open your own check-in.", ephemeral=True)
            selected = next(p for p in periods if p["week_ending"] == select.values[0])
            await click.response.send_modal(AmountModal(owner, selected))

        menu.callback = choose
        view.add_item(menu)
    await interaction.edit_original_response(content="Select your reporting week.", view=view)


def register_checkins(client, guild, channel_id):
    @client.tree.command(name="submit-earnings", guild=guild,
                         description="Submit weekly earnings and an objective privately.")
    async def submit_earnings(interaction: discord.Interaction):
        if interaction.channel_id != channel_id:
            return await interaction.response.send_message(
                f"Please use this command in <#{channel_id}>.", ephemeral=True)
        await open_checkin(interaction)
