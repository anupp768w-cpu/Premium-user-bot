"""English post text, independent of the Telegram layout and typography."""
from dataclasses import dataclass
from decimal import Decimal

from catalog import format_price, strip_urls


@dataclass(frozen=True)
class Message:
    label: str
    title: str
    intro: str
    action: str


# Keys also identify the suggested message for each layout. A fixed message
# can be used with any layout. Only these trusted strings are interpolated.
MESSAGES = {
    "classic": Message("Welcome", "Today's picks",
                       "Looking for your next upgrade? Here’s what you can order today.",
                       "Shop at"),
    "price": Message("Budget", "Find your price",
                     "Start with {cheapest} at {minimum} USDT, the lowest price on this list.",
                     "Check prices at"),
    "spotlight": Message("Featured", "In the spotlight",
                         "Today’s pick is {first} for {price} USDT.",
                         "Get it from"),
    "ledger": Message("Compare", "Price check",
                      "Comparing plans? Check the full price alongside the duration to see which works best for you.",
                      "View plans at"),
    "collection": Message("Selection", "Selected for you",
                          "Take a look at {selection} from our catalog. Check the plan details before you decide.",
                          "Browse at"),
    "outline": Message("Renewal", "Time to renew?",
                       "Subscription ending soon? Check your renewal date and choose how long you want to stay covered.",
                       "Find your next plan at"),
    "cards": Message("Plan guide", "Choose your plan",
                     "Similar names can mean different plans. Check the duration and account type before ordering.",
                     "See plan details at"),
    "numbered": Message("How to order", "Ready to order?",
                        "Pick a product below. At checkout, confirm the exact plan and price before you pay.",
                        "Start your order at"),
    "mini": Message("Quick pick", "The shortlist",
                    "Already know what you want? Here are today's prices at a glance.",
                    "Order now at"),
}


def message_pool(design):
    if design.wording == "plain":
        return []
    if design.wording == "rotate":
        keys = list(MESSAGES)
        start = keys.index(design.template)
        return [MESSAGES[key] for key in keys[start:] + keys[:start]]
    key = design.template if design.wording == "match" else design.wording
    return [MESSAGES[key]]


def message_text(design, index, items, names):
    pool = message_pool(design)
    if not pool:
        return "", ""
    message = pool[index % len(pool)]
    available = [item for item in items if item["stock"] > 0]
    if not available:
        return "These products are currently sold out. Check back for updates.", "View the store at"

    def name(item):
        return strip_urls(names.get(item["key"])) or strip_urls(item["name"]) or item["key"]

    first = available[0]
    cheapest = min(available, key=lambda item: Decimal(str(item["usd"])))
    intro = message.intro.format(
        first=name(first), price=format_price(first["usd"]),
        cheapest=name(cheapest), minimum=format_price(cheapest["usd"]),
        selection="one product" if len(available) == 1 else f"{len(available)} products")
    return intro, message.action
