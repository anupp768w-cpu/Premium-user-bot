"""Message design choices. A preview is carried in the keyboard, never in production settings."""
from dataclasses import dataclass

from logos import LAYOUTS, display_slots, layout_mode
from wording import EXTRA_MESSAGES, MESSAGES

WORDING = {"match": "Match template", "rotate": "Rotate", "plain": "List only",
           **{key: message.label for key, message in MESSAGES.items()},
           **{key: message.label for key, message in EXTRA_MESSAGES.items()},
           "mix": "Rotate new 6"}

TEMPLATES = {
    "ledger": "Ledger", "collection": "Collection", "outline": "Outline",
    "classic": "Classic", "spotlight": "Spotlight", "cards": "Cards",
    "numbered": "Numbered", "price": "Price first", "mini": "Minimal",
}
STYLES = {
    "studio": "Studio", "edition": "Edition", "clean": "Clean",
    "original": "Original", "signature": "Signature", "press": "Press",
    "bloom": "Bloom", "ticket": "Ticket", "mono": "Mono",
}


@dataclass(frozen=True)
class Design:
    template: str = "classic"
    style: str = "original"
    layout: str = "spaced"
    wording: str = "match"

    @classmethod
    def current(cls, settings):
        slots = display_slots(settings)
        template, style = slots.get("_template"), slots.get("_style")
        # Existing scheduled posts retain their original copy until Apply.
        wording = slots.get("_wording")
        return cls(template if isinstance(template, str) and template in TEMPLATES else "classic",
                   style if isinstance(style, str) and style in STYLES else "original",
                   layout_mode(settings),
                   wording if isinstance(wording, str) and wording in WORDING else "plain")

    @classmethod
    def parse(cls, code):
        parts = code.split(":")
        if len(parts) == 3:  # Keyboard from an earlier deployment.
            parts.append("plain")
        if (len(parts) == 4 and parts[0] in TEMPLATES and parts[1] in STYLES
                and parts[2] in LAYOUTS and parts[3] in WORDING):
            return cls(*parts)
        return None

    @property
    def rotates(self):
        return self.wording in ("rotate", "mix")

    @property
    def code(self):
        return f"{self.template}:{self.style}:{self.layout}:{self.wording}"

    @property
    def label(self):
        return (f"{TEMPLATES[self.template]} · {STYLES[self.style]} · "
                f"{LAYOUTS[self.layout]} · {WORDING[self.wording]}")

    def patch(self, settings):
        slots = display_slots(settings)
        slots.update(_template=self.template, _style=self.style, _layout=self.layout,
                     _wording=self.wording)
        return {"emoji_slots": slots}
