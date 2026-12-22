"""Core posting logic, independent of Telegram/Supabase adapters.

bot.py injects: fetch_products(), a sender (send/edit/delete), alert(),
and save_state(). That keeps the cycle rules unit-testable with mocks:

- fresh catalog every cycle; fetch failure -> skip + alert, never stale
- only selected products; per-product always/stock-only flags
- delete previous list after the new one lands (default on)
- edit-instead option; panel changes apply next cycle (settings re-read)
"""

import random
from dataclasses import dataclass, field

from autoemoji import logo_source_counts, merge_slots
from catalog import CatalogError, normalise_selection, select_products
from render import (
    footer_parts, normalise_brand_emojis, normalise_emoji_slots, render_list,
)

MIN_INTERVAL = 20          # floor, taaki Anup ka 30s cycle chal sake
DEFAULT_INTERVAL = 30

DEFAULT_SETTINGS = {
    "enabled": False,
    "group_target": "",
    "interval_seconds": DEFAULT_INTERVAL,
    "jitter_seconds": 10,
    "selected": [],
    "emoji_slots": {},        # manual premium slot overrides
    "auto_emoji_slots": {},   # packs se auto-fetched, cache
    "brand_emojis": {},       # manual per-product overrides
    "auto_logos": True,       # product logo/icon automatic
    "footer_mode": "bot",
    "bot_username": "TheCupponsStoreBot",
    "own_username": "",
    "footer_text": "",
    "delete_previous": True,
    "edit_instead": False,
    "last_posted": {},
}


def merge_settings(raw):
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        settings.update({k: v for k, v in raw.items() if v is not None})
    settings["selected"] = normalise_selection(settings.get("selected"))
    try:
        settings["interval_seconds"] = max(
            int(settings.get("interval_seconds") or DEFAULT_INTERVAL), MIN_INTERVAL)
    except (TypeError, ValueError):
        settings["interval_seconds"] = DEFAULT_INTERVAL
    if not isinstance(settings.get("last_posted"), dict):
        settings["last_posted"] = {}
    return settings


def jitter(settings):
    try:
        top = int(settings.get("jitter_seconds", 10))
    except (TypeError, ValueError):
        top = 10
    return random.uniform(0, max(0, min(top, 60)))


@dataclass
class PostPlan:
    text: str
    entities: list
    items: list
    missing: list = field(default_factory=list)
    hidden: list = field(default_factory=list)
    logo_counts: dict = field(default_factory=dict)


class SkipCycle(Exception):
    """Is cycle me post nahi jayega; message owner alert ke liye hai."""


def build_plan(settings, products):
    if not settings.get("selected"):
        raise SkipCycle("Koi product select nahi hai. Panel me Products se "
                        "select karo, phir post hoga.")
    items, missing, hidden = select_products(products, settings["selected"])
    if not items:
        raise SkipCycle(
            "Selected products me se koi list me dikhane layak nahi hai "
            f"(hidden sold-out: {', '.join(hidden) or '-'}; "
            f"catalog me nahi mile: {', '.join(missing) or '-'}). Post skip kiya.")
    footer = footer_parts(
        mode=settings.get("footer_mode") or "bot",
        bot_username=settings.get("bot_username"),
        own_username=settings.get("own_username") or "",
        custom_text=settings.get("footer_text") or "",
    )
    # Premium slots automatic aate hain (packs se cached); manual
    # override hamesha jeet-ta hai. Product logos bhi automatic hain.
    slots = merge_slots(
        normalise_emoji_slots(settings.get("emoji_slots")),
        normalise_emoji_slots(settings.get("auto_emoji_slots")))
    brands = normalise_brand_emojis(settings.get("brand_emojis"))
    auto_logos = settings.get("auto_logos", True) is not False
    text, entities = render_list(
        items, footer=footer, emoji_slots=slots, brand_emojis=brands,
        auto_logos=auto_logos)
    return PostPlan(text=text, entities=entities, items=items,
                    missing=missing, hidden=hidden,
                    logo_counts=logo_source_counts(items, brands, auto_logos))


async def run_cycle(settings, fetch_products, sender, alert, save_state,
                    force=False):
    """Ek list post. Return bheja gaya message_id ya None (skip/fail).

    sender protocol (async): send(plan)->id, edit(id, plan)->id,
    delete(id). alert(text) owner ko batata hai. save_state(last_posted)
    persist karta hai.
    """
    if not settings.get("group_target"):
        await alert("Koi group set nahi hai. Panel me Group se set karo.")
        return None
    if not force and not settings.get("enabled"):
        return None
    try:
        products = await fetch_products()
    except CatalogError as e:
        await alert(f"Live catalog nahi mila, is cycle me post skip kiya "
                    f"(purana price post nahi hoga). {e}")
        return None
    try:
        plan = build_plan(settings, products)
    except SkipCycle as e:
        await alert(str(e))
        return None

    last_posted = dict(settings.get("last_posted") or {})
    prev_id = (last_posted.get("message_id")
               if last_posted.get("group") == settings["group_target"] else None)
    message_id = None
    if settings.get("edit_instead") and prev_id:
        try:
            message_id = await sender.edit(int(prev_id), plan)
        except Exception as e:  # edit fail -> naya post, purana delete hoga
            print(f"edit failed, naya post bhej raha hu: {e!r}")
            message_id = None
    if message_id is None:
        message_id = await sender.send(plan)
        if settings.get("delete_previous", True) and prev_id \
                and int(prev_id) != int(message_id):
            try:
                await sender.delete(int(prev_id))
            except Exception as e:
                print(f"purana post delete nahi hua: {e!r}")
    last_posted = {"group": settings["group_target"],
                   "message_id": message_id,
                   "keys": [p["key"] for p in plan.items]}
    await save_state(last_posted)
    return message_id
