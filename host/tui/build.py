"""Build a self-contained .command / zipapp with no third-party dependencies."""
import argparse
import io
import json
from pathlib import Path
import zipfile

if __package__:
    from . import sweeps, themes
else:
    import sweeps
    import themes

HOST = Path(__file__).resolve().parents[1]
FILES = ("purrbridge.py", "tui/__init__.py", "tui/app.py", "tui/data.py",
         "tui/meter.py", "tui/modern.py", "tui/panel.py", "tui/sweeps.py", "tui/themes.py",
         "web/archive.js")


def launcher(launch_theme=None):
    if launch_theme is not None and launch_theme not in themes.CHOICES:
        raise ValueError("Unknown launch theme")
    buffer = io.BytesIO()
    buffer.write(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(buffer, "a") as bundle:
        files = {name: (HOST/name).read_bytes() for name in FILES}
        files["__main__.py"] = f"from tui.app import main\nmain(launch_theme={launch_theme!r})\n".encode("ascii")
        files["tui/sweeps.json"] = json.dumps(sweeps.archive()).encode("ascii")
        for path, source in files.items():
            info = zipfile.ZipInfo(path)
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, source)
    return buffer.getvalue()


def build(target, launch_theme=None):
    target.write_bytes(launcher(launch_theme))
    target.chmod(0o755)


def bundle(target):
    """Keep the two macOS launchers executable after extracting the download."""
    with zipfile.ZipFile(target, "w") as archive:
        for name, theme in (("PurrBridge.command", None), ("PurrBridge-Modern.command", "modern")):
            info = zipfile.ZipInfo(name, (2027, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100755 << 16
            archive.writestr(info, launcher(theme))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--launch-theme", choices=themes.CHOICES, help="open in this theme without saving it")
    mode.add_argument("--bundle", action="store_true", help="build a ZIP with both launchers")
    args = parser.parse_args()
    if args.bundle:
        bundle(args.output)
    else:
        build(args.output, args.launch_theme)
