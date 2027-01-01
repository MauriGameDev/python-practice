import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import date, datetime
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
    

# Test database
if __name__ == "__main__":
    initialize_database()
    verify_database()