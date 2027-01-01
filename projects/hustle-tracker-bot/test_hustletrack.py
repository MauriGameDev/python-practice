"""Run with python test_hustletrack.py from the HustleTrack directory."""
import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import database as db
import checkins
import weekly


class CheckinTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "test.db"
        self.enterContext(patch.object(db, "DB_PATH", path))
        # Fail closed if get_connection ever stops using DB_PATH.
        with closing(db.get_connection()) as con:
            location = con.execute("PRAGMA database_list").fetchone()[2]
            self.assertEqual(Path(location).resolve(), path.resolve())
        self.clock(3, 5)
        self.enterContext(patch.object(db, "current_central_time", lambda: self.now))
        self.enterContext(patch.object(db, "campaign_today", lambda: self.now.date().isoformat()))
        db.initialize_database()
        db.migrate_database()
        with closing(db.get_connection()) as con, con:
            con.executescript("""
            INSERT INTO members(member_id,display_name,business_name,business_description,joined_at)
            VALUES ('42','Test','Pending','Pending','2027-01-01 12:00:00');
            INSERT INTO campaigns(campaign_id,campaign_name,start_date,end_date,created_by)
            VALUES (1,'Test','2027-01-01','2027-12-31','42');
            INSERT INTO sessions(session_id,campaign_id,session_name,session_start,session_end,
                checkin_frequency,checkin_day,checkin_time,created_by)
            VALUES (1,1,'Q1','2027-01-01','2027-03-31','weekly','Sunday','05:00','42');
            INSERT INTO goals(session_id,goal_frequency,goal_amount,created_by)
            VALUES (1,'weekly',10000,'42');
            UPDATE sessions SET is_locked=1;
            """)
        self.period = checkins.available(42)[0]

    def clock(self, day, hour, minute=0):
        self.now = datetime(2027, 1, day, hour, minute, tzinfo=ZoneInfo("America/Chicago"))

    def query(self, sql):
        with closing(db.get_connection()) as con, con:
            return con.execute(sql).fetchall()

    def save(self, cents, objective="Follow up"):
        return checkins.save_checkin(42, self.period, cents, objective)

    def test_opening(self):
        self.clock(3, 4, 59)
        self.assertEqual(checkins.available(42), [])
        with self.assertRaises(ValueError):
            self.save(100)
        self.clock(3, 5)
        self.assertEqual(checkins.available(42)[0]["week_ending"], "2027-01-02")

    def test_zero(self):
        self.save(0, "N/A")
        self.assertEqual(self.query("SELECT objective_status FROM objectives"), [("not_applicable",)])

    def test_invalid(self):
        for text in ("-1", "$-0.01", "10.123", "NaN"):
            with self.assertRaises(ValueError):
                checkins.parse_cents(text)
        with self.assertRaises(ValueError):
            self.save(-1)
        with self.assertRaises(ValueError):
            self.save(1, "  ")
        self.assertEqual(self.query("SELECT * FROM earnings"), [])

    def test_equal(self):
        self.save(10000)
        self.assertEqual(self.query("SELECT prompt_type FROM objectives"), [("next_level",)])

    def test_above(self):
        self.save(12500)
        self.assertEqual(self.query("SELECT prompt_type FROM objectives"), [("next_level",)])

    def test_duplicate(self):
        self.save(100)
        with self.assertRaises(ValueError):
            self.save(200)
        self.assertEqual(self.query("SELECT earnings_amount FROM earnings"), [(100,)])
        self.assertEqual(checkins.available(42), [])

    def test_rollback(self):
        self.query("""CREATE TRIGGER test_failure BEFORE INSERT ON objectives
                      BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save(500)
        self.assertEqual(self.query("SELECT * FROM earnings"), [])

    def test_deadline(self):
        self.clock(3, 23, 59)
        self.assertEqual(self.save(100), "On time")

    def test_midnight(self):
        self.clock(4, 0)
        self.assertEqual(self.save(100), "Late")
        self.assertEqual(self.query("SELECT is_late FROM earnings"), [(1,)])

    def test_missed_weeks(self):
        self.clock(10, 5)
        self.assertEqual([p["is_late"] for p in checkins.available(42)], [0, 1])
        self.save(100)
        self.assertEqual([p["week_ending"] for p in checkins.available(42)], ["2027-01-09"])

    def test_membership(self):
        self.query("UPDATE members SET is_active=0")
        with self.assertRaises(ValueError):
            self.save(1)

    async def test_announcement(self):
        channel = AsyncMock()
        channel.send.return_value.id = 123
        self.clock(3, 4, 59)
        await weekly.publish_if_due(channel)
        channel.send.assert_not_awaited()
        self.clock(3, 5)
        await asyncio.gather(weekly.publish_if_due(channel), weekly.publish_if_due(channel))
        channel.send.assert_awaited_once()
        args = channel.send.await_args.kwargs
        self.assertEqual(args["content"], "@everyone")
        self.assertEqual(args["allowed_mentions"].to_dict()["parse"], ["everyone"])
        self.assertTrue(args["view"].is_persistent())
        self.assertEqual(self.query("SELECT status FROM announcements"), [("sent",)])
        other = AsyncMock()
        await weekly.publish_if_due(other)
        other.send.assert_not_awaited()
        self.clock(10, 5)
        other.send.return_value.id = 124
        await weekly.publish_if_due(other)
        other.send.assert_awaited_once()

    async def test_private_submission(self):
        def interaction():
            return SimpleNamespace(user=SimpleNamespace(id=42), response=AsyncMock(),
                                   edit_original_response=AsyncMock())
        first = interaction()
        await checkins.open_checkin(first)
        first.response.defer.assert_awaited_once_with(ephemeral=True)
        menu = first.edit_original_response.await_args.kwargs["view"].children[0]
        menu._values = [self.period["week_ending"]]
        select = interaction()
        await menu.callback(select)
        amount = select.response.send_modal.await_args.args[0]
        amount.amount._value = "$90.50"
        step = interaction()
        await amount.on_submit(step)
        reply = step.response.send_message.await_args.kwargs
        self.assertTrue(reply["ephemeral"])
        self.assertEqual(self.query("SELECT * FROM earnings"), [])
        click = interaction()
        await reply["view"].children[0].callback(click)
        objective = click.response.send_modal.await_args.args[0]
        objective.answer._value = "Contact two customers"
        finish = interaction()
        await objective.on_submit(finish)
        finish.response.defer.assert_awaited_once_with(ephemeral=True)
        self.assertEqual(self.query("""SELECT earnings_amount,prompt_type,objective_text
            FROM earnings JOIN objectives USING(earnings_id)"""),
            [(9050, "meet_goal", "Contact two customers")])


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
