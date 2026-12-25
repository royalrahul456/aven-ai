"""Rich formatting and safe Telegram Markdown/HTML conversion utilities with typography enhancements."""
from __future__ import annotations

import html
import re
from typing import Optional
from utils.math_text import readable_math
from utils.themes import Theme, get_theme


def escape_html(text: str) -> str:
    """Escapes raw text for safe inclusion in Telegram HTML messages."""
    return html.escape(text, quote=False)



# Match code and links before emphasis so their contents stay literal.
_INLINE = re.compile(
    r"`([^`\n]+)`|\[([^\]\n]+)\]\((https?://[^\s)]+)\)"
    r"|\*\*(.+?)\*\*|(?<!\w)__(.+?)__(?!\w)|~~(.+?)~~"
    r"|(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!\w)_([^_\n]+)_(?!\w)"
)
_FENCE = re.compile(r"```([\w+-]*)[ \t]*\r?\n(.*?)```", re.S)


def _inline(line: str) -> str:
    parts = []
    pos = 0
    for match in _INLINE.finditer(line):
        parts.append(escape_html(line[pos:match.start()]))
        if match[2]:
            url = html.escape(match[3], quote=True)
            parts.append(f'<a href="{url}">{escape_html(match[2])}</a>')
        else:
            tag = {1: "code", 4: "b", 5: "b", 6: "s", 7: "i", 8: "i"}[match.lastindex]
            parts.append(f"<{tag}>{escape_html(match[match.lastindex])}</{tag}>")
        pos = match.end()
    return "".join(parts) + escape_html(line[pos:])


def markdown_to_telegram_html(markdown_text: str, theme: Optional[Theme] = None) -> str:
    markdown_text = readable_math(markdown_text)
    bullet = theme.bullet if theme else "\u2022"

    def prose(text: str) -> str:
        lines = []
        for line in re.sub(r"\n{3,}", "\n\n", text).split("\n"):
            heading = re.match(r"^#{1,6}\s+(.+)", line)
            if heading:
                lines.append(f"<b>{_inline(heading[1])}</b>")
            elif line.startswith(">"):
                lines.append(f"<blockquote>{_inline(line[1:].lstrip())}</blockquote>")
            else:
                lines.append(_inline(re.sub(r"^(\s*)[-*]\s+", rf"\1{bullet} ", line)))
        return "\n".join(lines)

    parts = []
    pos = 0
    for match in _FENCE.finditer(markdown_text):
        parts.append(prose(markdown_text[pos:match.start()]))
        attr = f' class="language-{match[1]}"' if match[1] else ""
        parts.append(f"<pre><code{attr}>{escape_html(match[2])}</code></pre>")
        pos = match.end()
    return ("".join(parts) + prose(markdown_text[pos:])).strip()


def format_aven_response_card(body: str, model_name: str, theme_id: Optional[str] = "aven") -> str:
    theme = get_theme(theme_id)
    answer = markdown_to_telegram_html(body, theme)
    return f"{answer}\n\n<i>{theme.header_prefix} {escape_html(model_name)}</i>"
