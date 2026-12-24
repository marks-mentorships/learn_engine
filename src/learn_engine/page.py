"""Build the one-page HTML index of a course, and open a page or a file for the learner."""

import html
import shutil
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote

from rich.console import Console
from rich.markup import escape

from learn_engine import curriculum
from learn_engine.commands import run_command
from learn_engine.course import Course


def _windows_path(page: Path) -> str:
    """The page's path as a Windows browser needs it, or "" when this is not WSL."""
    if curriculum.detect_platform() != "wsl":
        return ""
    try:
        return run_command(["wslpath", "-w", str(page)], cwd=page.parent, timeout=10).strip()
    except RuntimeError:  # a container on a Windows machine looks like WSL and has no wslpath
        return ""


def open_page(console: Console, path: Path, what: str) -> None:
    """Print where `path` is, then open it: a page in the browser, any other file in VS Code."""
    path = path.resolve()
    is_page = path.suffix == ".html"
    windows = _windows_path(path) if is_page else ""
    if is_page or shutil.which("code"):
        how = f"Opening {what} in {'browser' if is_page else 'VS Code'}. If nothing opens, open this file yourself:"
    else:
        how = f"Open the {what} in your editor:"
    # First the path: `code` can take seconds, and a browser can fail to show the page without an error.
    console.print(f"\n[dim]{how}[/]\n[cyan]{escape(windows or str(path))}[/]", soft_wrap=True, highlight=False)
    try:
        if is_page and not windows:
            webbrowser.open(path.as_uri())
        else:  # the exit code says nothing: explorer.exe gives 1 also when it opened the page
            subprocess.run(["explorer.exe", windows] if windows else ["code", str(path)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):  # Ctrl-C ends the wait, not the course
        pass


# draw-like-me style: ink on white, handwriting, violet highlighter, one blue accent
STYLE = """
@font-face { font-family: hand; src: url("images/fonts/architects-daughter.woff2") format("woff2"); }
body { font-family: hand, "Comic Sans MS", cursive; background: #fff; color: #111;
       max-width: 900px; margin: 32px auto; padding: 0 24px; line-height: 1.5; font-size: 21px; }
.cover { width: 100%; display: block; margin-bottom: 8px; }
.sub { color: #666; text-align: center; margin-bottom: 24px; }
h2 { font-weight: normal; font-size: 1.6em; margin: 36px 0 10px; }
.hl { background: rgba(124, 58, 237, 0.28); padding: 2px 14px; transform: rotate(-0.6deg);
       display: inline-block; border-radius: 4px 14px 6px 12px / 12px 4px 14px 6px; }
ul { list-style: none; padding-left: 0; margin: 0; }
li { display: flex; align-items: center; gap: 14px; padding: 8px 12px; margin: 6px 0;
      border: 2.5px solid #111; border-radius: 255px 14px 225px 14px / 14px 225px 14px 255px; }
li:nth-child(even) { border-radius: 14px 225px 14px 255px / 255px 14px 225px 14px; }
.pos { min-width: 28px; text-align: right; color: #666; }
.tag { font-size: 0.75em; border: 1.5px solid #111; padding: 0 10px; min-width: 70px; text-align: center;
        border-radius: 20px 8px 18px 10px / 10px 18px 8px 20px; }
a { color: #111; text-decoration: none; } a:hover { text-decoration: underline wavy #7c3aed; }
li.here { border-color: #2f6fdb; border-width: 3.5px; }
.you { margin-left: auto; color: #2f6fdb; font-size: 0.85em; }
.missing { color: #999; text-decoration: line-through; }
"""


def write_curriculum_page(course: Course) -> Path:
    """Write curriculum.html in the course root and return its path.

    Links are relative, so the page has to live in the course root: on WSL a Windows browser
    opens it and cannot resolve file:///home/... links.
    """
    current = course.load_state()["current"]
    rows: list[str] = []
    stages = list(dict.fromkeys(item.stage_id for item in course.items))
    position = 0
    for stage_id in stages:
        items = course.get_stage_items(stage_id)
        rows.append(f'<h2><span class="hl">{html.escape(items[0].stage_title.lower())}</span></h2>\n<ul>')
        for item in items:
            position += 1
            title = html.escape(item.title)
            link = item.file if item.type == "lesson" else item.lesson
            label = (f'<a href="{quote(link)}" target="_blank">{title}</a>'
                     if link and (course.root / link).exists() else f'<span class="missing">{title}</span>')
            li, note = ("<li>", "")
            if item.id == current:
                li, note = ('<li class="here">', '<span class="you">you are here</span>')
            rows.append(f'{li}<span class="pos">{position}</span><span class="tag">{item.type}</span>{label}{note}</li>')
        rows.append("</ul>")

    name = html.escape(course.name)
    cover = (f'<img class="cover" src="{quote(course.cover)}" alt="{name} cover">'
             if course.cover and (course.root / course.cover).exists() else "")
    body = "\n".join(rows)
    out = course.root / "curriculum.html"
    out.write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{name} — curriculum</title>
<style>{STYLE}</style></head><body>
{cover}
<div class="sub">{len(course.items)} items across {len(stages)} stages. click a title to open the lesson.</div>
{body}
</body></html>
""", encoding="utf-8")
    return out
