"""The `certificate` command: one self-contained HTML page that draws the certificate on a canvas."""

import html
import json
from datetime import date
from pathlib import Path

import typer
from rich.console import Console

from learn_engine import state as st
from learn_engine.catalogue import load_catalogue
from learn_engine.course import Course
from learn_engine.curriculum import CurriculumItem
from learn_engine.page import open_page

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>
body { margin: 0; padding: 24px; text-align: center; font-family: system-ui, sans-serif; background: #f4f4f4; color: #111; }
canvas { max-width: 100%; height: auto; background: #fff; }
button { font: inherit; margin-top: 16px; padding: 10px 24px; cursor: pointer; }
</style></head><body>
<canvas id="certificate" width="1200" height="627" role="img" aria-label="__LABEL__">__LABEL__</canvas>
<div><button id="download">Download PNG</button></div>
<script>
const data = __DATA__;
const canvas = document.getElementById("certificate");
const ctx = canvas.getContext("2d");
const HAND = '"Bradley Hand", "Segoe Print", "Comic Sans MS", cursive';
const SERIF = 'Georgia, "Times New Roman", serif';

// Fixed seed, so the border is the same every time the page is opened.
let seed = 7;
const jitter = (size) => { seed = (seed * 16807) % 2147483647; return (seed / 2147483647 - 0.5) * size; };

function line(x1, y1, x2, y2, color, width) {
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(x1 + jitter(8), y1 + jitter(8));
  const steps = 8;
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    ctx.lineTo(x1 + (x2 - x1) * t + jitter(5), y1 + (y2 - y1) * t + jitter(5));
  }
  ctx.stroke();
}

function border(inset, color, width) {
  const right = canvas.width - inset, bottom = canvas.height - inset;
  line(inset, inset, right, inset, color, width);
  line(right, inset, right, bottom, color, width);
  line(right, bottom, inset, bottom, color, width);
  line(inset, bottom, inset, inset, color, width);
}

// Centred text, made smaller until it fits.
function text(value, y, size, family, color) {
  do { ctx.font = size + "px " + family; size -= 2; } while (ctx.measureText(value).width > 1040 && size > 14);
  ctx.fillStyle = color;
  ctx.textAlign = "center";
  ctx.fillText(value, canvas.width / 2, y, 1040);
}

ctx.fillStyle = "#fff";
ctx.fillRect(0, 0, canvas.width, canvas.height);
border(28, "#111", 4);
border(44, "#7c3aed", 2);
text("Certificate of Completion", 128, 58, HAND, "#111");
text("This certifies that", 194, 26, SERIF, "#555");
text(data.learner, 280, 68, HAND, "#2f6fdb");
line(300, 306, 900, 306, "#7c3aed", 3);
text("has completed the course", 356, 26, SERIF, "#555");
text(data.course, 420, 48, SERIF, "#111");
text(data.counts, 468, 26, SERIF, "#555");
text("Mark Mentorship", 540, 36, HAND, "#111");
text("Issued " + data.date, 574, 20, SERIF, "#555");
if (data.preview) {
  ctx.save();
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate(-0.45);
  ctx.globalAlpha = 0.18;
  ctx.font = "bold 220px " + SERIF;
  ctx.fillStyle = "#c00";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("PREVIEW", 0, 0);
  ctx.restore();
}

document.getElementById("download").addEventListener("click", () => {
  canvas.toBlob((blob) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "certificate.png";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }, "image/png");
});
</script>
</body></html>
"""


def unfinished_exercises(course: Course, state: dict) -> list[CurriculumItem]:
    """Exercises the learner has not finished. A skipped one is also marked done, but does not count."""
    return [
        item for item in course.items
        if item.type == "exercise"
        and (st.is_skipped(state, item.id) or not (st.is_done(state, item.id) or st.is_verified(state, item.id)))
    ]


def course_title(course: Course) -> str:
    return next((c["title"] for c in load_catalogue() if c["command"] == course.name), course.name)


def next_courses(course: Course) -> list[dict]:
    """The catalogue entry after this course and, when only mentees can have that one, also the next public one."""
    catalogue = load_catalogue()
    here = next((i for i, c in enumerate(catalogue) if c["command"] == course.name), len(catalogue))
    after = catalogue[here + 1:]
    public = [c for c in after if c["visibility"] == "public"]
    return [c for c in after if c in (after[0], *public[:1])]


def write_certificate(course: Course, learner: str, preview: bool) -> Path:
    """Write certificate.html in the course root and return its path."""
    exercises = sum(item.type == "exercise" for item in course.items)
    stages = len({item.stage_id for item in course.items})
    data = {
        "learner": learner,
        "course": course_title(course),
        "counts": f"{exercises} exercise{'s' * (exercises != 1)} across {stages} stage{'s' * (stages != 1)}",
        "date": date.today().strftime("%d %B %Y"),
        "preview": preview,
    }
    label = (f"{'Preview: ' if preview else ''}Certificate of completion. {learner} completed {data['course']}: "
             f"{data['counts']}. Issued {data['date']} by Mark Mentorship.")
    page = (PAGE.replace("__TITLE__", html.escape(f"Certificate: {data['course']}"))
            .replace("__LABEL__", html.escape(label))
            # last, so a name containing "__LABEL__" stays as typed; "<" escaped so it cannot close the script
            .replace("__DATA__", json.dumps(data).replace("<", "\\u003c")))
    out = course.root / "certificate.html"
    out.write_text(page, encoding="utf-8")
    return out


def register(app: typer.Typer, course: Course) -> None:
    @app.command()
    def certificate(
        name: str = typer.Option("", "--name", help="Your name as it should appear."),
        preview: bool = typer.Option(False, "--preview", help="See the certificate before you finish the course."),
    ) -> None:
        """Make your completion certificate once every exercise is done."""
        left = unfinished_exercises(course, course.load_state())
        if left and not preview:
            typer.echo(f"{len(left)} exercise(s) left before you get a certificate:")
            for item in left[:5]:
                typer.echo(f"  {course.get_index(item.id) + 1}. {item.title}")
            typer.echo(f"Run `{course.name} certificate --preview` to see what it looks like.")
            raise typer.Exit(1)
        learner = name.strip() or typer.prompt("Your name").strip()
        if not learner:
            typer.echo("A name is needed.")
            raise typer.Exit(1)
        out = write_certificate(course, learner, preview=bool(left))
        open_page(Console(emoji=False), out, "certificate")
