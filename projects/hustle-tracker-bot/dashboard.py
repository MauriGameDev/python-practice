"""Public campaign dashboard with private member buttons. Register before client.run()."""
import sqlite3
import asyncio
import logging
from contextlib import closing
from datetime import date
from decimal import Decimal

import discord
import database as db


# SQLite stores whole cents. Convert only for display.
def money(cents):
    return f"${Decimal(cents) / 100:,.2f}"


def dates(row):
    return f'{row["week_start"]} to {row["week_ending"]}'


def load(owner, admin, public=False):
    # Keep the existing access rules for active members and the server owner.
    member = db.get_member(owner)
    if not admin and (not member or not member["is_active"]):
        raise ValueError("Active membership is required. Contact the server owner.")
    details = db.get_active_campaign_details()
    if not details:
        raise ValueError("There is no active campaign with a configured session.")
    now = db.current_central_time()
    periods = list(db.generate_reporting_periods(details))
    current = next((p for p in periods if p["week_start"] <= now.date().isoformat()
                    <= p["week_ending"]), None)
    # Public posts need only the campaign and dates. Skip all financial queries.
    if public:
        return None, details, current, [], {}, [], None

    # Load only the clicking member's history, newest submissions first.
    with closing(db.get_connection()) as con:
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute("""
            SELECT e.*, o.objective_text, o.objective_status
            FROM earnings e LEFT JOIN objectives o USING(earnings_id)
            WHERE e.member_id=? ORDER BY e.week_ending DESC, e.earnings_id DESC
        """, (str(owner),))]
    # Progress uses the current goal. Earnings history spans all sessions.
    session = {r["week_ending"]: r for r in rows if r["goal_id"] == details["goal_id"]}
    # The current week may still be in progress when the previous one opens.
    opened = [p for p in periods if p["opens_at"] <= now]
    latest = opened[-1] if opened else None
    status = "No check-in has opened yet."
    if latest:
        record = session.get(latest["week_ending"])
        if record:
            state = "Late" if record["is_late"] else "On time"
            status = f'{money(record["earnings_amount"])} • {state}'
        elif not member or not member["is_active"]:
            status = "Not enrolled"
        elif date.fromisoformat(latest["week_ending"]) < enrollment(member):
            status = "Before enrollment"
        else:
            status = "Missing" if now >= latest["late_at"] else "Pending"
        status = dates(latest) + "\n" + status
    elif periods:
        status += periods[0]["opens_at"].strftime(" Opens %b %d at %I:%M %p CT.")
    return member, details, current, rows, session, opened, status


# Convert SQLite's UTC join time to a Central calendar date.
def enrollment(member):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(member["joined_at"]).replace(
        tzinfo=timezone.utc).astimezone(ZoneInfo("America/Chicago")).date()


def render(data, page="Home"):
    member, details, current, rows, session, opened, status = data
    goal = details["goal_amount"]
    embed = discord.Embed(title="HustleTrack | Campaign Dashboard" if page == "Home"
                          else page, color=discord.Color.blue())
    embed.description = f'**{details["campaign_name"]} | {details["session_name"]}**'

    def field(name, value, inline=False):
        embed.add_field(name=name, value=value, inline=inline)

    if page == "Home":
        field("Weekly goal", money(goal), True)
        field("Campaign status", "🟢 Active", True)
        if current:
            field("Current week", dates(current))
        embed.set_footer(text="Choose a button below to see your own details privately.")
        # End public rendering before any personal fields are added.
        return embed

    if page in ("Earnings", "Progress"):
        if current:
            entry = session.get(current["week_ending"])
            amount = money(entry["earnings_amount"]) if entry else "No submission yet"
            field("Current week", dates(current) + "\n" + amount)
        field("Latest check-in", status)
    if page == "Earnings":
        lines = [f'{dates(r)} • **{money(r["earnings_amount"])}** • '
                 + ("Late" if r["is_late"] else "On time") for r in rows[:10]]
        field("Last 10 submissions • all sessions", "\n".join(lines) or "No earnings submitted yet.")
    elif page == "Progress":
        lines = []
        for p in opened[-10:]:
            r = session.get(p["week_ending"])
            end = p["week_ending"]
            if not r:
                if member and end >= enrollment(member).isoformat():
                    lines.append(f'{end}  No submission')
                continue
            amount = r["earnings_amount"]
            # Cap the bar at ten blocks while retaining the actual percentage.
            filled = min(10, amount * 10 // goal)
            bar = "█" * filled + "░" * (10 - filled)
            lines.append(f"{end} {bar} {money(amount)} ({amount*100//goal}%)")
        field("Week ending • weekly goal " + money(goal),
              "```\n" + "\n".join(lines) + "\n```" if lines else "No eligible check-ins yet.")
        embed.set_footer(text="Last 10 opened weeks in this session. Full bar = 100% or more.")
    elif page == "Objectives":
        items = [r for r in rows if r["objective_text"]][:6]
        if not items:
            field("Current objective", "No objectives submitted yet.")
        for i, r in enumerate(items):
            title = "Current" if i == 0 else "Previous"
            field(f'{title} • week ending {r["week_ending"]}',
                  discord.utils.escape_markdown(r["objective_text"])[:900] +
                  "\n" + r["objective_status"].replace("_", " ").title())
    elif page == "Profile":
        if member:
            field("Business name", discord.utils.escape_markdown(member["business_name"] or "Pending")[:1000])
            field("Business description", discord.utils.escape_markdown(member["business_description"] or "Pending")[:1000])
            if member["is_active"]:
                embed.set_footer(text="Use /add-business to update your profile.")
        else:
            field("Profile", "Enroll yourself to create a member profile.")
    return embed


class Dashboard(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)
        # Bind each page as a default argument so the buttons stay distinct.
        for i, (page, icon) in enumerate([("Earnings", "💵"), ("Progress", "📊"),
                                          ("Objectives", "📋"), ("Profile", "👤")]):
            button = discord.ui.Button(label="View " + page, emoji=icon,
                                       style=discord.ButtonStyle.secondary, row=i)

            async def show(interaction, selected=page):
                await display(interaction, selected)

            button.callback = show
            self.add_item(button)


async def display(interaction, page="Home"):
    """Publish the campaign overview or privately answer a button click."""
    if not interaction.guild:
        return await interaction.response.send_message(
            "Use this command in the server.", ephemeral=True
        )

    # Always use the person interacting, even if someone else posted /status.
    owner = interaction.user.id
    public = page == "Home"
    # A private deferral keeps errors private. A successful Home request
    # posts a separate public message after the membership check passes.
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        data = await asyncio.to_thread(
            load, owner, owner == interaction.guild.owner_id, public
        )
        embed = render(data, page)
        if public:
            await interaction.channel.send(
                embed=embed, view=Dashboard(),
                allowed_mentions=discord.AllowedMentions.none()
            )
        else:
            # Edit only the private response, leaving the shared post intact.
            return await interaction.edit_original_response(embed=embed)
    except ValueError as exc:
        return await interaction.edit_original_response(content=str(exc))
    except discord.Forbidden:
        return await interaction.edit_original_response(
            content="Check the bot's channel permissions for sending messages and embeds."
        )
    except Exception:
        logging.getLogger("discord.hustletrack").exception("Dashboard failed")
        return await interaction.edit_original_response(
            content="Unable to load the dashboard. Please tell the administrator."
        )

    # Remove the private loading indicator once the public post succeeds.
    await interaction.delete_original_response()


# Register once before client.run() so setup_hook can sync the command.
def register_dashboard(client, guild, channel_id):
    @client.tree.command(name="status", guild=guild,
                         description="Post the public HustleTrack campaign dashboard.")
    async def status(interaction: discord.Interaction):
        if interaction.channel_id != channel_id:
            return await interaction.response.send_message(
                f"Please use this command in <#{channel_id}>.", ephemeral=True)
        await display(interaction)
