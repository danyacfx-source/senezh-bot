import sqlite3
import unittest
from unittest.mock import patch

with patch.dict("os.environ", {"DISCORD_BOT_TOKEN": "offline-test"}):
    import database as db


class RecoveryStorageTests(unittest.TestCase):
    def setUp(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        self.enterContext(patch.object(db, "_conn", conn))
        with patch.object(db, "_migrate_from_json"):
            db.init_db()

    def test_only_the_matching_open_ticket_changes_once(self):
        for channel, guild, status in (
            (10, 1, "open"), (11, 1, "approved"), (12, 2, "open"), (13, 1, "rejected"),
        ):
            db.save_ticket({
                "channel_id": channel, "guild_id": guild, "status": status,
                "user_id": 321, "type": "clan", "transcript": "kept",
            })
        before = db.load_tickets()
        self.assertTrue(db.close_missing_ticket(10, 1))
        after = db.load_tickets()
        self.assertEqual(after["10"]["status"], "closed")
        self.assertTrue(after["10"]["closed_at"])
        before["10"].update(status="closed", closed_at=after["10"]["closed_at"])
        self.assertEqual(after, before)
        for channel in (10, 11, 12, 13, 14):
            self.assertFalse(db.close_missing_ticket(channel, 1))
        self.assertEqual(db.load_tickets(), after)

    def test_recovery_never_replaces_newer_panel(self):
        first = {"channel_id": 10, "info_message_id": 12, "request_message_id": 13}
        self.assertTrue(db.insert_panel_if_absent("vacation_panel", first))
        self.assertEqual(db.load_panel("vacation_panel"), first)
        newer = dict(first, request_message_id=20)
        db.save_panel("vacation_panel", newer)
        self.assertFalse(db.insert_panel_if_absent("vacation_panel", first))
        self.assertEqual(db.load_panel("vacation_panel"), newer)
