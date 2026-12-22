import json
import struct
import unittest
from unittest.mock import patch, AsyncMock

from catalog import parse_catalog
from core import build_plan, merge_settings
from logo_pack import PackError, _telegram, icon_png, pack_entries, payment_png, sync_pack
from logos import PACK_EMOJIS
from logos import brand_slug, show_stock
from panel import PanelState, apply_callback, home_screen, logo_setup_screen
from render import utf16_slice


def rows():
    return parse_catalog({"ok": True, "products": [
        {"name": "API Claude", "brand": "claude", "key": "a", "stock": 6, "usd": "2.66"},
        {"name": "Gemini Plus", "key": "b", "stock": 2, "usd": "1.98"},
        {"name": "Apple Music", "key": "c", "stock": 0, "usd": "0.228"},
        {"name": "Proton VPN", "key": "d", "stock": 0, "usd": "0.855"},
    ]})


def setup():
    return merge_settings({
        "selected": ["a", "b", "c", {"key": "d", "always": True}],
        "emoji_slots": {"_brand_pack": {"claude": {"id": "1234567890123456789", "fallback": "🟠"}},
                        "price": {"id": "163", "fallback": "💎"}},
    })


class DisplayTests(unittest.TestCase):
    def test_stock_toggle_and_slot_edit(self):
        settings = setup()
        on = build_plan(settings, rows())
        self.assertIn("6 in stock", on.text)
        self.assertIn("⚠️ 2 left", on.text)
        self.assertTrue(show_stock(settings))
        for action in ("toggle_stock", "emoji_clear:price"):
            settings.update(apply_callback(action, settings, PanelState()).patch)
        settings = merge_settings(json.loads(json.dumps(settings)))
        self.assertFalse(show_stock(settings))
        off = build_plan(settings, rows())
        self.assertNotIn("stock", off.text.lower())
        self.assertNotIn("left", off.text)
        self.assertIn("2.66 USDT\n", off.text)
        self.assertIn("Sold out", off.text)
        self.assertEqual(on.hidden, off.hidden)
        self.assertEqual(off.hidden, ["c"])
        self.assertEqual(off.logo_counts["pack"], 1)
        self.assertIn(("📦 Show stock: OFF", "toggle_stock"),
                      sum(home_screen(settings).buttons, []))
        settings.update(apply_callback("toggle_stock", settings, PanelState()).patch)
        self.assertIn("6 in stock", build_plan(settings, rows()).text)

    def test_logo_priority_and_offsets(self):
        items, settings = rows(), setup()
        def docs():
            plan = build_plan(settings, items)
            return {e["document_id"]: utf16_slice(plan.text, e["offset"], e["length"])
                    for e in plan.entities if e["type"] == "custom_emoji"}
        self.assertEqual(docs()[1234567890123456789], "🟠")
        self.assertFalse(items[0]["brand_emoji_id"])
        settings["auto_logos"] = False
        self.assertNotIn(1234567890123456789, docs())
        settings["auto_logos"] = True
        items[0]["brand_emoji_id"] = "222222222222"
        self.assertIn(222222222222, docs())
        settings["brand_emojis"] = {"a": {"id": "333333333333", "fallback": "💡"}}
        self.assertEqual(docs()[333333333333], "💡")
        self.assertNotIn(222222222222, docs())

    def test_flat_price_list_and_payment_offsets(self):
        items, settings = rows(), setup()
        items[0]["category"] = items[3]["category"] = "AI Tools"
        items[1]["category"] = "Music"
        settings["emoji_slots"]["_brand_pack"].update({
            "binance": {"id": "701", "fallback": "🟡"},
            "upi": {"id": "702", "fallback": "📲"},
        })
        settings["auto_emoji_slots"] = {"category": {"id": "11", "fallback": "🏷️"},
                                        "price": {"id": "22", "fallback": "💎"}}
        plan = build_plan(settings, items)
        self.assertNotIn("AI Tools", plan.text)
        self.assertNotIn("Music", plan.text)
        self.assertNotIn("💎", plan.text)
        self.assertIn("API Claude — 2.66 USDT", plan.text)
        self.assertLess(plan.text.index("Gemini Plus"), plan.text.index("Proton VPN"))
        self.assertEqual(plan.text.count("Binance Pay"), 1)
        self.assertEqual(plan.text.count("UPI"), 1)
        self.assertIn("Pay via  🟡 Binance Pay  ·  📲 UPI", plan.text)
        entities = {(e.get("document_id", e["type"]), utf16_slice(
            plan.text, e["offset"], e["length"])) for e in plan.entities}
        self.assertIn((701, "🟡"), entities)
        self.assertIn((702, "📲"), entities)
        self.assertIn(("bold", "2.66 USDT"), entities)
        self.assertIn(("mention", "@TheCupponsStoreBot"), entities)

    def test_manual_payment_and_plain_fallback(self):
        settings = setup()
        settings["footer_mode"] = "none"
        settings["emoji_slots"]["_brand_pack"]["upi"] = {"id": "703", "fallback": "📲"}
        settings["emoji_slots"]["upi"] = {"id": "704", "fallback": "📱"}
        plan = build_plan(settings, rows())
        self.assertIn("🟡 Binance Pay  ·  📱 UPI", plan.text)
        self.assertNotIn("@TheCupponsStoreBot", plan.text)
        self.assertIn(704, [e.get("document_id") for e in plan.entities])
        self.assertNotIn(703, [e.get("document_id") for e in plan.entities])
        for slug in ("binance", "upi"):
            self.assertEqual(struct.unpack(">II", payment_png(slug)[16:24]), (100, 100))

    def test_catalog_brand_aliases(self):
        for title, slug in [("Express VPN 30 Days", "expressvpn"),
                            ("Codex Phone Verification CDK", "openai"),
                            ("Amazon prime Vedio 6m", "primevideo"),
                            ("MUSE AI", ""), ("New PayPal Account", "paypal")]:
            self.assertEqual(brand_slug({"name": title}), slug)
        self.assertEqual(brand_slug({"name": "unknown", "brand": "spotify"}), "spotify")

    def test_setup_requires_separate_action(self):
        self.assertFalse(apply_callback("logo_setup", {}, PanelState()).action)
        self.assertIn("public", logo_setup_screen({}).text)
        self.assertEqual(apply_callback("create_logos", {}, PanelState()).action, "create_logos")

    def test_png_and_emoji_map(self):
        svg = '<svg fill="#123456"><path d="M0 0H24V24H0Z"/></svg>'
        png = icon_png("claude", svg)
        self.assertEqual(struct.unpack(">II", png[16:24]), (100, 100))
        with self.assertRaises(PackError):
            icon_png("claude", "<svg><image href='file:///example'/></svg>")
        self.assertEqual(len(set(PACK_EMOJIS.values())), len(PACK_EMOJIS))
        self.assertEqual(pack_entries({"sticker_type": "custom_emoji", "stickers": [
            {"emoji": "▶️", "custom_emoji_id": "1234567890"},
            {"emoji": "💳", "custom_emoji_id": "2345678901"},
        ]})["youtube"]["id"], "1234567890")

    def test_multipart_and_not_found(self):
        with patch("logo_pack.http.client.HTTPSConnection") as connection:
            conn = connection.return_value
            conn.getresponse.return_value.read.return_value = (
                b'{"ok": false,"error_code":400,"description":"Bad Request: STICKERSET_INVALID"}')
            self.assertIsNone(_telegram("dummy", "getStickerSet", {"name": "sample"}))
            conn.getresponse.return_value.read.return_value = b'{"ok":true,"result":true}'
            _telegram("dummy", "createNewStickerSet", {"name": "sample"},
                      {"claude": ("claude.png", b"fake", "image/png")})
            self.assertIn(b'filename="claude.png"', conn.request.call_args.kwargs["body"])


class LogoSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_pack_is_created_only_once(self):
        existing = {"sticker_type": "custom_emoji", "stickers": [
            {"emoji": "🟠", "custom_emoji_id": "1000000000000"},
            {"emoji": "🟡", "custom_emoji_id": "1000000000001"},
            {"emoji": "📲", "custom_emoji_id": "1000000000002"}]}
        async def inline(func, *args):
            return func(*args)

        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack._telegram", side_effect=[None, True, existing, existing]) as api,
              patch("logo_pack.download_icons", AsyncMock(return_value={"claude": b"png"})) as download):
            first = await sync_pack(None, "dummy", 123, "ExampleBot")
            second = await sync_pack(None, "dummy", 123, "ExampleBot")
        self.assertEqual(first, second)
        self.assertEqual(first[0]["claude"]["id"], "1000000000000")
        self.assertEqual(api.call_args_list[1].args[1], "createNewStickerSet")
        self.assertEqual(api.call_args_list[1].args[2]["user_id"], "123")
        self.assertEqual(api.call_count, 4)
        download.assert_awaited_once()

        self.assertEqual(set(api.call_args_list[1].args[3]), {"claude", "binance", "upi"})

    async def test_existing_pack_appends_only_missing_payment_marks(self):
        original = [{"emoji": "🟠", "custom_emoji_id": "110"},
                    {"emoji": "🟡", "custom_emoji_id": "111"}]
        current = {"sticker_type": "custom_emoji", "stickers": original}
        updated = dict(current, stickers=original + [{"emoji": "📲", "custom_emoji_id": "112"}])

        async def inline(func, *args):
            return func(*args)

        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack._telegram", side_effect=[current, True, updated]) as api):
            saved, _ = await sync_pack(None, "dummy", 123, "ExampleBot")
        self.assertEqual(saved["claude"]["id"], "110")
        self.assertEqual(saved["upi"]["id"], "112")
        self.assertEqual(api.call_args_list[1].args[1], "addStickerToSet")
        self.assertEqual(set(api.call_args_list[1].args[3]), {"upi"})
