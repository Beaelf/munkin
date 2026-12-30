"""Small things several windows draw with."""
from rich.text import Text

MARKER = "▌"
# Marks text that runs an action when clicked. Textual's own "@click" would recolour the text
ON_CLICK = "on_click"


def styled(text: str, style: str) -> Text:
    """Text(text, style=...) would lose the terminal's own colours: Textual reads that style by CSS names."""
    return Text().append(text, style=style)
