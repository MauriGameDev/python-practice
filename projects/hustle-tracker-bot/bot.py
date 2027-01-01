import os
import discord

from discord import app_commands
from dotenv import load_dotenv
from checkins import register_checkins
from weekly import start_weekly
from dashboard import register_dashboard

from database import (
    get_member,
    get_active_campaign_details,
    reserve_announcement,
    mark_announcement_sent,
    release_announcement
)

from ui import (
    create_checkin_embed,
    create_campaign_announcement,
    CheckinView,
    AdminConfigurationView,
    BusinessProfileModal,
    CampaignAnnouncementView,
    is_admin
)


# Load configuration
load_dotenv()

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])
CHANNEL_ID = int(os.environ["CHANNEL_ID"])

GUILD = discord.Object(id=GUILD_ID)


# Create bot class
class HustleTrack(discord.Client):

    def __init__(self):
        super().__init__(
            intents=discord.Intents.default()
        )

        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):

        # Register persistent announcement controls
        self.add_view(CampaignAnnouncementView())
        
         # Start automated weekly check-ins
        start_weekly(self, GUILD_ID, CHANNEL_ID)

        # Synchronize slash commands
        commands = await self.tree.sync(guild=GUILD)

        print(f"Synced {len(commands)} slash command(s).")

        # Display registered slash commands
        for command in commands:
            print(f" - /{command.name}")


# Create bot instance
client = HustleTrack()

# Register weekly earnings submission command
register_checkins(client, GUILD, CHANNEL_ID)

# Register member dashboard command
register_dashboard(client, GUILD, CHANNEL_ID)


# Connection event
@client.event
async def on_ready():

    print(f"Logged in as {client.user}")
    print("HustleTrack is Online")


# Ping slash command
@client.tree.command(
    name="ping",
    description="Check if HustleTrack is online.",
    guild=GUILD
)
async def ping(interaction: discord.Interaction):

    # Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        "HustleTrack is online and ready!"
    )


# Preview slash command
@client.tree.command(
    name="preview",
    description="Preview the HustleTrack interface.",
    guild=GUILD
)
async def preview(interaction: discord.Interaction):

    # Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    # Create check-in preview
    embed = create_checkin_embed()

    await interaction.response.send_message(
        embed=embed,
        view=CheckinView(timeout=300),
        ephemeral=True
    )


# Administrator campaign configuration
@client.tree.command(
    name="create-campaign",
    description="Configure the HustleTrack campaign.",
    guild=GUILD
)
async def create_campaign(
    interaction: discord.Interaction
):

    # Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    # Verify administrator permissions
    if not is_admin(interaction):
        await interaction.response.send_message(
            "You do not have administrator access.",
            ephemeral=True
        )
        return

    # Acknowledge the interaction
    await interaction.response.defer(ephemeral=True)

    # Create administrator dashboard
    embed = discord.Embed(
        title="HustleTrack | Campaign Configuration",
        description="Select a configuration option.",
        color=discord.Color.blue()
    )

    # Display administrator dashboard
    await interaction.edit_original_response(
        embed=embed,
        view=AdminConfigurationView(timeout=300)
    )


# Member business profile configuration
@client.tree.command(
    name="add-business",
    description="Add or update your business information.",
    guild=GUILD
)
async def add_business(
    interaction: discord.Interaction
):

    # Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    # Retrieve the requesting member
    member = get_member(interaction.user.id)

    # Verify active membership
    if member is None or member["is_active"] != 1:
        await interaction.response.send_message(
            "Please contact an administrator to enroll in HustleTrack.",
            ephemeral=True
        )
        return

    # Display business profile form
    await interaction.response.send_modal(
        BusinessProfileModal(member)
    )


# Campaign launch announcement
@client.tree.command(
    name="announce",
    description="Preview or publish the campaign launch announcement.",
    guild=GUILD
)
@app_commands.describe(
    publish="Publish the announcement to everyone."
)
async def announce(
    interaction: discord.Interaction,
    publish: bool = False
):

    # Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    # Verify administrator permissions
    if not is_admin(interaction):
        await interaction.response.send_message(
            "You do not have administrator access.",
            ephemeral=True
        )
        return

    # Acknowledge interaction
    await interaction.response.defer(ephemeral=True)

    # Retrieve active campaign, session and goal
    details = get_active_campaign_details()

    # Verify active configuration exists
    if details is None:
        await interaction.edit_original_response(
            content=(
                "No active campaign and configured "
                "session were found."
            )
        )
        return

    # Create campaign announcement
    embed = create_campaign_announcement(details)

    # Private administrator preview
    if not publish:
        await interaction.edit_original_response(
            content="Announcement Preview - Not Published",
            embed=embed,
            view=CampaignAnnouncementView()
        )
        return

    # Retrieve Discord channel
    channel = interaction.channel

    # Verify channel type
    if not isinstance(channel, discord.TextChannel):
        await interaction.edit_original_response(
            content="A server text channel is required."
        )
        return

    # Verify bot permissions
    permissions = channel.permissions_for(
        interaction.guild.me
    )

    if not (
        permissions.view_channel
        and permissions.send_messages
        and permissions.embed_links
        and permissions.mention_everyone
    ):
        await interaction.edit_original_response(
            content=(
                "HustleTrack requires View Channel, "
                "Send Messages, Embed Links and "
                "Mention Everyone permissions."
            )
        )
        return

    # Reserve announcement to prevent duplicates
    reserved = reserve_announcement(
        details["campaign_id"],
        details["session_id"]
    )

    # Verify announcement has not already been published
    if not reserved:
        await interaction.edit_original_response(
            content=(
                "This campaign announcement has already "
                "been published or is awaiting confirmation."
            )
        )
        return

    # Publish public campaign announcement
    try:
        message = await channel.send(
            content="@everyone",
            embed=embed,
            view=CampaignAnnouncementView(),
            allowed_mentions=discord.AllowedMentions(
                everyone=True,
                users=False,
                roles=False,
                replied_user=False
            )
        )

    # Handle Discord permission errors
    except discord.Forbidden:
        release_announcement(details["campaign_id"])

        await interaction.edit_original_response(
            content=(
                "Discord rejected the announcement. "
                "Check HustleTrack's permissions."
            )
        )
        return

    # Handle unexpected delivery errors
    except Exception as error:
        print(f"Announcement delivery error: {error}")

        await interaction.edit_original_response(
            content=(
                "Delivery could not be confirmed. "
                "Check the channel before attempting recovery."
            )
        )
        return

    # Record successful announcement in database
    try:
        mark_announcement_sent(
            details["campaign_id"],
            message.id
        )

    except Exception as error:
        print(f"Announcement database error: {error}")

        await interaction.edit_original_response(
            content=(
                "Announcement published, but its database "
                "record could not be updated. "
                "Do not publish again."
            )
        )
        return

    # Confirm publication privately
    await interaction.edit_original_response(
        content="Campaign announcement published successfully."
    )


# Start the application
if __name__ == "__main__":
    client.run(TOKEN)