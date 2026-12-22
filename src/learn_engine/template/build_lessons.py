#!/usr/bin/env python3
"""Render lessons/**/*.md and exercises/**/*.md to .html next to each source.

Usage: python3 build_lessons.py [path.md ...]   (no args = rebuild everything)
The .html files are what the CLI opens. Never edit them by hand.
"""
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).parent
CSS = """body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:860px;margin:48px auto;padding:0 24px;color:#1a1a1a;line-height:1.6}
h1,h2,h3{margin-top:2em}code{background:#f0f0f0;padding:2px 6px;border-radius:4px;font-size:.9em}
pre{background:#f0f0f0;padding:16px;border-radius:6px;overflow-x:auto}pre code{background:none;padding:0}
img{max-width:100%;border-radius:6px;margin:16px auto;display:block}
blockquote{border-left:4px solid #ccc;margin:0;padding:4px 16px;color:#555}
table{border-collapse:collapse;width:100%}th,td{border:1px solid #ddd;padding:8px 12px;text-align:left}th{background:#f0f0f0}"""
PAGE = '<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n<style>{css}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n'


def render(md: Path) -> str:
    text = md.read_text()
    title = text.splitlines()[0].lstrip("# ").strip() if text else md.stem
    body = markdown.markdown(text, extensions=["fenced_code", "tables", "sane_lists", "smarty"])
    return PAGE.format(title=title, css=CSS, body=body)


def build(md: Path) -> None:
    md.with_suffix(".html").write_text(render(md))
    print(f"built {md.relative_to(ROOT)}")


if __name__ == "__main__":
    files = [Path(a).resolve() for a in sys.argv[1:]] or sorted(
        p for d in ("lessons", "exercises") for p in (ROOT / d).rglob("*.md")
    )
    for f in files:
        build(f)
