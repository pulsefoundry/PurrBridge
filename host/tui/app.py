"""PurrBridge R1B terminal front panel with ASCII and modern color themes."""
import argparse
import codecs
import curses
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
import os
from pathlib import Path
import signal
import sys
import time

from .meter import Meter, PAGES
from . import modern, themes
from .panel import MIN_W, MIN_H, Panel

KEYS = {27: "esc", 32: "space", 10: "enter", 13: "enter", curses.KEY_ENTER: "enter",
        8: "backspace", 127: "backspace", curses.KEY_BACKSPACE: "backspace",
        curses.KEY_UP: "up", curses.KEY_DOWN: "down", curses.KEY_RIGHT: "right",
        curses.KEY_LEFT: "left", curses.KEY_HOME: "home", curses.KEY_END: "end",
        **{curses.KEY_F1+i: str(i+1) for i in range(6)}}


def read_key(screen):
    code = screen.getch()
    if code == 27:
        # Some terminals send normal cursor CSI sequences even in keypad mode.
        screen.nodelay(True)
        prefix = screen.getch()
        if prefix in (ord("["), ord("O")):
            last = screen.getch()
            return {65: "up", 66: "down", 67: "right", 68: "left",
                    70: "end", 72: "home"}.get(last, "esc")
        if prefix >= 0:
            curses.ungetch(prefix)
    return KEYS.get(code, chr(code).lower() if 33 <= code <= 126 else "")


def palette(theme):
    if theme == "modern":
        return modern.palette(curses)
    roles = ("base", "bright", "dim", "rail", "warn", "alarm", "tab")
    if theme == "mono" or not curses.has_colors():
        return dict(zip(roles, (0, curses.A_BOLD, 0, 0, curses.A_BOLD, curses.A_REVERSE, curses.A_REVERSE)))
    if theme == "minimal":
        # The indexed white and black stay neutral even with a light default
        # terminal background or a custom palette for the first 16 ANSI colors.
        fg, bg = (231, 16) if curses.COLORS >= 256 else (curses.COLOR_WHITE, curses.COLOR_BLACK)
        colors = (fg,) * len(roles)
    elif curses.COLORS >= 256:
        bg = 233
        colors = (151, 157, 109, 65, 222, 203, 151) if theme == "green" else (215, 222, 179, 137, 159, 203, 222)
    else:
        bg = curses.COLOR_BLACK
        face = curses.COLOR_GREEN if theme == "green" else curses.COLOR_YELLOW
        colors = (face, face, curses.COLOR_WHITE, face, curses.COLOR_YELLOW, curses.COLOR_RED, face)
    styles = {}
    for j, (role, ink) in enumerate(zip(roles, colors), 1):
        curses.init_pair(j, ink, bg)
        styles[role] = curses.color_pair(j)
        if role == "bright" or (theme == "minimal" and role == "warn"):
            styles[role] |= curses.A_BOLD
        if role in ("tab", "alarm"):
            styles[role] |= curses.A_REVERSE
    return styles


def supports_utf8(encoding):
    try:
        return codecs.lookup(encoding or "ascii").name == "utf-8"
    except LookupError:
        return False


def render(meter, cols, lines, motion=None, utf8=True):
    if meter.theme == "modern":
        return modern.ModernPanel(cols, lines, motion, utf8).draw(meter)
    return Panel(cols, lines).draw(meter)


def paint(screen, panel, styles):
    lines, cols = screen.getmaxyx()
    top, left = max(0, (lines-panel.h)//2), max(0, (cols-panel.w)//2)
    screen.erase()
    for y, roles in enumerate(panel.ink):
        x = 0
        for role, group in groupby(roles):
            length = sum(1 for _ in group)
            # ncurses raises an error if a write advances past the last cell.
            end = min(x+length, cols-left-int(y+top == lines-1))
            if x < end and y+top < lines:
                screen.addstr(top+y, left+x, "".join(panel.text[y][x:end]), styles[role])
            x += length
    screen.refresh()


def interactive(screen, meter, live, port, ascii_only=False, no_motion=False):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    screen.keypad(True)
    screen.leaveok(True)
    if curses.has_colors():
        try:
            curses.use_default_colors()
        except curses.error:
            pass
    if hasattr(curses, "set_escdelay"):
        curses.set_escdelay(55)
    exit_requested = False
    utf8 = not ascii_only and supports_utf8(getattr(screen, "encoding", sys.stdout.encoding))
    motion = modern.Motion(not no_motion and curses.has_colors())

    def request_exit(*_):
        nonlocal exit_requested
        exit_requested = True

    signals = {s: signal.signal(s, request_exit) for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)}
    with ThreadPoolExecutor(max_workers=1) as worker:
        try:
            if live:
                page = meter.page
                meter.switch(False)
                meter.connect(port, auto=True)
                meter.page = page
            previous_theme = previous_size = None
            dirty = True
            while True:
                if exit_requested and not meter.quitting:
                    meter.key("q")
                if meter.quitting and not meter.run:
                    break
                lines, cols = screen.getmaxyx()
                small = cols < MIN_W or lines < MIN_H
                if small and meter.run and not meter.stopping:
                    meter.stop()
                if previous_theme != meter.theme:
                    styles = palette(meter.theme)
                    screen.bkgd(" ", styles["base"])
                    screen.clearok(True)
                    previous_theme = meter.theme
                    dirty = True
                if previous_size != (lines, cols):
                    dirty = True
                    previous_size = (lines, cols)
                dirty |= motion.advance(meter, time.monotonic())
                if dirty:
                    paint(screen, render(meter, cols, lines, motion, utf8), styles)
                screen.timeout(35 if meter.run else 50 if motion.active else 220)
                key = read_key(screen)
                dirty = bool(key)
                if key and not meter.quitting and not exit_requested and (not small or key in ("q", "esc")):
                    meter.key(key)
                if not exit_requested or meter.future is not None:
                    dirty |= meter.tick(worker)
        finally:
            # On terminal loss a worker can still be draining one in-flight frame.
            # Never close its file descriptor from under it or issue a retry.
            try:
                meter.stop()
                if meter.future is not None:
                    while not meter.future.done():
                        time.sleep(.025)
                    meter.tick(worker)
            finally:
                meter.close()
                for sig, handler in signals.items():
                    signal.signal(sig, handler)


def main(argv=None, launch_theme=None):
    parser = argparse.ArgumentParser(description=__doc__, prog="PurrBridge")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="lock to offline SWD replay")
    mode.add_argument("--live", action="store_true", help="connect to a unique PB2, no drive at startup")
    mode.add_argument("--port", help="connect to this CH340 path, no drive at startup")
    mode.add_argument("--snapshot", action="store_true", help="print one offline 80x24 page, no terminal required")
    parser.add_argument("--sample", type=int, choices=range(1, 9), default=1, help="initial archive sample")
    parser.add_argument("--frame", type=int, choices=range(1, 13), default=12, help="initial archive frame")
    parser.add_argument("--page", choices=[p.lower() for p in PAGES], default="meter")
    parser.add_argument("--theme", choices=themes.CHOICES,
                        help="override saved theme (minimal: white on black, mono: terminal default)")
    parser.add_argument("--ascii", action="store_true", help="use only ASCII glyphs even in the modern theme")
    parser.add_argument("--no-motion", action="store_true", help="disable modern highlights in motion")
    downloads = Path.home() / "Downloads"
    parser.add_argument("--out", type=Path, default=downloads if downloads.is_dir() else Path.home(),
                        help="existing directory for CSVs (default: Downloads or home)")
    args = parser.parse_args(argv)
    meter = Meter(args.out, args.theme or launch_theme or themes.preferred(), args.demo)
    meter.select(args.sample-1)
    meter.index = args.frame-1
    meter.page = args.page.upper()
    if args.snapshot:
        print(render(meter, 80, 24, utf8=not args.ascii and supports_utf8(sys.stdout.encoding)).plain())
        return
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get("TERM", "dumb") == "dumb":
        parser.error("open in an interactive terminal or use --snapshot for offline text")
    try:
        curses.wrapper(interactive, meter, args.live or args.port is not None, args.port, args.ascii, args.no_motion)
    except (KeyboardInterrupt, curses.error) as exc:
        if isinstance(exc, curses.error):
            raise SystemExit(f"Terminal error: {exc}") from exc
    finally:
        if meter.unknown:
            print("PB2 IDLE NOT CONFIRMED. Reconnect before changing leads.", file=sys.stderr)
