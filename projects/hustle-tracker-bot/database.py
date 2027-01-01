import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# Database file location
DB_PATH = Path(__file__).resolve().with_name("hustletrack.db")

# Establish database connection
def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# Initialize database
def initialize_database():
    with closing(get_connection()) as connection:
        connection.executescript("""
          BEGIN;
          
            -- Member and Business profiles
            CREATE TABLE IF NOT EXISTS members (
                member_id TEXT PRIMARY KEY NOT NULL,
                display_name TEXT NOT NULL,
                business_name TEXT NOT NULL
                    CHECK (length(trim(business_name)) > 0),
                business_description TEXT NOT NULL
                    CHECK (length(trim(business_description)) > 0),
                joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1))
            );
            
            -- Overall Campaign dates
            CREATE TABLE IF NOT EXISTS campaigns (
                campaign_id INTEGER PRIMARY KEY,
                campaign_name TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                
                CHECK (end_date >= start_date)
            );
            
            -- Session with a campaign
            CREATE TABLE IF NOT EXISTS sessions (
                session_id INTEGER PRIMARY KEY,
                campaign_id INTEGER NOT NULL,
                session_name TEXT NOT NULL,
                session_start TEXT NOT NULL,
                session_end TEXT NOT NULL,
                checkin_frequency TEXT NOT NULL
                    CHECK (checkin_frequency IN ('weekly', 'monthly', 'yearly')),
                checkin_day TEXT NOT NULL,
                checkin_time TEXT NOT NULL,
                is_locked INTEGER NOT NULL DEFAULT 0
                    CHECK (is_locked IN (0, 1)),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                
                FOREIGN KEY (campaign_id)
                    REFERENCES campaigns(campaign_id),
                    
                CHECK (session_end >= session_start)
            );
            
            -- Shared financial goal per session (stored in cents)
            CREATE TABLE IF NOT EXISTS goals (
                goal_id INTEGER PRIMARY KEY,
                session_id INTEGER NOT NULL UNIQUE,
                goal_frequency TEXT NOT NULL
                    CHECK (goal_frequency IN ('weekly', 'monthly', 'yearly')),
                goal_amount INTEGER NOT NULL
                    CHECK (typeof(goal_amount) = 'integer' AND goal_amount > 0),
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                
                FOREIGN KEY (session_id)
                    REFERENCES sessions(session_id)

            );
            
            -- Individual weekly earnings (stored in cents)
            CREATE TABLE IF NOT EXISTS earnings (
            earnings_id INTEGER PRIMARY KEY,
            member_id TEXT NOT NULL,
            goal_id INTEGER NOT NULL,
            week_start TEXT NOT NULL,
            week_ending TEXT NOT NULL,

            earnings_amount INTEGER NOT NULL
            CHECK (typeof(earnings_amount) = 'integer'
            AND earnings_amount >= 0),

            is_late INTEGER NOT NULL DEFAULT 0
            CHECK (is_late IN (0, 1)),

            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (member_id)
                REFERENCES members(member_id),

            FOREIGN KEY (goal_id)
                REFERENCES goals(goal_id),

            CHECK (week_ending >= week_start),

            UNIQUE (member_id, week_ending)
            );
            
            -- Required member objective for a completed check-in
            CREATE TABLE IF NOT EXISTS objectives (
                objective_id INTEGER PRIMARY KEY,
                earnings_id INTEGER NOT NULL UNIQUE,
                prompt_type TEXT NOT NULL
                    CHECK (prompt_type IN ('meet_goal', 'next_level')),
                prompt_text TEXT NOT NULL
                    CHECK (length(trim(prompt_text)) > 0),
                objective_text TEXT NOT NULL
                    CHECK (length(trim(objective_text)) > 0),
                objective_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (objective_status IN ('pending', 'in_progress', 'completed', 'not_completed', 'not_applicable')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                
                FOREIGN KEY (earnings_id)
                    REFERENCES earnings(earnings_id),
                
                CHECK (
                    (upper(trim(objective_text)) = 'N/A'
                        AND objective_status = 'not_applicable')
                    OR
                    (upper(trim(objective_text)) <> 'N/A'
                        AND objective_status <> 'not_applicable')
                )
            );
            
            -- Application settings for the Discord server
            CREATE TABLE IF NOT EXISTS settings (
                guild_id TEXT PRIMARY KEY NOT NULL,
                timezone TEXT NOT NULL DEFAULT 'America/Chicago',
                reminders_enabled INTEGER NOT NULL DEFAULT 1
                    CHECK (reminders_enabled IN (0, 1)),
                reminder_delay_hours INTEGER NOT NULL DEFAULT 24
                    CHECK (reminder_delay_hours >= 0)
            );
            
            -- Track campaign announcements
            CREATE TABLE IF NOT EXISTS announcements (
            announcement_id INTEGER PRIMARY KEY,
            campaign_id INTEGER NOT NULL,
            session_id INTEGER NOT NULL,
            announcement_type TEXT NOT NULL,
            message_id TEXT,
            sent_at TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'sent')),

            FOREIGN KEY (campaign_id)
                REFERENCES campaigns(campaign_id),

            FOREIGN KEY (session_id)
                REFERENCES sessions(session_id),

            UNIQUE (campaign_id, announcement_type)
            );
            
            -- Prevent modifying or unlocking a confirmed session.
            CREATE TRIGGER IF NOT EXISTS protect_locked_session
            BEFORE UPDATE ON sessions
            WHEN OLD.is_locked = 1 AND (
                NEW.session_id <> OLD.session_id
                OR NEW.campaign_id <> OLD.campaign_id
                OR NEW.session_name <> OLD.session_name
                OR NEW.session_start <> OLD.session_start
                OR NEW.session_end <> OLD.session_end
                OR NEW.checkin_frequency <> OLD.checkin_frequency
                OR NEW.checkin_day <> OLD.checkin_day
                OR NEW.checkin_time <> OLD.checkin_time
                OR NEW.created_by <> OLD.created_by
                OR NEW.created_at <> OLD.created_at
                OR NEW.is_locked <> 1
            )
            BEGIN
                SELECT RAISE(ABORT, 'Session configuration is locked');
            END;
            
            -- Prevent adding a goal to a locked session
            CREATE TRIGGER IF NOT EXISTS protect_locked_goal_insert
            BEFORE INSERT ON goals
            WHEN EXISTS (
            SELECT 1
            FROM sessions
            WHERE session_id = NEW.session_id
            AND is_locked = 1
            )
            BEGIN
                SELECT RAISE(ABORT, 'Session goal is locked');
            END;
            
            -- Prevent modifying a locked session goal
            CREATE TRIGGER IF NOT EXISTS protect_locked_goal_update
            BEFORE UPDATE ON goals
            WHEN EXISTS (
            SELECT 1
            FROM sessions
            WHERE session_id IN (OLD.session_id, NEW.session_id)
            AND is_locked = 1
            )
            BEGIN
                SELECT RAISE(ABORT, 'Session goal is locked');
            END;
            
            -- Prevent deleting a locked session goal
            CREATE TRIGGER IF NOT EXISTS protect_locked_goal_delete
            BEFORE DELETE ON goals
            WHEN EXISTS (
            SELECT 1
            FROM sessions
            WHERE session_id = OLD.session_id
            AND is_locked = 1
            )
            BEGIN
                SELECT RAISE(ABORT, 'Session goal is locked');
            END;
            
            --prevent deleting a locked session
            CREATE TRIGGER IF NOT EXISTS protect_locked_session_delete
            BEFORE DELETE ON sessions
            WHEN OLD.is_locked = 1
            BEGIN
                SELECT RAISE(ABORT, 'Cannot delete a locked session');
            END;
            
            COMMIT;
        """)
        
        
    print("Database initialized successfully.")
    
    
# Apply database schema updates
def migrate_database():

    with closing(get_connection()) as connection, connection:

        # Retrieve existing earnings columns
        columns = connection.execute("""
            PRAGMA table_info(earnings)
        """).fetchall()

        column_names = [
            column[1] for column in columns
        ]

        # Add late submission tracking
        if "is_late" not in column_names:

            connection.execute("""
                ALTER TABLE earnings
                ADD COLUMN is_late INTEGER NOT NULL DEFAULT 0
                CHECK (is_late IN (0, 1))
            """)

            print("Migration completed: is_late added.")

        else:
            print("Migration skipped: is_late already exists.")
            
            
    
def verify_database():
    with closing(get_connection()) as connection:
        #Retrieve database tables
        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()
        
        #Retrieve database Triggers
        triggers = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'trigger'
            ORDER BY name
        """).fetchall()
           
    #Display tables
    print(f"\nTables found: {len(tables)}")
    
    for table in tables:
        print(f" - {table[0]}")

    #Display triggers
    print(f"\nTriggers found: {len(triggers)}")   

    for trigger in triggers:
        print(f" - {trigger[0]}") 
        

# Add or reactivate a member
def add_member(member_id, display_name):
    with closing(get_connection()) as connection, connection:
        connection.execute("""
            INSERT INTO members (
                member_id,
                display_name,
                business_name,
                business_description,
                is_active
            )
            VALUES (?, ?, 'Pending', 'Pending', 1)
            ON CONFLICT(member_id) DO UPDATE SET
                display_name = excluded.display_name,
                is_active = 1
        """, (str(member_id), display_name))
        
# Deactivate a participating member
def remove_member(member_id):
    with closing(get_connection()) as connection, connection:
        result = connection.execute("""
            UPDATE members
            SET is_active = 0
            WHERE member_id = ? AND is_active = 1
        """, (str(member_id),))
        return result.rowcount > 0
    
#Retrieve an individual member
def get_member(member_id):
    with closing(get_connection()) as connection:
        connection.row_factory = sqlite3.Row
        
        member = connection.execute("""
            SELECT *
            FROM members
            WHERE member_id = ?
        """, (str(member_id),)).fetchone()
        
        return dict(member) if member else None
    
#Retrieve all registered members
def get_members():
    with closing(get_connection()) as connection:
        connection.row_factory = sqlite3.Row
        
        members = connection.execute("""
           SELECT *
           FROM members
           ORDER BY display_name COLLATE NOCASE 
        """).fetchall()
        
        return [dict(member) for member in members]
    
    
#update a member's business profile
def update_business(member_id, business_name, business_description):
    
    business_name = business_name.strip()
    business_description = business_description.strip()
    
    if not business_name or not business_description:
        raise ValueError("Business name and description are required.")
    
    with closing(get_connection()) as connection, connection:
        result = connection.execute("""
            UPDATE members
            SET business_name = ?,
                business_description = ?
            WHERE member_id = ?
                AND is_active = 1
        """, (
            business_name,
            business_description,
            str(member_id)
        ))
        
        return result.rowcount > 0
    
#Retrieve the current date in Central Time
def campaign_today():
    return datetime.now(
        ZoneInfo("America/Chicago")
    ).date().isoformat()
    
#Create or modify a campaign
def save_campaign(
    campaign_name,
    start_date,
    end_date,
    created_by,
    campaign_id=None
):
    
    campaign_name = campaign_name.strip()
    start_date = start_date.strip()
    end_date = end_date.strip()
    
    # Validate campaign name
    if not campaign_name:
        raise ValueError("Campaign name is required.")
    
    # Validate date format
    try:
        if (
            date.fromisoformat(start_date).isoformat() != start_date
            or date.fromisoformat(end_date).isoformat() != end_date
        ):
            raise ValueError
        
    except ValueError:
        raise ValueError(
            "Enter dates in YYYY-MM-DD format."
        ) from None
        
    #Validate date range
    if end_date < start_date:
        raise ValueError(
            "End date cannot be before start date."
        )
    
    with closing(get_connection()) as connection, connection:
        
        connection.execute("BEGIN IMMEDIATE")
        
        today = campaign_today()
        
        #Verify existing campaign is not locked
        if campaign_id is not None:
            
            existing = connection.execute("""
               SELECT start_date
               FROM campaigns
               WHERE campaign_id = ? 
            """, (campaign_id,)).fetchone()
            
            if existing is None:
                raise ValueError("Campaign not found.")
            
            if existing[0] <= today:
                raise ValueError(
                    "Campaign configuration is locked."
                )
        
        #Prevent creating campaigns in the past
        if start_date < today:
            raise ValueError(
                "Start date cannot be in the past."
            )
            
        #Prevent overlapping campaigns
        overlap = connection.execute("""
            SELECT 1
            FROM campaigns
            WHERE start_date <= ?
                AND end_date >= ?
                AND (? IS NULL OR campaign_id <> ?)
            LIMIT 1
        """, (
            end_date,
            start_date,
            campaign_id,
            campaign_id
        )).fetchone()
        
        if overlap:
            raise ValueError(
                "Campaign dates overlap an existing campaign."
            )
        
        # Create new campaign
        if campaign_id is None:
            
            result = connection.execute("""
                INSERT INTO campaigns (
                    campaign_name,
                    start_date,
                    end_date,
                    created_by
                )
                VALUES (?, ?, ?, ?)
            """, (
                campaign_name,
                start_date,
                end_date,
                str(created_by)
            ))
            
            return result.lastrowid
        
        #Protect existing session date ranges
        outside = connection.execute("""
            SELECT 1
            FROM sessions
            WHERE campaign_id = ?
                AND (
                    session_start < ?
                    OR session_end > ?
                )
            LIMIT 1
        """, (
            campaign_id,
            start_date,
            end_date
        )).fetchone()
        
        if outside:
            raise ValueError(
                "Existing sessions must remain within campaign dates."
            )
            
        #Modify existing campaign
        connection.execute("""
           UPDATE campaigns
           SET campaign_name = ?,
                start_date = ?,
                end_date = ?
            WHERE campaign_id = ?
                 
        """, (
            campaign_name,
            start_date,
            end_date,
            campaign_id
        ))
        
        return campaign_id
    
# Retrieve all campaigns
def get_campaigns():
    with closing(get_connection()) as connection:
        connection.row_factory = sqlite3.Row
        
        campaigns = connection.execute("""
            SELECT *
            FROM campaigns
            ORDER BY start_date DESC, campaign_id DESC
        """).fetchall()
        
        return [dict(campaign) for campaign in campaigns]
    
# Create or modify a session and its goal
def save_session(
    campaign_id,
    session_name,
    session_start,
    session_end,
    checkin_day,
    checkin_time,
    goal_amount,
    created_by,
    session_id=None
):

    session_name = session_name.strip()
    session_start = session_start.strip()
    session_end = session_end.strip()
    checkin_day = checkin_day.strip().capitalize()
    checkin_time = checkin_time.strip()

    # Validate session name
    if not session_name:
        raise ValueError("Session name is required.")

    # Validate date format
    try:
        if (
            date.fromisoformat(session_start).isoformat() != session_start
            or date.fromisoformat(session_end).isoformat() != session_end
        ):
            raise ValueError

    except ValueError:
        raise ValueError(
            "Enter dates in YYYY-MM-DD format."
        ) from None

    # Validate date range
    if session_end < session_start:
        raise ValueError(
            "End date cannot be before start date."
        )

    # Validate weekly check-in day
    if checkin_day not in (
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday"
    ):
        raise ValueError(
            "Enter a valid day of the week."
        )

    # Validate check-in time
    try:
        if (
            datetime.strptime(checkin_time, "%H:%M")
            .strftime("%H:%M") != checkin_time
        ):
            raise ValueError

    except ValueError:
        raise ValueError(
            "Enter time in 24-hour HH:MM format."
        ) from None

    # Validate goal amount in cents
    if (
        type(goal_amount) is not int
        or not 0 < goal_amount <= 2**63 - 1
    ):
        raise ValueError(
            "Goal must be a positive amount in whole cents."
        )

    with closing(get_connection()) as connection, connection:

        connection.execute("BEGIN IMMEDIATE")
        connection.row_factory = sqlite3.Row

        today = campaign_today()

        # Retrieve parent campaign
        campaign = connection.execute("""
            SELECT *
            FROM campaigns
            WHERE campaign_id = ?
        """, (campaign_id,)).fetchone()

        if campaign is None:
            raise ValueError("Campaign not found.")

        # Verify session is within campaign dates
        if (
            session_start < campaign["start_date"]
            or session_end > campaign["end_date"]
        ):
            raise ValueError(
                "Session must be within the campaign dates."
            )

        # Verify existing session is not locked
        if session_id is not None:

            existing = connection.execute("""
                SELECT *
                FROM sessions
                WHERE session_id = ?
            """, (session_id,)).fetchone()

            if existing is None:
                raise ValueError("Session not found.")

            if (
                existing["is_locked"] == 1
                or existing["session_start"] <= today
            ):
                raise ValueError(
                    "Session configuration is locked."
                )

            if existing["campaign_id"] != campaign_id:
                raise ValueError(
                    "Cannot move a session to another campaign."
                )

        # Prevent creating sessions in the past
        if session_start < today:
            raise ValueError(
                "Session start date cannot be in the past."
            )

        # Prevent overlapping sessions
        overlap = connection.execute("""
            SELECT 1
            FROM sessions
            WHERE campaign_id = ?
                AND session_start <= ?
                AND session_end >= ?
                AND (? IS NULL OR session_id <> ?)
            LIMIT 1
        """, (
            campaign_id,
            session_end,
            session_start,
            session_id,
            session_id
        )).fetchone()

        if overlap:
            raise ValueError(
                "Session dates overlap an existing session."
            )

        # Create a new session
        if session_id is None:

            result = connection.execute("""
                INSERT INTO sessions (
                    campaign_id,
                    session_name,
                    session_start,
                    session_end,
                    checkin_frequency,
                    checkin_day,
                    checkin_time,
                    created_by
                )
                VALUES (?, ?, ?, ?, 'weekly', ?, ?, ?)
            """, (
                campaign_id,
                session_name,
                session_start,
                session_end,
                checkin_day,
                checkin_time,
                str(created_by)
            ))

            session_id = result.lastrowid

        # Modify an existing session
        else:

            connection.execute("""
                UPDATE sessions
                SET session_name = ?,
                    session_start = ?,
                    session_end = ?,
                    checkin_frequency = 'weekly',
                    checkin_day = ?,
                    checkin_time = ?
                WHERE session_id = ?
            """, (
                session_name,
                session_start,
                session_end,
                checkin_day,
                checkin_time,
                session_id
            ))

        # Create or update the session goal
        connection.execute("""
            INSERT INTO goals (
                session_id,
                goal_frequency,
                goal_amount,
                created_by
            )
            VALUES (?, 'weekly', ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                goal_frequency = excluded.goal_frequency,
                goal_amount = excluded.goal_amount
        """, (
            session_id,
            goal_amount,
            str(created_by)
        ))

        # Lock sessions that have reached their start date
        if session_start <= today:

            connection.execute("""
                UPDATE sessions
                SET is_locked = 1
                WHERE session_id = ?
            """, (session_id,))

        return session_id
    
# Lock configured sessions that have started
def lock_started_sessions():

    with closing(get_connection()) as connection, connection:

        connection.execute("""
            UPDATE sessions
            SET is_locked = 1
            WHERE is_locked = 0
                AND session_start <= ?
                AND EXISTS (
                    SELECT 1
                    FROM goals
                    WHERE goals.session_id = sessions.session_id
                )
        """, (campaign_today(),))
        
# Retrieve sessions and their associated goals
def get_sessions(campaign_id):

    lock_started_sessions()

    with closing(get_connection()) as connection:

        connection.row_factory = sqlite3.Row

        sessions = connection.execute("""
            SELECT
                sessions.*,
                goals.goal_id,
                goals.goal_frequency,
                goals.goal_amount
            FROM sessions
            LEFT JOIN goals
                ON sessions.session_id = goals.session_id
            WHERE sessions.campaign_id = ?
            ORDER BY sessions.session_start
        """, (campaign_id,)).fetchall()

        return [dict(session) for session in sessions]
    
# Retrieve active campaign, session and financial goal
def get_active_campaign_details():

    lock_started_sessions()

    today = campaign_today()

    with closing(get_connection()) as connection:

        connection.row_factory = sqlite3.Row

        result = connection.execute("""
            SELECT
                campaigns.campaign_id,
                campaigns.campaign_name,
                campaigns.start_date,
                campaigns.end_date,

                sessions.session_id,
                sessions.session_name,
                sessions.session_start,
                sessions.session_end,
                sessions.checkin_frequency,
                sessions.checkin_day,
                sessions.checkin_time,
                sessions.is_locked,

                goals.goal_id,
                goals.goal_frequency,
                goals.goal_amount

            FROM campaigns

            INNER JOIN sessions
                ON campaigns.campaign_id = sessions.campaign_id

            INNER JOIN goals
                ON sessions.session_id = goals.session_id

            WHERE ? BETWEEN campaigns.start_date
                AND campaigns.end_date

                AND ? BETWEEN sessions.session_start
                AND sessions.session_end

                AND sessions.is_locked = 1

            LIMIT 1
        """, (today, today)).fetchone()

        return dict(result) if result else None
    
# Reserve an announcement to prevent duplicates
def reserve_announcement(campaign_id, session_id):

    with closing(get_connection()) as connection, connection:

        result = connection.execute("""
            INSERT INTO announcements (
                campaign_id,
                session_id,
                announcement_type,
                status
            )
            VALUES (?, ?, 'campaign_launch', 'pending')

            ON CONFLICT(
                campaign_id,
                announcement_type
            ) DO NOTHING

        """, (
            campaign_id,
            session_id
        ))

        return result.rowcount > 0
    
# Record a successfully published announcement
def mark_announcement_sent(campaign_id, message_id):

    with closing(get_connection()) as connection, connection:

        connection.execute("""
            UPDATE announcements
            SET message_id = ?,
                sent_at = CURRENT_TIMESTAMP,
                status = 'sent'

            WHERE campaign_id = ?
                AND announcement_type = 'campaign_launch'
                AND status = 'pending'

        """, (
            str(message_id),
            campaign_id
        ))
        
# Release an announcement after a confirmed rejection
def release_announcement(campaign_id):

    with closing(get_connection()) as connection, connection:

        connection.execute("""
            DELETE FROM announcements

            WHERE campaign_id = ?
                AND announcement_type = 'campaign_launch'
                AND status = 'pending'

        """, (campaign_id,))
 
 
# Retrieve current date and time in Central Time
def current_central_time():

    return datetime.now(
        ZoneInfo("America/Chicago")
    )   
    
# Generate weekly reporting periods for a session
def generate_reporting_periods(details):

    # Retrieve session dates
    session_start = date.fromisoformat(
        details["session_start"]
    )

    session_end = date.fromisoformat(
        details["session_end"]
    )

    # Convert check-in day to weekday number
    weekdays = {
        "Monday": 0,
        "Tuesday": 1,
        "Wednesday": 2,
        "Thursday": 3,
        "Friday": 4,
        "Saturday": 5,
        "Sunday": 6
    }

    checkin_day = weekdays[details["checkin_day"]]

    # Retrieve configured check-in time
    checkin_time = datetime.strptime(
        details["checkin_time"],
        "%H:%M"
    ).time()

    central = ZoneInfo("America/Chicago")

    periods = []

    week_start = session_start

    # Generate reporting periods
    while week_start <= session_end:

        # Calculate days until next check-in
        days_until_checkin = (
            checkin_day - week_start.weekday()
        ) % 7

        if days_until_checkin == 0:
            days_until_checkin = 7

        checkin_date = week_start + timedelta(
            days=days_until_checkin
        )

        # Prevent reporting beyond session end
        week_ending = min(
            checkin_date - timedelta(days=1),
            session_end
        )

        # Open the final partial period the next day
        if week_ending == session_end:
            checkin_date = session_end + timedelta(days=1)

        # Determine submission opening time
        opens_at = datetime.combine(
            checkin_date,
            checkin_time,
            tzinfo=central
        )

        # Late submissions begin at midnight
        late_at = datetime.combine(
            checkin_date + timedelta(days=1),
            datetime.min.time(),
            tzinfo=central
        )

        periods.append({
            "week_start": week_start.isoformat(),
            "week_ending": week_ending.isoformat(),
            "opens_at": opens_at,
            "late_at": late_at
        })

        # Advance to the next reporting period
        week_start = week_ending + timedelta(days=1)

    return periods

# Determine reporting period submission status
def get_submission_status(
    period,
    earnings=None,
    current_time=None
):

    if current_time is None:
        current_time = current_central_time()

    # Check for an existing submission
    if earnings is not None:

        if earnings["is_late"] == 1:
            return "Late"

        return "On Time"

    # Check if submission period has opened
    if current_time < period["opens_at"]:
        return "Not Open"

    # Check if deadline has passed
    if current_time >= period["late_at"]:
        return "Missing"

    return "Pending"


# Retrieve member earnings for a specific goal
def get_member_earnings(member_id, goal_id):

    with closing(get_connection()) as connection:

        connection.row_factory = sqlite3.Row

        earnings = connection.execute("""
            SELECT
                earnings_id,
                member_id,
                goal_id,
                week_start,
                week_ending,
                earnings_amount,
                is_late,
                created_at,
                updated_at

            FROM earnings

            WHERE member_id = ?
                AND goal_id = ?

            ORDER BY week_ending DESC
        """, (
            str(member_id),
            goal_id
        )).fetchall()

        return [dict(record) for record in earnings]

# Retrieve outstanding reporting periods
def get_available_reporting_periods(member_id):

    # Retrieve member
    member = get_member(member_id)

    if member is None or member["is_active"] != 1:
        return []

    # Retrieve active session configuration
    details = get_active_campaign_details()

    if details is None:
        return []

    # Generate reporting periods
    periods = generate_reporting_periods(details)

    # Retrieve existing submissions
    earnings = get_member_earnings(
        member_id,
        details["goal_id"]
    )

    # Identify previously completed periods
    completed_weeks = {
        record["week_ending"]
        for record in earnings
    }

    # Convert enrollment timestamp from UTC
    joined_at = datetime.fromisoformat(
        member["joined_at"]
    ).replace(
        tzinfo=timezone.utc
    ).astimezone(
        ZoneInfo("America/Chicago")
    )

    current_time = current_central_time()

    available_periods = []

    for period in periods:

        week_ending = date.fromisoformat(
            period["week_ending"]
        )

        # Exclude periods before enrollment
        if week_ending < joined_at.date():
            continue

        # Exclude completed submissions
        if period["week_ending"] in completed_weeks:
            continue

        # Exclude future reporting periods
        if current_time < period["opens_at"]:
            continue

        # Determine whether submission is late
        is_late = int(
            current_time >= period["late_at"]
        )

        available_periods.append({
            "goal_id": details["goal_id"],
            "week_start": period["week_start"],
            "week_ending": period["week_ending"],
            "opens_at": period["opens_at"],
            "late_at": period["late_at"],
            "is_late": is_late,
            "goal_amount": details["goal_amount"]
        })

    # Display most recent reporting period first
    return available_periods[::-1]


# Test and initialize database
if __name__ == "__main__":
    initialize_database()
    migrate_database()
    verify_database()