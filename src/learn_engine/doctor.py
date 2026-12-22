"""The `doctor` command: check the `requires:` block of curriculum.yaml.

    requires:
      python: "3.11"        # minimum, quoted
      uv: true
      docker: true          # installed and running
      ports: [8080]         # free
      commands: [git, gh]   # on PATH
      env: [API_KEY]        # set and not empty; values are never printed
"""

import os
import shutil
import socket
import sys

import typer
import yaml

from learn_engine.commands import run_command
from learn_engine.course import Course

KEYS = ("python", "uv", "docker", "ports", "commands", "env")

# (passed, what was checked, how to fix it)
Check = tuple[bool, str, str]


def _check_python(wanted: object) -> Check:
    try:
        if not isinstance(wanted, str):  # unquoted 3.10 reaches us as the number 3.1
            raise ValueError
        minimum = tuple(int(part) for part in wanted.removeprefix(">=").split("."))
    except ValueError:
        return False, f"python: {wanted!r} is not a version", 'Write it quoted in curriculum.yaml, like "3.11".'
    have = ".".join(map(str, sys.version_info[:3]))
    return (sys.version_info[:len(minimum)] >= minimum, f"Python {wanted.removeprefix('>=')} or newer (found {have})",
            f"Run `uv python install {wanted.removeprefix('>=')}`, then `uv sync` in the course folder.")


def _check_docker() -> Check:
    try:
        run_command(["docker", "version", "--format", "{{.Server.Version}}"], cwd=".", timeout=20)
    except RuntimeError as e:
        return False, "Docker is running", f"Install Docker Desktop and start it. {e}"
    return True, "Docker is running", ""


def _port_in_use(port: int) -> bool:
    # Connecting finds a listener on any address; on macOS a bind to 127.0.0.1 can miss one.
    try:
        with socket.create_connection(("localhost", port), timeout=1):
            return True
    except OSError:
        return False


def check_requirements(requires: dict) -> list[Check]:
    checks: list[Check] = []
    for key in requires:
        if key not in KEYS:
            checks.append((False, f"unknown requirement '{key}'", f"Use one of: {', '.join(KEYS)}."))
    if "python" in requires:
        checks.append(_check_python(requires["python"]))
    if requires.get("uv"):
        checks.append((bool(shutil.which("uv")), "uv is installed",
                       "Install it: https://docs.astral.sh/uv/getting-started/installation/"))
    if requires.get("docker"):
        checks.append(_check_docker())
    for port in requires.get("ports") or []:
        if not isinstance(port, int) or not 0 < port < 65536:
            checks.append((False, f"port {port!r} is not a port number", "Fix `ports:` in curriculum.yaml."))
            continue
        checks.append((not _port_in_use(port), f"port {port} is free",
                       f"Stop what is using it (`lsof -i :{port}`). "
                       "If it is this course's own containers, this is expected."))
    for command in requires.get("commands") or []:
        checks.append((bool(shutil.which(str(command))), f"`{command}` is on your PATH",
                       f"Install {command}, then open a new terminal."))
    for name in requires.get("env") or []:
        checks.append((bool(os.environ.get(str(name))), f"{name} is set",
                       f"Run `export {name}=...` in this terminal before starting the course."))
    return checks


def register(app: typer.Typer, course: Course) -> None:
    @app.command()
    def doctor() -> None:
        """Check that your computer has what this course needs."""
        data = yaml.safe_load((course.root / "curriculum.yaml").read_text(encoding="utf-8"))
        requires = data.get("requires") or {}
        if not requires:
            typer.echo("This course declares no prerequisites.")
            return
        if not isinstance(requires, dict):
            typer.echo("`requires:` in curriculum.yaml must be a block of `name: value` lines.")
            raise typer.Exit(1)
        checks = check_requirements(requires)
        for passed, what, fix in checks:
            typer.echo(f"PASS  {what}" if passed else f"FAIL  {what}\n      Fix: {fix}")
        if not all(passed for passed, _, _ in checks):
            raise typer.Exit(1)
