#!/bin/sh
# Host-only checks. No SWD or serial access, no programming.
set -eu
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for variant in full direct; do
    define=""
    if test "$variant" = direct; then define="-DPB_DIRECT"; fi
    cc -std=c11 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined $define \
       -Ifirmware/usb tests/firmware.c firmware/usb/bridge.c firmware/usb/protocol.c -lm -o "$tmp/$variant"
    "$tmp/$variant"
done
cc -std=c11 -Wall -Wextra -Werror -O2 -Ifirmware/usb tests/demod.c firmware/usb/bridge.c -lm -o "$tmp/demod"
python3 -B tests/replay_adc.py "$tmp/demod"
python3 -B tests/host.py
python3 -B tests/terminal.py
node tests/host.cjs
node tests/fixture.cjs
if test -n "$(printenv CHROMIUM || true)"; then node tests/ui.cjs; fi
