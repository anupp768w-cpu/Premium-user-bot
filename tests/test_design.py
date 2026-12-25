"""Telegram formatting and private design drafts, with no external services."""
import itertools
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telethon import TelegramClient, types

from catalog import parse_catalog
from core import build_plan, merge_settings
from design import Design, STYLES, TEMPLATES
from logos import LAYOUTS
from panel import PanelState, design_buttons, home_screen
from render import utf16_len, utf16_slice
from wording import message_text

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


def sample():
    products = parse_catalog({"ok": True, "products": [
        {"key": "zero", "name": "Apple Music", "stock": 0, "usd": "0.22"},
        {"key": "muse", "name": "Muse AI", "stock": 4, "usd": "0.57"},
        {"key": "api", "name": "API Claude", "stock": 7, "usd": "1.05"},
    ]})
    settings = merge_settings({
        "selected": [{"key": "zero", "always": True}, "muse", "api"],
        "headlines": ["🌙 Store picks"], "emoji_slots": {
            "_names": {"muse": "MUSE 4B"}, "_show_stock": False,
            "_stars_group": {"id": "102", "hash": "2"},
            "_muse_logo": {"id": "786", "fallback": "🟣"},
            "upi": {"id": "121", "fallback": "📲"},
        },
    })
    return products, settings


class DesignTests(unittest.TestCase):
    def test_all_combinations_and_nested_entities(self):
        products, settings = sample()
        for values in itertools.product(TEMPLATES, STYLES, LAYOUTS):
            design = Design(*values)
            with self.subTest(design=design):
                current = {**settings, **design.patch(settings)}
                self.assertEqual(Design.current(current), design)
                self.assertEqual(Design.parse(design.code), design)
                plan = build_plan(current, products)
                # A featured product may also be named in the introduction.
                # Verify each row exactly once in the list itself.
                self.assertEqual(plan.text.count("🌙 Store picks"), 1)
                intro, _ = message_text(design, 0, plan.items, {"muse": "MUSE 4B"}, show_stock=False)
                self.assertTrue(intro)
                self.assertEqual(plan.text.count(intro), 1)
                text = plan.text.split(intro, 1)[1]
                for item in ("Apple Music", "Binance Pay", "UPI", "0.57 USDT",
                             "@TheCupponsStoreBot", "MUSE 4B"):
                    self.assertEqual(text.count(item), 1)
                self.assertLess(text.index("Apple Music"), text.index("MUSE 4B"))
                self.assertLess(text.index("MUSE 4B"), text.index("API Claude"))
                self.assertNotIn("left", text)
                self.assertNotIn("in stock", text)
                self.assertNotIn("💎", text)
                if design.template == "price":
                    self.assertLess(text.index("0.57 USDT"), text.index("MUSE 4B"))
                if design.template == "numbered":
                    self.assertIn("02   🟣", text)
                slices = []
                for entity in bot.to_telethon_entities(plan.entities, True):
                    bytes(entity)
                    value = utf16_slice(plan.text, entity.offset, entity.length)
                    self.assertEqual(utf16_len(value), entity.length)
                    slices.append((type(entity), value))
                self.assertIn((types.MessageEntityCustomEmoji, "🟣"), slices)
                self.assertIn((types.MessageEntityCustomEmoji, "📲"), slices)
                self.assertNotIn("Sold out", text)
                self.assertFalse(any(t is types.MessageEntityStrike for t, _ in slices))
                self.assertIn((types.MessageEntityMention, "@TheCupponsStoreBot"), slices)
                quotes = [v for t, v in slices if t is types.MessageEntityBlockquote]
                if design.style == "studio":
                    self.assertIn("3 products", quotes.pop(0))
                if design.style == "edition":
                    self.assertIn("03 ITEMS", plan.text)
                    self.assertLess(text.index("@TheCupponsStoreBot"), text.index("Binance Pay"))
                expected = {"cards": 3, "spotlight": 1, "collection": 1}
                self.assertEqual(len(quotes), expected.get(design.template, 0))
                if design.template == "spotlight":
                    self.assertTrue(quotes[0].startswith("FEATURED\n🟣 MUSE 4B"))
                if design.template == "collection":
                    self.assertEqual(quotes[0].count("USDT"), 3)
                    self.assertNotIn("Binance Pay", quotes[0])
                if design.template == "ledger":
                    self.assertEqual([v for t, v in slices if t is types.MessageEntityCode],
                                     ["0.22", "0.57", "1.05"])
                if design.template == "outline":
                    self.assertIn("┌─", text)
                    self.assertIn("├─", text)
                    self.assertIn("└─", text)
                current["emoji_slots"]["_show_stock"] = True
                on = build_plan(current, products)
                self.assertIn("4 left", on.text)
                self.assertIn("7 in stock", on.text)
                self.assertEqual(on.text.count("Sold out"), 1)
                self.assertEqual([utf16_slice(on.text, e["offset"], e["length"])
                                  for e in on.entities if e["type"] == "strike"], ["Apple Music"])
                buttons = design_buttons(design, Design())
                callbacks = {data for row in buttons for _, data in row}
                for key in TEMPLATES:
                    self.assertIn("design:" + Design(key, design.style, design.layout).code, callbacks)
                for key in STYLES:
                    self.assertIn("design:" + Design(design.template, key, design.layout).code, callbacks)
                for row in buttons:
                    self.assertLessEqual(len(row), 3)
                    for _, data in row:
                        self.assertLessEqual(len(data.encode()), 64)
                        if ":" in data:
                            self.assertIsNotNone(Design.parse(data.split(":", 1)[1]))

    def test_preserve_preferences_and_fallback(self):
        products, settings = sample()
        original = deepcopy(settings)
        candidate = Design("cards", "press", "stacked").patch(settings)
        self.assertEqual(settings, original)
        for key, value in settings["emoji_slots"].items():
            self.assertEqual(candidate["emoji_slots"][key], value)
        self.assertIn("design", [d for row in home_screen(settings).buttons for _, d in row])
        baseline = build_plan(settings, products)
        settings["emoji_slots"].update(_template=[], _style="missing", _layout=1)
        self.assertEqual(build_plan(settings, products), baseline)
        self.assertFalse(Design.parse("cards:clean:invalid"))
        self.assertFalse(Design.parse("cards:clean:compact:extras"))


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.products, self.settings = sample()
        self.control = SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock())
        self.event = SimpleNamespace(chat_id=123, sender_id=123, message_id=444, answer=AsyncMock())
        self.save = AsyncMock()
        self.home = AsyncMock()
        self.fetch = AsyncMock(return_value=self.products)
        self.enterContext(patch.multiple(
            bot, stars_panel=None, panel_state=PanelState(), ADMIN_ID=123, control_bot=self.control,
            save_settings=self.save, load_settings=AsyncMock(return_value=self.settings),
            user_is_premium=AsyncMock(return_value=True), show_screen=self.home,
            fetch_products=self.fetch, catalog_cached=AsyncMock(return_value=self.products)))

    async def tap(self, code):
        self.event.data = code.encode()
        await bot.on_panel_callback(self.event)

    async def test_preview_edits_private_message_and_apply_only_saves_design(self):
        draft = Design("cards", "clean", "stacked")
        await self.tap("design")
        await self.tap("design:" + draft.code)
        self.save.assert_not_awaited()
        args, kwargs = self.control.edit_message.await_args
        self.assertEqual(args[:2], (123, 444))
        expected = build_plan({**self.settings, **draft.patch(self.settings)}, self.products)
        self.assertEqual(args[2], expected.text)
        self.assertEqual(kwargs["formatting_entities"], bot.to_telethon_entities(expected.entities, True))
        bytes(TelegramClient.build_reply_markup(kwargs["buttons"]))
        await self.tap("apply_design:" + draft.code)
        self.save.assert_awaited_once_with(draft.patch(self.settings))
        self.home.assert_awaited_once()
        self.control.send_message.assert_not_awaited()

    async def test_message_text_previews_preserve_format_until_apply(self):
        await self.tap("words")
        preview = self.control.edit_message.await_args
        self.assertIn("Looking for your next upgrade?", preview.args[2])
        data = next(b.type.data.decode() for row in preview.kwargs["buttons"]
                    for b in row if b.type.data.endswith(b":price"))
        await self.tap(data)
        preview = self.control.edit_message.await_args
        self.assertIn("Start with MUSE 4B at 0.57 USDT", preview.args[2])
        self.save.assert_not_awaited()
        confirm = next(b.type.data.decode() for row in preview.kwargs["buttons"]
                       for b in row if b.type.data.startswith(b"apply_design:"))
        await self.tap(confirm)
        self.save.assert_awaited_once_with(Design(wording="price").patch(self.settings))
        self.control.send_message.assert_not_awaited()

    async def test_invalid_or_nonprivate_preview_never_applies(self):
        await self.tap("apply_design:bad")
        self.event.chat_id = -101
        await self.tap("apply_design:cards:clean:stacked")
        self.control.edit_message.assert_not_awaited()
        self.event.chat_id = 123
        self.fetch.return_value = []
        await self.tap("apply_design:cards:clean:stacked")
        self.save.assert_not_awaited()
        self.assertFalse(any(b.type.data.startswith(b"apply_design:")
                             for row in self.control.edit_message.await_args.kwargs["buttons"]
                             for b in row))
