import discord
import re

from decimal import Decimal

#Create the weekly check-in embed
def create_checkin_embed():
    embed = discord.Embed(
        title="Weekly Hustle Check-in",
        description="It's time to report your weekly earnings!",
        color=discord.Color.blue()
    )
    
    embed.add_field(
        name="Campaign",
        value="2027 Hustle Campaign",
        inline=True
    )
    embed.add_field(
        name="Session",
        value="Q1",
        inline=True
    )
    
    embed.add_field(
        name="Weekly Goal",
        value="$100.00",
        inline=False
    )
    
    embed.set_footer(
        text="HustleTrack | UI Preview"
    )
    
    return embed

#Collect member earnings
class EarningsModal(discord.ui.Modal, title="Weekly Earnings"):
    
    earnings = discord.ui.Label(
        text="How much did you earn?",
        component=discord.ui.TextInput(
            placeholder="Enter amount, e.g. 90.00",
            required=True,
            max_length=20
        )
    )

async def on_submit(self, interaction: discord.Interaction):
    
    amount_text = self.earnings.component.value.strip()
    amount_text = amount_text.removeprefix("$")
    
    #validate monetary input
    if not re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?", amount_text):
        await interaction.response.send_message(
            "Please enter a valid amount of $0.00 or greater.",
            ephemeral=True
        )
        return
    
    amount = Decimal(amount_text)
    goal = Decimal("100.00")
    
    #Determine which objective question to display
    if amount >= goal:
        question = "What is your next objective to go to the next level?"
    else:
        question = "What is your next objective to meet the goal?"
        
    await interaction.response.send_message(
        f"**Weekly Goal:** ${amount:,.2f} / ${goal:,.2f}\n\n"
        f"{question}",
        ephemeral=True
    )
    
    
#Interactive check-in buttons
class CheckinView(discord.ui.View):
    
    @discord.ui.button(
        label="Submit Earnings",
        style=discord.ButtonStyle.primary
    )
    async def submit_earnings(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        await interaction.response.send_modal(EarningsModal())