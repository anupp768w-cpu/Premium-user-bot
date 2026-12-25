"""Test retail and reseller pricing with local API fixtures only."""
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from catalog import CatalogError, parse_catalog
from core import SkipCycle, build_plan, merge_settings
from logos import reseller_mode
from panel import PanelState, home_screen, status_screen

with patch.dict(os.environ, {
    "API_ID": "1", "API_HASH": "test", "SESSION_STRING": "test",
    "SUPABASE_URL": "https://db.invalid", "SUPABASE_KEY": "test",
    "CONTROL_BOT_TOKEN": "test", "ADMIN_ID": "123",
}):
    import bot


RETAIL = {"ok": True, "products": [
    {"key": "video", "name": "Video 30 days", "usd": 10, "stock": 9},
    {"key": "music", "name": "Music", "usd": 6, "stock": 12},
]}
API = {"ok": True, "discount_percent": "15", "products": [
    {"key": "video", "name": "Video 30 days", "price_usd": "8.875123", "stock": 4},
    {"key": "music", "name": "Music", "price_usd": "5.11", "stock": 8},
]}


class ResellerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.settings = merge_settings({
            "selected": ["video", "music"], "enabled": True, "group_target": "@example",
            "emoji_slots": {"_wording": "price", "_style": "ticket", "_show_payments": False}
        })
        self.draft = deepcopy(self.settings)
        self.draft["emoji_slots"]["_reseller"] = True
        self.requests = []

        def respond(request):
            self.requests.append(request)
            payload = API if str(request.url) == bot.RESELLER_PRODUCTS_URL else RETAIL
            return httpx.Response(200, json=payload)

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        self.addAsyncCleanup(client.aclose)
        self.control = SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock())
        self.event = SimpleNamespace(chat_id=123, sender_id=123, message_id=12, answer=AsyncMock())
        self.save = AsyncMock(side_effect=self.settings.update)
        self.enterContext(patch.multiple(
            bot, create=True, http=client, ADMIN_ID=123, RESELLER_API_KEY="test-only",
            STORE_API_URL="https://retail.invalid/products", panel_state=PanelState(),
            info={"catalog_at": 0}, control_bot=self.control, stars_panel=None,
            load_settings=AsyncMock(return_value=self.settings), save_settings=self.save,
            user_is_premium=AsyncMock(return_value=True), show_screen=AsyncMock()))

    async def tap(self, data):
        self.event.data = data.encode()
        await bot.on_panel_callback(self.event)

    async def test_switch_uses_correct_feed_and_header_and_never_mixes_cache(self):
        for settings in (self.settings, self.draft, self.draft, self.settings):
            await bot.catalog_cached(settings)
        self.assertEqual(len(self.requests), 3)
        retail, reseller, retail_again = self.requests
        for req in (retail, retail_again):
            self.assertNotIn("X-API-Key", req.headers)
        self.assertEqual(str(reseller.url), "https://cupponsstore.shop/api/v1/products")
        self.assertEqual(reseller.headers["X-API-Key"], "test-only")
        self.assertEqual(reseller.method, "GET")

    async def test_preview_enable_and_restore(self):
        self.assertIn("reseller_preview", str(home_screen(self.settings).buttons))
        await self.tap("reseller_preview")
        self.save.assert_not_awaited()
        text = self.control.edit_message.await_args.args[2]
        self.assertIn("Sell for Resellers", text)
        self.assertIn("Start with Music at 5.11 USDT", text)
        self.assertIn("8.88 USDT", text)
        self.assertIn("4 left", text)
        self.assertNotIn("10.00 USDT", text)
        await self.tap("reseller_enable")
        self.assertTrue(reseller_mode(self.settings))
        self.assertIn("Reseller API", status_screen(self.settings, {}).text)
        self.assertIn("reseller_off", str(home_screen(self.settings).buttons))
        with patch.object(bot, "RESELLER_API_KEY", ""):
            await self.tap("reseller_off")
        self.assertFalse(reseller_mode(self.settings))
        self.assertEqual(self.settings["emoji_slots"]["_style"], "ticket")
        self.assertFalse(self.settings["emoji_slots"]["_show_payments"])
        plan = build_plan(self.settings, await bot.fetch_products(self.settings))
        self.assertIn("10.00 USDT", plan.text)
        self.assertNotIn("Sell for Resellers", plan.text)

    async def test_missing_key_or_wrong_chat_never_activates(self):
        self.event.chat_id = -200
        await self.tap("reseller_enable")
        self.event.chat_id = 123
        with patch.object(bot, "RESELLER_API_KEY", ""):
            await self.tap("reseller_preview")
            self.assertIn("RESELLER_API_KEY", self.event.answer.await_args.args[0])
            await self.tap("reseller_enable")
        self.save.assert_not_awaited()
        self.assertFalse(self.requests)

    async def test_one_off_reseller_list_keeps_retail_and_hidden_prices(self):
        message = SimpleNamespace(fwd_from=None, media=None, edit=AsyncMock())
        event = SimpleNamespace(raw_text="/list reseller", message=message)
        await bot.on_saved_command(event)
        self.assertIn("8.88 USDT", message.edit.await_args.args[0])
        self.settings["emoji_slots"]["_show_prices"] = False
        await bot.on_saved_command(event)
        text = message.edit.await_args.args[0]
        self.assertIn("Sell for Resellers", text)
        self.assertNotIn("USDT", text)
        self.assertFalse(reseller_mode(self.settings))
        self.save.assert_not_awaited()

    async def test_api_failure_never_falls_back_or_redirects_the_key(self):
        for status in (301, 401, 403, 429, 503):
            async def handler(req):
                self.requests.append(req)
                return httpx.Response(status, text="test-only", headers={"Location": "https://other.invalid/"})
            self.requests.clear()
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
                with patch.object(bot, "http", client):
                    with self.assertRaises(CatalogError) as error:
                        await bot.fetch_products(self.draft)
                    self.assertNotIn("test-only", str(error.exception))
                    self.assertEqual(len(self.requests), 1)

    def test_no_retail_fallback_for_missing_or_invalid_reseller_rates(self):
        with self.assertRaises(CatalogError):
            parse_catalog(RETAIL, reseller=True)
        with self.assertRaises(SkipCycle):
            build_plan(self.draft, parse_catalog(RETAIL))
        with self.assertRaises(SkipCycle):
            build_plan(self.settings, parse_catalog(API, reseller=True))
        for invalid in ("-1", "NaN", "Infinity", None):
            data = deepcopy(API)
            data["products"][0].update(usd="10", price_usd=invalid)
            plan = build_plan(self.draft, parse_catalog(data, reseller=True))
            self.assertEqual(plan.missing, ["video"])
            self.assertNotIn("Video", plan.text)
            self.assertIn("5.11 USDT", plan.text)

    async def test_dollar_toggle_with_reseller_preview_and_scheduler(self):
        await self.tap("toggle_usdt")
        await self.tap("reseller_preview")
        preview = self.control.edit_message.await_args.args[2]
        self.assertIn("Start with Music at $5.11", preview)
        self.assertIn("$8.88", preview)
        self.assertNotIn("USDT", preview)
        await self.tap("reseller_enable")
        sender = AsyncMock()
        sender.send.return_value = 22
        with (patch.object(bot, "GroupSender", return_value=sender),
              patch.object(bot, "fetch_auto_emoji_slots", AsyncMock())):
            self.assertEqual(await bot.do_cycle(), 22)
        plan = sender.send.await_args.args[0]
        self.assertEqual(plan.text, preview)
        self.assertEqual(str(plan.items[0]["usd"]), "8.875123")

    async def test_scheduler_uses_live_reseller_price(self):
        sender = AsyncMock()
        sender.send.return_value = 22
        with (patch.object(bot, "load_settings", AsyncMock(return_value=self.draft)),
              patch.object(bot, "GroupSender", return_value=sender),
              patch.object(bot, "fetch_auto_emoji_slots", AsyncMock())):
            self.assertEqual(await bot.do_cycle(), 22)
        self.assertIn("8.88 USDT", sender.send.await_args.args[0].text)
