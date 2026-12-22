"""Message design choices. A preview is carried in the keyboard, never in production settings."""
from dataclasses import dataclass

from logos import LAYOUTS, display_slots, layout_mode

TEMPLATES = {
    "ledger": "Ledger", "collection": "Collection", "outline": "Outline",
    "classic": "Classic", "spotlight": "Spotlight", "cards": "Cards",
    "numbered": "Numbered", "price": "Price first", "mini": "Minimal",
}
STYLES = {
    "studio": "Studio", "edition": "Edition", "clean": "Clean",
    "original": "Original", "signature": "Signature", "press": "Press",
}


@dataclass(frozen=True)
class Design:
    template: str = "classic"
    style: str = "original"
    layout: str = "spaced"

    @classmethod
    def current(cls, settings):
        slots = display_slots(settings)
        template, style = slots.get("_template"), slots.get("_style")
        return cls(template if isinstance(template, str) and template in TEMPLATES else "classic",
                   style if isinstance(style, str) and style in STYLES else "original",
                   layout_mode(settings))

    @classmethod
    def parse(cls, code):
        parts = code.split(":")
        if (len(parts) == 3 and parts[0] in TEMPLATES and parts[1] in STYLES
                and parts[2] in LAYOUTS):
            return cls(*parts)
        return None

    @property
    def code(self):
        return f"{self.template}:{self.style}:{self.layout}"

    @property
    def label(self):
        return f"{TEMPLATES[self.template]} · {STYLES[self.style]} · {LAYOUTS[self.layout]}"

    def patch(self, settings):
        slots = display_slots(settings)
        slots.update(_template=self.template, _style=self.style, _layout=self.layout)
        return {"emoji_slots": slots}
