# HustleTrack

HustleTrack is a Discord bot for groups running weekly earnings challenges. A server owner sets a shared goal, members report earnings privately, and each check-in ends with a short objective for the next week.

**[Commands](#commands) · [Quick start](#quick-start) · [Weekly check-ins](#weekly-check-ins) · [Testing](#testing) · [Architecture](#architecture)**

## How it works

1. **Set up the challenge.** The server owner enrolls members, creates a campaign, and defines a session with dates, a check-in schedule, and a weekly goal.
2. **Share the schedule.** The campaign announcement shows the session dates and goal. Members can use **View Members** to see who is participating.
3. **Check in.** At the scheduled time, HustleTrack posts a weekly reminder with an `@everyone` mention. Members select **Submit Earnings** or run `/submit-earnings`.
4. **Choose a next step.** A member who earned $85 toward a $100 goal gets a prompt about closing the gap. A member who earned $100 or more gets a prompt about their next milestone.
5. **Review progress.** The public dashboard shows the shared goal and reporting dates. Its buttons open private views for the person who clicks them.

## Commands

Run these commands in the configured Discord channel.

| Command | Purpose |
| --- | --- |
| `/ping` | Check whether the bot is responding. |
| `/preview` | Preview the weekly check-in interface privately. |
| `/create-campaign` | Open the server owner's configuration panel for members, campaigns, and sessions. |
| `/announce` | Preview or publish the campaign announcement. |
| `/add-business` | Replace the default “Pending” business name and description or update an existing profile. |
| `/submit-earnings` | Select an eligible reporting period and submit earnings and an objective privately. |
| `/status` | Post the shared campaign dashboard with personal dashboard buttons. |

### What members can see

Anyone who can read the channel can see the campaign name, session, weekly goal, and current reporting dates on the public dashboard. Each button uses the Discord ID of the person clicking it.

| Private view | Information shown |
| --- | --- |
| **View Earnings** | Current week, latest check-in, and up to 10 recent submissions across sessions, including dates and late flags |
| **View Progress** | Earnings compared with the weekly goal for up to 10 opened weeks in the current session |
| **View Objectives** | Up to six recent objectives and their status |
| **View Profile** | Business name and description |

Dashboard buttons expire after 10 minutes. Run `/status` again to post a fresh dashboard.

## Quick start

The commands below use **Windows PowerShell** and Python 3.11 or newer. You will also need Git and a Discord server where you can install a bot.

### 1. Install the project

HustleTrack lives in the `projects/hustle-tracker-bot` directory of the Python Practice repository. If you already have a checkout, start in that directory and skip the clone.

```powershell
git clone https://github.com/MauriGameDev/python-practice.git
cd python-practice/projects/hustle-tracker-bot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Check that Python can load the Central time zone.

```powershell
python -c "from zoneinfo import ZoneInfo; print(ZoneInfo('America/Chicago'))"
```

If Python raises `ZoneInfoNotFoundError`, run `python -m pip install tzdata`.

### 2. Configure Discord

Create an application in the [Discord Developer Portal](https://discord.com/developers/applications). Install it on your server with the `bot` and `applications.commands` scopes.

Grant the bot **View Channel**, **Send Messages**, and **Embed Links** in the designated text channel. Grant **Mention Everyone** for announcements that notify the channel. Use a test server while setting up reminders.

Enable Developer Mode in Discord to copy the server and channel IDs. Create a local `.env` file beside `bot.py` and replace these placeholders.

```dotenv
DISCORD_TOKEN=your_bot_token
GUILD_ID=your_server_id
CHANNEL_ID=your_text_channel_id
```

Keep the token, database, and backups out of Git. Anyone with access to the SQLite file can read the stored earnings and objectives.

### 3. Initialize SQLite and start the bot

For an existing installation, stop the bot and back up `hustletrack.db` before applying migrations.

```powershell
python -c "import database as db; db.initialize_database(); db.migrate_database()"
python bot.py
```

Look for the synchronized command list and the weekly scheduler's ready message. Run `/ping` in the configured channel, then open `/create-campaign` as the server owner.

Keep one bot instance running on a host that stays awake. The scheduler runs inside the bot process.

## Weekly check-ins

HustleTrack uses `America/Chicago` for reporting deadlines. A reporting period describes **when the money was earned**. The check-in window describes **when members report it**.

For example, a session beginning Friday, January 1, 2027, with Sunday check-ins at 5 AM starts with a two-day reporting period.

| Event | Central time |
| --- | --- |
| First reporting period | January 1–2 |
| Check-in opens | Sunday, January 3 at 5 AM |
| Last on-time minute | Sunday, January 3 at 11:59 PM |
| Late submissions begin | Monday, January 4 at midnight |
| Next reporting period | January 3–9 |

An unsubmitted week can remain available after its deadline. A late submission is marked with `is_late`. If no eligible weeks appear, check the opening time, enrollment date, and whether the member already submitted.

Enter a nonnegative amount with up to two decimal places, such as `0`, `85.50`, or `$100.00`. Finish by entering an objective or `N/A`. The bot saves the earnings and objective together only after the final step.

### Preview the schedule

After configuring an active session, run this from a second terminal with the virtual environment active.

```powershell
python weekly.py
```

The preview prints the reporting dates, opening time, late cutoff, and goal without sending a Discord message.

## Testing

```powershell
python test_hustletrack.py
```

The test suite uses a temporary SQLite database, a controlled clock, and mocked Discord interactions. It covers opening and deadline boundaries, missed weeks, membership checks, amount validation, goal comparisons, duplicate submissions, transaction rollback, private submissions, and announcement delivery logic.

Before publishing to a live server, use two enrolled test accounts to confirm that each dashboard button returns only the clicking member's information. Verify channel permissions separately in Discord.

## Architecture

| Module | Responsibility |
| --- | --- |
| [bot.py](bot.py) | Load configuration, register commands, and start the Discord client |
| [database.py](database.py) | Manage SQLite tables, migrations, membership, campaigns, sessions, and reporting periods |
| [ui.py](ui.py) | Build Discord forms, administrative controls, and campaign announcements |
| [weekly.py](weekly.py) | Schedule reminders and track announcement delivery |
| [checkins.py](checkins.py) | Validate submissions and save earnings with objectives |
| [dashboard.py](dashboard.py) | Render the shared overview and private member views |
| [test_hustletrack.py](test_hustletrack.py) | Exercise check-in rules and announcement behavior |

### Data integrity

- **Money** is stored as integer cents. A $100.00 goal is stored as `10000`.
- **Check-ins** use a database transaction so a failed objective insert also rolls back the earnings entry.
- **Announcements** reserve a reporting period before sending. If delivery is uncertain, check the Discord channel before clearing a pending reservation to avoid duplicate mentions.

## Roadmap

- [ ] Keep dashboard buttons usable across restarts.
- [ ] Deploy a single always-on cloud instance with persistent SQLite storage.
- [ ] Automate database backups and verify restoration.
- [ ] Document migration from cloud hosting to a Raspberry Pi.
