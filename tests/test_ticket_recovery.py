import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

with patch.dict("os.environ", {"DISCORD_BOT_TOKEN": "offline-test"}):
    from cogs import tickets


def api_error(error_type=discord.NotFound, status=404, code=10003):
    response = SimpleNamespace(status=status, reason="test")
    return error_type(response, {"code": code, "message": "test"})


class TicketRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = Mock(id=10, unavailable=False)
        self.guild.get_channel.return_value = None
        self.bot = Mock(fetch_channel=AsyncMock())
        self.rows = {"101": {"guild_id": 10, "channel_id": "101", "status": "open"}}
        self.enterContext(patch.object(tickets.db, "load_tickets", return_value=self.rows))
        self.close = self.enterContext(
            patch.object(tickets.db, "close_missing_ticket", return_value=True)
        )

    async def test_only_confirmed_missing_open_ticket_in_current_guild_is_closed(self):
        self.rows.update({
            "102": {"guild_id": 11, "status": "open"},
            "103": {"guild_id": 10, "status": "closed"},
            "104": {"guild_id": 10, "status": "approved"},
            "105": {"guild_id": 10, "status": "rejected"},
            "106": {"guild_id": 10, "status": "open"},
            "invalid": {"guild_id": 10, "status": "open"},
        })
        self.guild.get_channel.side_effect = lambda cid: object() if cid == 106 else None
        self.bot.fetch_channel.side_effect = api_error()
        self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 1)
        self.bot.fetch_channel.assert_awaited_once_with(101)
        self.close.assert_called_once_with(101, 10)

    async def test_cache_miss_with_accessible_channel_is_preserved(self):
        self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 0)
        self.bot.fetch_channel.assert_awaited_once_with(101)
        self.close.assert_not_called()

    async def test_uncertain_errors_never_close_a_ticket(self):
        for error in (
            api_error(code=10004),
            api_error(status=503),
            api_error(discord.Forbidden, 403, 50001),
            api_error(discord.HTTPException, 429, 0),
            TimeoutError(),
            discord.InvalidData("unknown channel type"),
        ):
            with self.subTest(error=error), patch.object(tickets.logging, "warning"):
                self.bot.fetch_channel.side_effect = error
                self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 0)
                self.close.assert_not_called()

    async def test_unavailable_guild_or_reappearing_channel_is_preserved(self):
        self.guild.unavailable = True
        self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 0)
        self.bot.fetch_channel.assert_not_awaited()
        self.guild.unavailable = False
        self.guild.get_channel.side_effect = (None, object())
        self.bot.fetch_channel.side_effect = api_error()
        self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 0)
        self.close.assert_not_called()

    async def test_conditional_update_can_lose_race_to_staff(self):
        self.close.return_value = False
        self.bot.fetch_channel.side_effect = api_error()
        self.assertEqual(await tickets.reconcile_open_tickets(self.bot, self.guild), 0)
        self.close.assert_called_once_with(101, 10)

    async def test_cancellation_propagates(self):
        self.bot.fetch_channel.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await tickets.reconcile_open_tickets(self.bot, self.guild)
        self.close.assert_not_called()

    async def test_creation_does_not_rewrite_unrelated_open_ticket_snapshot(self):
        channel = Mock(id=200, send=AsyncMock())
        self.guild.create_text_channel = AsyncMock(return_value=channel)
        self.guild.get_role.return_value = None
        self.bot.get_channel.return_value = None
        user = Mock(id=300, display_name="Test")
        interaction = Mock(guild=self.guild, user=user, followup=Mock(send=AsyncMock()))
        with patch.object(tickets.db, "save_ticket") as save:
            await tickets.TicketCog(self.bot)._create_ticket(interaction, "clan")
        save.assert_called_once()
        self.assertEqual(save.call_args.args[0]["channel_id"], 200)
