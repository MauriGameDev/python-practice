import discord
import re

from decimal import Decimal
from database import (
    add_member,
    remove_member,
    get_members,
    update_business,
    campaign_today,
    save_campaign,
    get_campaigns
)


# Create the weekly check-in embed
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


# Collect member earnings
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

        # Validate monetary input
        if not re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?", amount_text):
            await interaction.response.send_message(
                "Please enter a valid amount of $0.00 or greater.",
                ephemeral=True
            )
            return

        amount = Decimal(amount_text)
        goal = Decimal("100.00")

        # Determine which objective question to display
        if amount >= goal:
            question = "What is your next objective to go to the next level?"
        else:
            question = "What is your next objective to meet the goal?"

        await interaction.response.send_message(
            f"**Weekly Goal:** ${amount:,.2f} / ${goal:,.2f}\n\n"
            f"{question}",
            ephemeral=True
        )


# Interactive check-in buttons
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
        await interaction.response.send_modal(
            EarningsModal()
        )


# Verify administrator permissions
def is_admin(interaction: discord.Interaction):
    return (
        interaction.guild is not None
        and interaction.user.id == interaction.guild.owner_id
    )


# Restrict administrator interfaces
class AdminView(discord.ui.View):

    async def interaction_check(
        self,
        interaction: discord.Interaction
    ):
        if not is_admin(interaction):
            await interaction.response.send_message(
                "You do not have administrator access.",
                ephemeral=True
            )
            return False

        return True


# Select a Discord member
class MemberSelect(discord.ui.UserSelect):

    def __init__(self, action):
        super().__init__(
            placeholder="Select a Discord member",
            min_values=1,
            max_values=1
        )

        self.action = action

    async def callback(self, interaction: discord.Interaction):

        member = self.values[0]

        # Prevent bots from being enrolled
        if member.bot:
            await interaction.response.send_message(
                "Bots cannot participate in HustleTrack.",
                ephemeral=True
            )
            return

        # Add or reactivate a member
        if self.action == "add":

            if not isinstance(member, discord.Member):
                await interaction.response.send_message(
                    "Please select a member of this server.",
                    ephemeral=True
                )
                return

            add_member(
                member.id,
                member.display_name
            )

            message = f"{member.display_name} has been enrolled."

        # Remove a participating member
        else:

            removed = remove_member(member.id)

            if removed:
                message = f"{member.display_name} has been removed."
            else:
                message = "This member is not currently enrolled."

        await interaction.response.send_message(
            message,
            ephemeral=True
        )


# Container for the member selection menu
class MemberSelectionView(AdminView):

    def __init__(self, action):
        super().__init__(timeout=300)

        self.add_item(
            MemberSelect(action)
        )


# Administrator member management interface
class MemberManagementView(AdminView):

    # Add members button
    @discord.ui.button(
        label="Add Members",
        style=discord.ButtonStyle.success
    )
    async def add_members(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        await interaction.response.send_message(
            "Select a member to enroll.",
            view=MemberSelectionView("add"),
            ephemeral=True
        )

    # Remove members button
    @discord.ui.button(
        label="Remove Members",
        style=discord.ButtonStyle.danger
    )
    async def remove_members(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        await interaction.response.send_message(
            "Select a member to remove.",
            view=MemberSelectionView("remove"),
            ephemeral=True
        )

    # View members button
    @discord.ui.button(
        label="View Members",
        style=discord.ButtonStyle.primary
    )
    async def view_members(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        members = get_members()

        if not members:
            await interaction.response.send_message(
                "No members have been registered.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Registered Members",
            color=discord.Color.blue()
        )

        for member in members[:25]:

            status = (
                "Active" if member["is_active"] == 1
                else "Inactive"
            )

            embed.add_field(
                name=member["display_name"],
                value=status,
                inline=False
            )

        embed.set_footer(
            text=(
                f"Showing {min(len(members), 25)} "
                f"of {len(members)} members"
            )
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )


# Collect and update member business information
class BusinessProfileModal(
    discord.ui.Modal,
    title="Business Profile"
):

    def __init__(self, member):
        super().__init__()

        business_name = member["business_name"]
        business_description = member["business_description"]

        self.name_input = discord.ui.TextInput(
            placeholder="Enter your business name",
            default=None if business_name == "Pending" else business_name,
            required=True,
            max_length=100
        )

        self.description_input = discord.ui.TextInput(
            placeholder="Briefly describe your business",
            default=None if business_description == "Pending" else business_description,
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=500
        )

        self.add_item(
            discord.ui.Label(
                text="Business Name",
                component=self.name_input
            )
        )

        self.add_item(
            discord.ui.Label(
                text="Business Description",
                component=self.description_input
            )
        )

    async def on_submit(self, interaction: discord.Interaction):

        business_name = self.name_input.value.strip()
        business_description = self.description_input.value.strip()

        # Validate and save business information
        try:
            updated = update_business(
                interaction.user.id,
                business_name,
                business_description
            )

        except ValueError as error:
            await interaction.response.send_message(
                str(error),
                ephemeral=True
            )
            return

        # Verify membership is still active
        if not updated:
            await interaction.response.send_message(
                "Your membership is not active.",
                ephemeral=True
            )
            return

        # Confirm profile update
        await interaction.response.send_message(
            "Your business profile has been updated successfully.",
            ephemeral=True
        )


# Campaign configuration form
class CampaignModal(
    discord.ui.Modal,
    title="Campaign Configuration"
):

    def __init__(self, campaign=None):
        super().__init__()

        self.campaign = campaign

        # Campaign name input
        self.name_input = discord.ui.TextInput(
            placeholder="Enter campaign name",
            default=campaign["campaign_name"] if campaign else None,
            required=True,
            max_length=100
        )

        # Campaign start date input
        self.start_input = discord.ui.TextInput(
            placeholder="YYYY-MM-DD",
            default=campaign["start_date"] if campaign else None,
            required=True,
            max_length=10
        )

        # Campaign end date input
        self.end_input = discord.ui.TextInput(
            placeholder="YYYY-MM-DD",
            default=campaign["end_date"] if campaign else None,
            required=True,
            max_length=10
        )

        # Campaign name label
        self.add_item(
            discord.ui.Label(
                text="Campaign Name",
                component=self.name_input
            )
        )

        # Campaign start date label
        self.add_item(
            discord.ui.Label(
                text="Start Date",
                component=self.start_input
            )
        )

        # Campaign end date label
        self.add_item(
            discord.ui.Label(
                text="End Date",
                component=self.end_input
            )
        )

    async def on_submit(
        self,
        interaction: discord.Interaction
    ):

        # Verify administrator permissions
        if not is_admin(interaction):
            await interaction.response.send_message(
                "You do not have administrator access.",
                ephemeral=True
            )
            return

        # Retrieve campaign ID when modifying a campaign
        campaign_id = (
            self.campaign["campaign_id"]
            if self.campaign else None
        )

        # Validate and save campaign information
        try:
            saved_id = save_campaign(
                campaign_name=self.name_input.value,
                start_date=self.start_input.value,
                end_date=self.end_input.value,
                created_by=interaction.user.id,
                campaign_id=campaign_id
            )

        except ValueError as error:
            await interaction.response.send_message(
                str(error),
                ephemeral=True
            )
            return

        # Determine confirmation message
        message = (
            "Campaign updated successfully."
            if self.campaign
            else "Campaign created successfully."
        )

        # Confirm campaign configuration
        await interaction.response.send_message(
            f"{message}\nCampaign ID: {saved_id}",
            ephemeral=True
        )


# Select an existing campaign for modification
class CampaignSelect(discord.ui.Select):

    def __init__(self, campaigns):

        self.campaigns = {
            str(campaign["campaign_id"]): campaign
            for campaign in campaigns
        }

        options = [
            discord.SelectOption(
                label=campaign["campaign_name"][:100],
                value=str(campaign["campaign_id"]),
                description=(
                    f'{campaign["start_date"]} to '
                    f'{campaign["end_date"]}'
                )
            )
            for campaign in campaigns
        ]

        super().__init__(
            placeholder="Select a campaign",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(
        self,
        interaction: discord.Interaction
    ):

        campaign = self.campaigns[self.values[0]]

        # Prevent modifying a started campaign
        if campaign["start_date"] <= campaign_today():
            await interaction.response.send_message(
                "Campaign configuration is locked.",
                ephemeral=True
            )
            return

        await interaction.response.send_modal(
            CampaignModal(campaign)
        )


# Container for campaign selection
class CampaignSelectionView(AdminView):

    def __init__(self, campaigns):
        super().__init__(timeout=300)

        self.add_item(
            CampaignSelect(campaigns)
        )


# Administrator campaign management interface
class CampaignManagementView(AdminView):

    # Create campaign button
    @discord.ui.button(
        label="Create Campaign",
        style=discord.ButtonStyle.success
    )
    async def create_campaign(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        await interaction.response.send_modal(
            CampaignModal()
        )

    # Modify campaign button
    @discord.ui.button(
        label="Modify Campaign",
        style=discord.ButtonStyle.primary
    )
    async def modify_campaign(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        today = campaign_today()

        # Retrieve campaigns that have not started
        campaigns = [
            campaign
            for campaign in get_campaigns()
            if campaign["start_date"] > today
        ]

        # Verify unlocked campaigns are available
        if not campaigns:
            await interaction.response.send_message(
                "No unlocked campaigns are available to modify.",
                ephemeral=True
            )
            return

        await interaction.response.send_message(
            f"Select a campaign to modify. "
            f"Showing {min(len(campaigns), 25)} "
            f"of {len(campaigns)} available campaigns.",
            view=CampaignSelectionView(campaigns[:25]),
            ephemeral=True
        )

    # View campaigns button
    @discord.ui.button(
        label="View Campaigns",
        style=discord.ButtonStyle.secondary
    )
    async def view_campaigns(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        campaigns = get_campaigns()

        if not campaigns:
            await interaction.response.send_message(
                "No campaigns have been created.",
                ephemeral=True
            )
            return

        today = campaign_today()

        embed = discord.Embed(
            title="Registered Campaigns",
            color=discord.Color.blue()
        )

        for campaign in campaigns[:25]:

            # Determine campaign status
            if today < campaign["start_date"]:
                status = "Scheduled - Unlocked"

            elif today <= campaign["end_date"]:
                status = "Active - Locked"

            else:
                status = "Completed - Locked"

            embed.add_field(
                name=campaign["campaign_name"][:100],
                value=(
                    f'**Start Date:** {campaign["start_date"]}\n'
                    f'**End Date:** {campaign["end_date"]}\n'
                    f'**Status:** {status}'
                ),
                inline=False
            )

        embed.set_footer(
            text=(
                f"Showing {min(len(campaigns), 25)} "
                f"of {len(campaigns)} campaigns"
            )
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )


# Main administrator configuration dashboard
class AdminConfigurationView(AdminView):

    # Member management button
    @discord.ui.button(
        label="Members",
        style=discord.ButtonStyle.primary
    )
    async def members(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        embed = discord.Embed(
            title="Member Management",
            description="Add, remove or view participating members.",
            color=discord.Color.blue()
        )

        await interaction.response.send_message(
            embed=embed,
            view=MemberManagementView(timeout=300),
            ephemeral=True
        )

    # Campaign management button
    @discord.ui.button(
        label="Campaign",
        style=discord.ButtonStyle.primary
    )
    async def campaign(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        embed = discord.Embed(
            title="Campaign Management",
            description=(
                "Create, modify or view campaigns.\n\n"
                "Campaigns become locked on their start date."
            ),
            color=discord.Color.blue()
        )

        await interaction.response.send_message(
            embed=embed,
            view=CampaignManagementView(timeout=300),
            ephemeral=True
        )