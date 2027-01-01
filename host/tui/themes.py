"""Persist only an explicit display choice. No serial or excitation settings."""
import os
from pathlib import Path
import sys
import tempfile

CHOICES = ("minimal", "green", "amber", "mono", "modern")
LABELS = ("MINIMAL", "GREEN", "AMBER", "SYSTEM", "MODERN")
DESCRIPTIONS = ("White on black   /   Minimal", "Green phosphor", "Amber phosphor",
                "Use the terminal's own foreground and background",
                "Modern   /   Gradient scales and fine traces")


def setting():
    base = os.environ.get("XDG_CONFIG_HOME")
    if not base and sys.platform == "darwin":
        return Path.home()/"Library/Application Support/PurrBridge/terminal-theme"
    return (Path(base) if base else Path.home()/".config")/"purrbridge/terminal-theme"


def preferred():
    try:
        name = setting().read_text(encoding="ascii").strip()
        if name in CHOICES:
            return name
    except (OSError, UnicodeError):
        pass
    return "mono" if os.environ.get("NO_COLOR") else "minimal"


def save(name):
    if name not in CHOICES:
        raise ValueError("Unknown theme")
    path = setting()
    path.parent.mkdir(parents=True, exist_ok=True)
    dest = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="ascii", dir=path.parent, delete=False) as f:
            dest = Path(f.name)
            f.write(name + "\n")
        dest.replace(path)
    finally:
        if dest is not None:
            dest.unlink(missing_ok=True)
