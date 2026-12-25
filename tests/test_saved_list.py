"""Offline tests for the owner's manually shareable Saved Messages list."""
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telethon.errors import DocumentInvalidError, FloodWaitError
from telethon.tl.types import MessageEntityCustomEmoji

from catalog import CatalogError, parse_catalog
from core import build_plan, merge_settings

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


class SavedListTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = merge_settings({
            "selected": ["c"], "enabled": True, "group_target": "@example",
            "safety": {"reason": "FloodWait 10084s (SendMessageRequest)",
                       "paused_until": 4000000000},
            "headline_index": 3, "last_posted": {"message_id": 88},
            "brand_emojis": {"c": {"id": "123456789", "fallback": "⭐"}},
        })
        self.products = parse_catalog({"ok": True, "products": [
            {"key": "c", "name": "CapCut Pro", "usd": "2.85", "stock": 1},
        ]})
        self.message = SimpleNamespace(fwd_from=None, media=None, edit=AsyncMock())
        self.event = SimpleNamespace(raw_text="/list", message=self.message, reply=AsyncMock())
        for name, value in {
            "load_settings": AsyncMock(return_value=self.settings),
            "fetch_products": AsyncMock(return_value=self.products),
            "user_is_premium": AsyncMock(return_value=True),
            "save_settings": AsyncMock(), "user_client": AsyncMock(),
            "control_bot": AsyncMock(), "alert": AsyncMock(), "ADMIN_ID": 123,
        }.items():
            ctx = patch.object(bot, name, value, create=True)
            ctx.start()
            self.addCleanup(ctx.stop)

    def tearDown(self):
        self.event.reply.assert_not_awaited()
        bot.save_settings.assert_not_awaited()
        self.assertFalse(bot.user_client.mock_calls)

    async def test_matches_group_plan_without_changing_poster(self):
        before = deepcopy(self.settings)
        expected = build_plan(self.settings, self.products)
        await bot.on_saved_command(self.event)
        self.message.edit.assert_awaited_once_with(
            expected.text, parse_mode=None, link_preview=False,
            formatting_entities=bot.to_telethon_entities(expected.entities, True))
        entities = self.message.edit.await_args.kwargs["formatting_entities"]
        self.assertTrue(any(isinstance(e, MessageEntityCustomEmoji) for e in entities))
        self.assertEqual(self.settings, before)

    async def test_no_price_is_only_for_this_copy(self):
        before = deepcopy(self.settings)
        self.event.raw_text = "/list noprice"
        await bot.on_saved_command(self.event)
        text = self.message.edit.await_args.args[0]
        self.assertIn("CapCut Pro", text)
        self.assertNotIn("USDT", text)
        self.assertNotIn("2.85", text)
        self.assertEqual(before, self.settings)
        self.event.raw_text = "/list"
        await bot.on_saved_command(self.event)
        self.assertIn("2.85 USDT", self.message.edit.await_args.args[0])

    async def test_dollar_list_and_one_time_hidden_price(self):
        self.settings["emoji_slots"]["_show_usdt"] = False
        await bot.on_saved_command(self.event)
        text = self.message.edit.await_args.args[0]
        self.assertIn("$ 2.85", text)
        self.assertNotIn("USDT", text)
        self.event.raw_text = "/list noprice"
        await bot.on_saved_command(self.event)
        self.assertNotIn("$", self.message.edit.await_args.args[0])

    async def test_unicode_fallback_keeps_text(self):
        self.message.edit.side_effect = [DocumentInvalidError(None), None]
        await bot.on_saved_command(self.event)
        first, second = self.message.edit.await_args_list
        self.assertEqual(first.args, second.args)
        self.assertFalse(any(isinstance(e, MessageEntityCustomEmoji)
                             for e in second.kwargs["formatting_entities"]))

    async def test_catalog_failure_does_not_publish_old_prices(self):
        bot.fetch_products.side_effect = CatalogError("offline")
        await bot.on_saved_command(self.event)
        self.assertIn("Live list unavailable", self.message.edit.await_args.args[0])

    async def test_edit_wait_does_not_trigger_retries(self):
        self.message.edit.side_effect = FloodWaitError(None, 60)
        await bot.on_saved_command(self.event)
        self.message.edit.assert_awaited_once()
        self.assertIn("60s", bot.alert.await_args.args[0])

    async def test_does_not_overwrite_notes_captions_or_forwards(self):
        self.event.raw_text = "/list keep this note"
        await bot.on_saved_command(self.event)
        self.event.raw_text = "/list"
        self.message.media = object()
        await bot.on_saved_command(self.event)
        self.message.media = None
        self.message.fwd_from = object()
        await bot.on_saved_command(self.event)
        self.message.edit.assert_not_awaited()
        bot.fetch_products.assert_not_awaited()
