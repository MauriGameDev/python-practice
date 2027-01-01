"""HustleTrack weekly reminders. Running this file directly only prints a preview."""
import asyncio
import logging
from contextlib import closing
from decimal import Decimal

import discord
from discord.ext import tasks

import database as db
from checkins import open_checkin

log = logging.getLogger("discord.hustletrack.weekly")


class WeeklyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Submit Earnings", style=discord.ButtonStyle.primary,
                       custom_id="hustletrack:weekly:submit:v1")
    async def submit(self, interaction: discord.Interaction, button: discord.ui.Button):
        await open_checkin(interaction)


def due(details, now):
    if not details or details["checkin_frequency"] != "weekly":
        return None
    return next((p for p in db.generate_reporting_periods(details)
                 if p["opens_at"] <= now < p["late_at"]), None)


def announcement(details, period):
    goal = Decimal(details["goal_amount"]) / 100
    embed = discord.Embed(
        title="Weekly Hustle Check-in",
        description=f'{details["campaign_name"]} | {details["session_name"]}',
        color=discord.Color.blue())
    embed.add_field(name="Reporting period",
                    value=f'{period["week_start"]} through {period["week_ending"]}',
                    inline=False)
    embed.add_field(name="Weekly goal", value=f"${goal:,.2f}")
    embed.add_field(name="Due by", value=period["opens_at"].strftime("%b %d, %Y") +
                    " at 11:59 PM Central")
    embed.set_footer(text="Submit earnings and your objective privately here or use /submit-earnings.")
    return embed


def key(details, period):
    return (details["campaign_id"], details["session_id"],
            "weekly_checkin:" + period["week_ending"])


def record(identity, action, message_id=None):
    with closing(db.get_connection()) as con, con:
        if action == "claim":
            result = con.execute("""
                INSERT INTO announcements(campaign_id,session_id,announcement_type,status)
                VALUES (?,?,?,'pending')
                ON CONFLICT(campaign_id,announcement_type) DO NOTHING
            """, identity)
        elif action == "release":
            result = con.execute("""
                DELETE FROM announcements WHERE campaign_id=? AND session_id=?
                AND announcement_type=? AND status='pending'
            """, identity)
        elif action == "sent" and message_id is not None:
            result = con.execute("""
                UPDATE announcements SET message_id=?,sent_at=CURRENT_TIMESTAMP,status='sent'
                WHERE campaign_id=? AND session_id=? AND announcement_type=? AND status='pending'
            """, (str(message_id), *identity))
        else:
            raise ValueError("Invalid announcement action")
        return result.rowcount == 1


async def publish_if_due(channel):
    details = await asyncio.to_thread(db.get_active_campaign_details)
    period = due(details, db.current_central_time())
    if not period:
        return
    identity = key(details, period)
    embed = announcement(details, period)
    view = WeeklyView()
    if not await asyncio.to_thread(record, identity, "claim"):
        return
    try:
        message = await channel.send(
            content="@everyone",
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions(
                everyone=True,
                users=False,
                roles=False,
                replied_user=False
            )
        )
    except (discord.Forbidden, discord.NotFound):
        await asyncio.to_thread(record, identity, "release")
        raise
    except Exception:
        log.exception("Delivery uncertain for %s. Check Discord before clearing pending.", identity)
        return
    try:
        if not await asyncio.to_thread(record, identity, "sent", message.id):
            raise RuntimeError("Missing reservation")
    except Exception:
        log.exception("Message %s already posted. Verify pending row %s.", message.id, identity)
        return
    log.info("Posted weekly check-in %s, message %s", identity, message.id)


def start_weekly(client, guild_id, channel_id):
    if getattr(client, "weekly_loop", None) is not None:
        return
    client.add_view(WeeklyView())

    @tasks.loop(seconds=60)
    async def weekly_loop():
        if not client.is_ready():
            return
        try:
            channel = client.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild_id:
                log.error("Cannot access configured weekly text channel. Check CHANNEL_ID and GUILD_ID.")
                return
            await publish_if_due(channel)
        except Exception:
            log.exception("Weekly check-in failed. Check channel permissions and database.")

    @weekly_loop.before_loop
    async def wait_for_bot():
        await client.wait_until_ready()
        log.info("Weekly check-in scheduler ready")

    client.weekly_loop = weekly_loop
    weekly_loop.start()


if __name__ == "__main__":
    details = db.get_active_campaign_details()
    now = db.current_central_time()
    with closing(db.get_connection()) as con:
        con.execute("SELECT announcement_type, status, message_id FROM announcements LIMIT 0")
    if not details:
        print("No active session found.")
    else:
        period = next((p for p in db.generate_reporting_periods(details)
                       if now < p["late_at"]), None)
        if period:
            print("Preview only. No Discord message sent.")
            print(details["campaign_name"], details["session_name"])
            print("Reporting:", period["week_start"], "through", period["week_ending"])
            print("Opens:", period["opens_at"].isoformat())
            print("Late from:", period["late_at"].isoformat())
            print("Weekly goal: ${:,.2f}".format(Decimal(details["goal_amount"]) / 100))
        else:
            print("No remaining reporting periods.")
