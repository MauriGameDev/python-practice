import os
import discord

from discord import app_commands
from dotenv import load_dotenv
from database import get_member

from ui import (
    create_checkin_embed,
    CheckinView,
    AdminConfigurationView,
    BusinessProfileModal,
    is_admin
)

#Load configuration
load_dotenv()

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])
CHANNEL_ID = int(os.environ["CHANNEL_ID"])

GUILD = discord.Object(id=GUILD_ID)

#Create bot Class
class HustleTrack(discord.Client):
    def __init__(self):
        super().__init__(
            intents=discord.Intents.default()
        )
        
        self.tree = app_commands.CommandTree(self)
        
    async def setup_hook(self):
        commands = await self.tree.sync(guild=GUILD)
        
        print(f"Synced {len(commands)} slash command(s).")
        
# Create bot instance
client = HustleTrack()

#connection event
@client.event
async def on_ready():
    
    print(f"Logged in as {client.user}")
    print("HustleTrack is Online")
    

#ping slash command
@client.tree.command(
    name="ping",
    description="Check if HustleTrack is Online.",
    guild=GUILD
)

async def ping(interaction: discord.Interaction):
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        
        return
    
    await interaction.response.send_message(
        "HustleTrack is online and ready!"
    )
    
#Preview slash command
@client.tree.command(
    name="preview",
    description="Preview the HustleTrack interface",
    guild=GUILD
)

async def preview(interaction: discord.Interaction):
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return
    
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

    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return

    if not is_admin(interaction):
        await interaction.response.send_message(
            "You do not have administrator access.",
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title="HustleTrack | Campaign Configuration",
        description="Select a configuration option.",
        color=discord.Color.blue()
    )

    await interaction.response.send_message(
        embed=embed,
        view=AdminConfigurationView(timeout=300),
        ephemeral=True
    )

#Member business profile configuration
@client.tree.command(
    name="add-business",
    description="Add or update your business information.",
    guild=GUILD
)

async def add_business(interaction: discord.Interaction):
    #Validate channel
    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            f"Please use this command in <#{CHANNEL_ID}>.",
            ephemeral=True
        )
        return
    
    #Retrieve the requesting member
    member = get_member(interaction.user.id)
    
    #Verify active membership
    if member is None or member["is_active"] != 1:
        await interaction.response.send_message(
            "Please contact an administrator to enroll in HustleTrack.",
            ephemeral=True
        )
        return
    
    #Display business profile form
    await interaction.response.send_modal(
        BusinessProfileModal(member)
    )

#Start the Application
if __name__ == "__main__":
    client.run(TOKEN)