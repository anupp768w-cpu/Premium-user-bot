"""Post text, independent of the Telegram layout and typography."""
from dataclasses import dataclass
from decimal import Decimal

from catalog import price_label, strip_urls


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
                     "Start with {cheapest} at {minimum}, the lowest price on this list.",
                     "Check prices at"),
    "spotlight": Message("Featured", "In the spotlight",
                         "Today’s pick is {first} for {price}.",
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


# Keep the original nine-message rotation stable for existing stores.
EXTRA_MESSAGES = {
    "ask": Message("Enquiry", "Ask about a plan",
                   "Found a plan you like? Send its name and the duration you need.",
                   "Enquire at"),
    "choice": Message("Device guide", "Will it work on your device?",
                      "Check the operating system and device limit before choosing a plan.",
                      "Explore plans at"),
    "note": Message("Quick note", "On the shelf",
                    "Our current selection includes {selection}. Save this list for later.",
                    "Browse at"),
    "pick": Message("First pick", "Take a closer look",
                    "First on our list today is {first}. See which plan suits your routine.",
                    "View details at"),
    "gift": Message("Gift guide", "Choosing a gift?",
                    "Check which apps they already use and whether the plan can be gifted.",
                    "Ask about gifting at"),
    "teams": Message("For teams", "Planning for a team?",
                     "Tell us how many people need access and which tools they use.",
                     "Ask about team plans at"),
}

# Substitute whole messages so a hidden amount never leaves a dangling phrase.
CATALOG_MESSAGES = {
    "price": Message("Budget", "Find your plan",
                     "Looking for a particular plan? Send the product name to ask for a quote.",
                     "Ask at"),
    "spotlight": Message("Featured", "In the spotlight",
                         "Today’s pick is {first}. Check the plan details before ordering.",
                         "Get it from"),
    "ledger": Message("Compare", "Compare plans",
                      "Compare the duration and device support to find a plan that fits.",
                      "View plans at"),
    "numbered": Message("How to order", "Ready to order?",
                        "Choose an item below and send its name with the duration you want.",
                        "Start your order at"),
    "mini": Message("Quick pick", "The shortlist",
                    "Today’s picks at a glance. Save the list for later.", "Order at"),
}


def message_pool(design, *, prices=True):
    def get(key):
        if not prices and key in CATALOG_MESSAGES:
            return CATALOG_MESSAGES[key]
        return EXTRA_MESSAGES[key] if key in EXTRA_MESSAGES else MESSAGES[key]

    if design.wording == "plain":
        return []
    if design.wording == "mix":
        return list(EXTRA_MESSAGES.values())
    if design.wording == "rotate":
        keys = list(MESSAGES)
        start = keys.index(design.template)
        return [get(key) for key in keys[start:] + keys[:start]]
    key = design.template if design.wording == "match" else design.wording
    return [get(key)]


def message_text(design, index, items, names, *, prices=True, show_stock=True, usdt=True):
    pool = message_pool(design, prices=prices)
    if not pool:
        return "", ""
    message = pool[index % len(pool)]
    available = [item for item in items if item["stock"] > 0]
    if not available:
        if not show_stock:
            return "Browse the plans below and contact the store for details.", "View the store at"
        return "These products are currently sold out. Check back for updates.", "View the store at"

    def name(item):
        return strip_urls(names.get(item["key"])) or strip_urls(item["name"]) or item["key"]

    first = available[0]
    count = len(available) if show_stock else len(items)
    fields = dict(first=name(first),
                  selection="one product" if count == 1 else f"{count} products")
    if prices:
        cheapest = min(available, key=lambda item: Decimal(str(item["usd"])))
        fields.update(price=price_label(first["usd"], usdt=usdt), cheapest=name(cheapest),
                      minimum=price_label(cheapest["usd"], usdt=usdt))
    return message.intro.format(**fields), message.action
