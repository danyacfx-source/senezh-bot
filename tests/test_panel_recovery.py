import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import discord

with patch.dict("os.environ", {"DISCORD_BOT_TOKEN": "offline-test"}):
    from cogs import vacations


class VacationPanelRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = self.enterContext(patch.object(vacations, "db"))
        self.db.load_panel.return_value = None
        self.db.insert_panel_if_absent.return_value = True
        self.bot = SimpleNamespace(user=SimpleNamespace(id=42))
        self.channel = MagicMock(spec=discord.TextChannel)
        self.channel.id = vacations.config.VACATION_PANEL_CHANNEL
        self.guild = SimpleNamespace(id=vacations.GUILD_ID, get_channel=Mock(return_value=self.channel))
        self.info = self.message(10, vacations.build_info_panel_embed({}))
        self.request = self.message(11, vacations.build_request_panel_embed())
        self.request.components = [
            discord.ActionRow(row) for row in vacations.RequestVacationView().to_components()
        ]

    def message(self, message_id, embed):
        message = Mock(spec=discord.Message)
        message.author = self.bot.user
        message.webhook_id = None
        message.id = message_id
        message.embeds = [embed]
        message.components = []
        return message

    async def restore(self, *messages):
        self.channel.history.return_value.__aiter__.return_value = messages
        return await vacations.reconcile_vacation_panel(self.bot, self.guild)

    async def test_recovers_exact_pair_without_touching_discord(self):
        other = self.message(12, vacations.build_info_panel_embed({}))
        other.author = SimpleNamespace(id=99)
        self.assertTrue(await self.restore(other, self.request, self.info))
        self.guild.get_channel.assert_called_once_with(vacations.config.VACATION_PANEL_CHANNEL)
        self.channel.history.assert_called_once_with(limit=100)
        self.db.insert_panel_if_absent.assert_called_once_with(
            vacations.PANEL_KEY,
            {"channel_id": self.channel.id, "info_message_id": 10, "request_message_id": 11},
        )
        self.channel.send.assert_not_called()
        self.info.edit.assert_not_called()
        self.request.edit.assert_not_called()

    async def test_existing_binding_and_other_guild_skip_history(self):
        self.db.load_panel.return_value = {}
        self.assertFalse(await self.restore())
        self.db.load_panel.return_value = None
        self.guild.id += 1
        self.assertFalse(await self.restore())
        self.channel.history.assert_not_called()
        self.db.insert_panel_if_absent.assert_not_called()

    async def test_missing_duplicate_or_reversed_messages(self):
        self.assertFalse(await self.restore(self.request))
        self.assertFalse(await self.restore(self.info))
        self.assertFalse(await self.restore(self.request, self.request, self.info))
        self.assertFalse(await self.restore(self.request, self.info, self.info))
        self.info.id = 12
        self.assertFalse(await self.restore(self.request, self.info))
        self.db.insert_panel_if_absent.assert_not_called()

    async def test_foreign_author_webhook_and_wrong_title(self):
        self.request.author = SimpleNamespace(id=99)
        self.assertFalse(await self.restore(self.request, self.info))
        self.request.author = self.bot.user
        self.request.webhook_id = 20
        self.assertFalse(await self.restore(self.request, self.info))
        self.request.webhook_id = None
        self.request.embeds[0].title = "Другая панель"
        self.assertFalse(await self.restore(self.request, self.info))
        self.db.insert_panel_if_absent.assert_not_called()

    async def test_buttons_must_be_enabled_complete_and_distinct(self):
        buttons = self.request.components[0].children
        buttons[0].disabled = True
        self.assertFalse(await self.restore(self.request, self.info))
        buttons[0].disabled = False
        buttons[0].custom_id = buttons[1].custom_id
        self.assertFalse(await self.restore(self.request, self.info))
        buttons.pop(0)
        self.assertFalse(await self.restore(self.request, self.info))
        self.db.insert_panel_if_absent.assert_not_called()

    async def test_incomplete_history_does_not_save_partial_result(self):
        async def broken_history():
            yield self.request
            yield self.info
            raise TimeoutError()

        self.channel.history.return_value = broken_history()
        with self.assertLogs(level="WARNING"):
            self.assertFalse(await vacations.reconcile_vacation_panel(self.bot, self.guild))
        self.db.insert_panel_if_absent.assert_not_called()

    async def test_concurrent_insert_is_not_overwritten(self):
        self.db.insert_panel_if_absent.return_value = False
        self.assertFalse(await self.restore(self.request, self.info))
        self.db.save_panel.assert_not_called()
