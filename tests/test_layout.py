import os
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image
from catalog import parse_catalog
from core import build_plan, merge_settings
from logo_pack import PackError, payment_png, prepare_muse_png, publish_muse_logo
from panel import (PanelState, apply_callback, apply_prompt, home_screen, item_screen,
                   layout_screen, muse_screen, selected_screen)
from render import utf16_slice

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


def fixture():
    items = parse_catalog({"ok": True, "products": [
        {"key": "m4", "name": "MUSE AI 4B STABLE ACCOUNT", "stock": 4, "usd": "0.57"},
        {"key": "m1", "name": "Muse AI Account 1 Billion Tokens", "stock": 8, "usd": "1.00"},
    ]})
    settings = merge_settings({
        "selected": ["m4", {"key": "m1", "always": True}],
        "emoji_slots": {"_show_stock": False, "_brand_pack": {
            "museai": {"id": "999", "fallback": "🟣"}}},
    })
    return items, settings


def custom_ids(plan):
    return [e["document_id"] for e in plan.entities if e["type"] == "custom_emoji"]


async def inline(fn, *args):
    return fn(*args)


class PanelLayoutTests(unittest.TestCase):
    def test_three_layouts(self):
        items, settings = fixture()
        state = PanelState(catalog=items)
        self.assertIn("0.57 USDT\n\n🟣", build_plan(settings, items).text)
        for mode in ("compact", "stacked", "spaced"):
            settings.update(apply_callback("layout:" + mode, settings, state).patch)
            plan = build_plan(settings, items)
            self.assertEqual(plan.text.count("\n\n"), int(mode != "compact"))
            self.assertEqual("ACCOUNT\n" in plan.text, mode == "stacked")
            self.assertNotIn("left", plan.text)
            self.assertEqual(custom_ids(plan), [999, 999])
            for entity in plan.entities:
                if entity["type"] == "custom_emoji":
                    self.assertEqual(utf16_slice(plan.text, entity["offset"], entity["length"]), "🟣")
        for screen in (home_screen(settings), layout_screen(settings), muse_screen(settings),
                       selected_screen(settings, state), item_screen(settings, state, "m1")):
            for row in screen.buttons:
                for _, data in row:
                    self.assertLessEqual(len(data.encode()), 64)

    def test_alias_order_and_undo(self):
        items, settings = fixture()
        state = PanelState(catalog=items)
        token = state.key_token("m1")
        for invalid in ("", "x" * 51, "https://bad.example", "@other"):
            self.assertFalse(apply_prompt("alias:" + token, invalid, settings, state).patch)
        settings.update(apply_prompt("alias:" + token, "Mini 1B", settings, state).patch)
        settings.update(apply_callback("move:top:" + token, settings, state).patch)
        plan = build_plan(settings, items)
        self.assertIn("🟣 Mini 1B — 1.00 USDT", plan.text)
        self.assertEqual(settings["selected"][0], {"key": "m1", "always": True})
        self.assertLess(plan.text.index("Mini 1B"), plan.text.index("4B"))
        settings.update(apply_callback("unalias:" + token, settings, state).patch)
        self.assertIn(items[1]["name"], build_plan(settings, items).text)
        self.assertFalse(apply_callback("move:up:old", settings, state).patch)

    def test_muse_override_and_reset(self):
        items, settings = fixture()
        settings["emoji_slots"]["_muse_logo"] = {"id": "123", "fallback": "🌠"}
        self.assertEqual(custom_ids(build_plan(settings, items)), [123, 123])
        settings["brand_emojis"] = {"m1": {"id": "456", "fallback": "🎨"}}
        self.assertEqual(custom_ids(build_plan(settings, items)), [123, 456])
        settings.update(apply_callback("muse_reset", settings, PanelState()).patch)
        self.assertEqual(custom_ids(build_plan(settings, items)), [999, 456])
        self.assertFalse(settings["emoji_slots"]["_show_stock"])

    def test_image_limits_and_format(self):
        for invalid in (b"bad data", b"", b"x" * (5 * 1024 * 1024 + 1)):
            with self.assertRaises(PackError):
                prepare_muse_png(invalid)
        with Image.open(BytesIO(prepare_muse_png(payment_png("upi")))) as image:
            self.assertEqual(image.size, (100, 100))
            self.assertEqual(image.format, "PNG")
            self.assertFalse(image.getexif())


class MuseTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_image_requires_explicit_confirmation(self):
        state = PanelState(prompt="muse_image")
        png = payment_png("upi")
        message = SimpleNamespace(
            file=SimpleNamespace(size=len(png), mime_type="image/png"),
            download_media=AsyncMock(return_value=png))
        event = SimpleNamespace(raw_text="", message=message, sender_id=123, chat_id=123,
                                reply=AsyncMock(), answer=AsyncMock(), message_id=88)
        with (patch.object(bot, "panel_state", state),
              patch.object(bot, "ADMIN_ID", 123), patch.object(bot, "_muse_pending", {}),
              patch.object(bot, "control_bot", SimpleNamespace(
                  get_me=AsyncMock(return_value=SimpleNamespace(username="ExampleBot")),
                  send_message=AsyncMock())),
              patch.object(bot, "publish_muse_logo", AsyncMock(return_value=(
                  {"id": "222", "fallback": "🟣"}, "TestPack"))) as publish,
              patch.object(bot, "show_screen", AsyncMock()),
              patch.object(bot, "save_muse", AsyncMock()) as save,
              patch("bot.asyncio.to_thread", inline)):
            await bot.on_panel_message(event)
            publish.assert_not_awaited()
            event.data = event.reply.call_args.kwargs["buttons"][0][0].type.data
            event.sender_id = 456
            await bot.on_panel_callback(event)
            publish.assert_not_awaited()
            event.sender_id = 123
            await bot.on_panel_callback(event)
            await bot.on_panel_callback(event)
            publish.assert_awaited_once()
            save.assert_awaited_once()

    async def test_muse_pack_reused(self):
        pack = {"sticker_type": "custom_emoji",
                "stickers": [{"emoji": "🟣", "custom_emoji_id": "203"}]}
        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack._telegram", side_effect=[None, True, pack, pack]) as api):
            one = await publish_muse_logo("dummy", 123, "ExampleBot", b"png")
            two = await publish_muse_logo("dummy", 123, "ExampleBot", b"png")
            self.assertEqual(one, two)
            self.assertEqual(api.call_count, 4)
            self.assertEqual(one[0]["id"], "203")

    async def test_custom_emoji_skips_upload(self):
        msg = SimpleNamespace(entities=[{"type": "custom_emoji", "offset": 0,
                                         "length": 2, "document_id": 404}])
        event = SimpleNamespace(raw_text="🟣", message=msg, sender_id=123,
                                chat_id=123, reply=AsyncMock())
        with (patch.object(bot, "ADMIN_ID", 123),
              patch.object(bot, "panel_state", PanelState(prompt="muse_emoji")),
              patch.object(bot, "show_screen", AsyncMock()),
              patch.object(bot, "load_settings", AsyncMock(return_value=fixture()[1])),
              patch.object(bot, "save_settings", AsyncMock()) as save):
            await bot.on_panel_message(event)
            slots = save.call_args.args[0]["emoji_slots"]
            self.assertEqual(slots["_muse_logo"]["id"], "404")
            self.assertIn("_brand_pack", slots)
