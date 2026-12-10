"""A small Markdown to HTML converter for the technical report (no third-party package).

It covers what the project's own reports use: headings, paragraphs, bullet and numbered lists
(with continuation lines), pipe tables, fenced code, block quotes, rules, inline code, bold,
italic, links and images. Everything is HTML-escaped first, so a report can never inject markup.
"""

import html
import re
from collections.abc import Callable

_INLINE_CODE = re.compile(r"`([^`]+)`")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_BULLET = re.compile(r"^\s*[-*]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_RULE = re.compile(r"^\s*(-{3,}|\*{3,})\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_SAFE_URL = re.compile(r"^(https?://|mailto:|#|[\w./%-]+)", re.IGNORECASE)


def slugify(text: str) -> str:
    """Anchor id of a heading."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def _url(raw: str, rewrite: Callable[[str], str]) -> str:
    target = rewrite(html.unescape(raw))
    if not _SAFE_URL.match(target) or target.lower().startswith("javascript:"):
        target = "#"
    return html.escape(target, quote=True)


def inline(text: str, rewrite: Callable[[str], str] = lambda u: u) -> str:
    """Escape ``text`` and apply the inline rules."""
    codes: list[str] = []

    def stash(m: re.Match[str]) -> str:
        codes.append(f"<code>{html.escape(m.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = _INLINE_CODE.sub(stash, text)
    text = html.escape(text, quote=False)
    text = _IMAGE.sub(
        lambda m: (
            f'<img src="{_url(m.group(2), rewrite)}" alt="{html.escape(m.group(1))}" loading="lazy">'
        ),
        text,
    )
    text = _LINK.sub(lambda m: f'<a href="{_url(m.group(2), rewrite)}">{m.group(1)}</a>', text)
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _ITALIC.sub(r"<em>\1</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


def _cells(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [c.strip() for c in body.split("|")]


def _aligns(sep: str) -> list[str]:
    out = []
    for c in _cells(sep):
        left, right = c.startswith(":"), c.endswith(":")
        out.append("center" if left and right else "right" if right else "left")
    return out


def render(
    markdown: str, rewrite: Callable[[str], str] = lambda u: u, heading_offset: int = 0
) -> str:
    """Convert Markdown to an HTML fragment. ``heading_offset`` shifts heading levels down."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0

    def para(buf: list[str]) -> None:
        if buf:
            out.append("<p>" + inline(" ".join(s.strip() for s in buf), rewrite) + "</p>")
            buf.clear()

    buf: list[str] = []
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            para(buf)
            lang = line.strip()[3:].strip()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(
                f"<pre><code{cls}>{html.escape(chr(10).join(code), quote=False)}</code></pre>"
            )
            continue
        if not line.strip():
            para(buf)
            i += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading:
            para(buf)
            level = min(6, len(heading.group(1)) + heading_offset)
            title = heading.group(2)
            out.append(f'<h{level} id="{slugify(title)}">{inline(title, rewrite)}</h{level}>')
            i += 1
            continue
        if _RULE.match(line):
            para(buf)
            out.append("<hr>")
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            para(buf)
            head, aligns = _cells(line), _aligns(lines[i + 1])
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            th = "".join(
                f'<th style="text-align:{a}">{inline(c, rewrite)}</th>'
                for c, a in zip(head, aligns, strict=False)
            )
            body = "".join(
                "<tr>"
                + "".join(
                    f'<td style="text-align:{a}">{inline(c, rewrite)}</td>'
                    for c, a in zip(row, aligns, strict=False)
                )
                + "</tr>"
                for row in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead>'
                f"<tbody>{body}</tbody></table></div>"
            )
            continue
        if line.lstrip().startswith(">"):
            para(buf)
            quote = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            out.append("<blockquote>" + render("\n".join(quote), rewrite) + "</blockquote>")
            continue
        bullet, numbered = _BULLET.match(line), _NUMBERED.match(line)
        if bullet or numbered:
            para(buf)
            pattern, tag = (_BULLET, "ul") if bullet else (_NUMBERED, "ol")
            items: list[list[str]] = []
            while i < len(lines):
                m = pattern.match(lines[i])
                if m:
                    items.append([m.group(1)])
                    i += 1
                elif (
                    lines[i].strip()
                    and lines[i].startswith(" ")
                    and not _BULLET.match(lines[i])
                    and not _NUMBERED.match(lines[i])
                ):
                    items[-1].append(lines[i].strip())
                    i += 1
                else:
                    break
            lis = "".join(f"<li>{inline(' '.join(it), rewrite)}</li>" for it in items)
            out.append(f"<{tag}>{lis}</{tag}>")
            continue
        buf.append(line)
        i += 1
    para(buf)
    return "\n".join(out)
