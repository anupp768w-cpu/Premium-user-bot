import json
import struct
import unittest
from unittest.mock import patch, AsyncMock

from catalog import parse_catalog
from core import build_plan, merge_settings
from logo_pack import PackError, _telegram, icon_png, pack_entries, pack_images, payment_png, sync_pack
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
        "emoji_slots": {"_include_sold_out": False,
                        "_brand_pack": {"claude": {"id": "1234567890123456789", "fallback": "🟠"}},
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
        self.assertIn("Sold out", on.text)
        self.assertIn("Proton VPN", off.text)
        self.assertNotIn("sold out", off.text.lower())
        self.assertNotIn("❌", off.text)
        self.assertFalse(any(e["type"] == "strike" for e in off.entities))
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
        for label in ("HMA VPN", "Key Hama Android PC", "HideMyAss", "H.M.A. VPN"):
            self.assertEqual(brand_slug({"name": label}), "hma")
        for label in ("Cap Cut", "CapCut Pro", "Cap-Cut", "CapCutPro"):
            self.assertEqual(brand_slug({"name": label}), "capcut")
        self.assertEqual(brand_slug({"key": "key_hma_android_pc_20_30_days"}), "hma")
        self.assertFalse(brand_slug({"name": "Android PC key", "category": "VPN"}))
        for title, slug in [("Express VPN 30 Days", "expressvpn"),
                            ("Codex Phone Verification CDK", "openai"),
                            ("Amazon prime Vedio 6m", "primevideo"),
                            ("MUSE AI", "museai"), ("New PayPal Account", "paypal")]:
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


def telegram_set(slugs):
    stickers = [{"emoji": alt, "custom_emoji_id": str(1000000000000 + i)}
                for i, (name, alt) in enumerate(PACK_EMOJIS.items()) if name in slugs]
    return {"sticker_type": "custom_emoji", "stickers": stickers}


async def inline(func, *args):
    return func(*args)


class LogoSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_add_capcut_and_hma_to_old_pack_once(self):
        old = telegram_set(set(PACK_EMOJIS) - {"capcut", "hma"})
        full = telegram_set(PACK_EMOJIS)
        # Telegram can normalize optional emoji variation selectors.
        for entry in full["stickers"]:
            if entry["emoji"] in ("✂", "🛡"):
                entry["emoji"] += "\ufe0f"
        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack.asyncio.sleep", AsyncMock()),
              patch("logo_pack._telegram", side_effect=[old, True, True, full, full]) as api):
            saved, _ = await sync_pack("dummy", 123, "ExampleBot")
            again, _ = await sync_pack("dummy", 123, "ExampleBot")
        self.assertEqual(again, saved)
        uploads = [c for c in api.call_args_list if c.args[1] == "addStickerToSet"]
        self.assertEqual([next(iter(c.args[3])) for c in uploads], ["capcut", "hma"])
        self.assertEqual(len(saved), len(PACK_EMOJIS))
        items = parse_catalog({"ok": True, "products": [
            {"key": "capcut_pro_1_month_fw", "name": "Capcut Pro 1 Month Fw",
             "brand": "capcut", "stock": 4, "usd": "2.85"},
            {"key": "key_hma_android_pc_20_30_days", "name": "Key Hma Android Pc 20 30 Days",
             "category": "VPN", "stock": 35, "usd": "1.045"},
        ]})
        settings = merge_settings({"selected": [p["key"] for p in items],
                                   "emoji_slots": {"_brand_pack": saved}})
        self.assertIn("CapCut · ✅", logo_setup_screen(settings).text)
        self.assertIn("HMA VPN · ✅", logo_setup_screen(settings).text)
        plan = build_plan(settings, items)
        self.assertEqual(plan.logo_counts, {"pack": 2})
        self.assertEqual([e["document_id"] for e in plan.entities if e["type"] == "custom_emoji"][:2],
                         [int(saved[k]["id"]) for k in ("capcut", "hma")])
        self.assertIn("1.045 USDT", plan.text)

    def test_bundled_artwork(self):
        images = pack_images(PACK_EMOJIS)
        self.assertEqual(set(images), set(PACK_EMOJIS))
        self.assertEqual(len(set(images.values())), len(images))
        for png in images.values():
            self.assertEqual(struct.unpack(">II", png[16:24]), (100, 100))
            self.assertLess(len(png), 64 * 1024)

    async def test_pack_is_created_only_once(self):
        full = telegram_set(PACK_EMOJIS)
        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack._telegram", side_effect=[None, True, full, full]) as api):
            first = await sync_pack("dummy", 123, "ExampleBot")
            second = await sync_pack("dummy", 123, "ExampleBot")
        self.assertEqual(first, second)
        self.assertEqual(api.call_args_list[1].args[1], "createNewStickerSet")
        self.assertEqual(api.call_args_list[1].args[2]["user_id"], "123")
        self.assertEqual(api.call_count, 4)
        self.assertEqual(set(api.call_args_list[1].args[3]), set(PACK_EMOJIS))

    async def test_existing_pack_repairs_products_with_payments_already_present(self):
        old = {"openai", "linkedin", "primevideo", "binance", "upi",
               "adobe", "canva", "microsoft", "windows"}
        missing = set(PACK_EMOJIS) - old
        responses = [telegram_set(old)] + [True] * len(missing) + [telegram_set(PACK_EMOJIS)]
        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack.asyncio.sleep", AsyncMock()),
              patch("logo_pack._telegram", side_effect=responses) as api):
            saved, _ = await sync_pack("dummy", 123, "ExampleBot")
        uploads = api.call_args_list[1:-1]
        self.assertTrue(all(call.args[1] == "addStickerToSet" for call in uploads))
        self.assertEqual({next(iter(call.args[3])) for call in uploads}, missing)
        products = parse_catalog({"ok": True, "products": [
            {"key": str(i), "name": name, "stock": 1, "usd": 1} for i, name in enumerate([
                "100$ API Claude - 30 days", "API CLAUDE 10M", "Gemini Plus 12m Links",
                "Apple Music 5m", "Spotify 3m Reedem Link", "Codex Phone Verification CDK",
                "MUSE AI 4B STABLE ACCOUNT", "Linkedin Career 3m", "New PayPal Account",
                "Amazon prime Vedio 6m", "Amazon Prime Video 1m", "Express VPN 30 Days",
                "Proton Vpn 14 28 Days", "ChatGPT Plus 1-Month Private Account Icloud UPI - NW"
            ])
        ]})
        settings = merge_settings({"selected": [p["key"] for p in products],
                                   "emoji_slots": {"_brand_pack": pack_entries(telegram_set(old))}})
        self.assertEqual(build_plan(settings, products).logo_counts,
                         {"pack": 5, "brand": 7, "category": 2})
        settings["emoji_slots"]["_brand_pack"] = saved
        self.assertEqual(build_plan(settings, products).logo_counts, {"pack": 14})

    async def test_interrupted_sync_resumes_without_duplicates(self):
        old = telegram_set(set(PACK_EMOJIS) - {"upi", "claude"})
        partial = telegram_set(set(PACK_EMOJIS) - {"claude"})
        responses = [old, True, PackError("limit"), partial, partial, True, telegram_set(PACK_EMOJIS)]
        with (patch("logo_pack.asyncio.to_thread", inline),
              patch("logo_pack.asyncio.sleep", AsyncMock()),
              patch("logo_pack._telegram", side_effect=responses) as api):
            saved, _ = await sync_pack("dummy", 123, "ExampleBot")
            self.assertIn("upi", saved)
            self.assertNotIn("claude", saved)
            saved, _ = await sync_pack("dummy", 123, "ExampleBot")
        self.assertEqual(set(saved), set(PACK_EMOJIS))
        self.assertEqual(set(api.call_args_list[5].args[3]), {"claude"})
