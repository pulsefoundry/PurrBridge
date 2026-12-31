#!/bin/bash
# Local, ad-hoc signed app. This script never accesses a serial port.
set -euo pipefail
out="$(cd "$(dirname "$0")" && pwd)/build"
if [ "$#" -eq 1 ]; then out="$1"; fi
mkdir -p "$out"
out="$(cd "$out" && pwd)"
cd "$(dirname "$0")"
work="$(mktemp -d "$out/.build.XXXXXX")"
trap 'rm -rf "$work"' EXIT
app="$work/PurrBridge.app"
bundle="$app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources/web" "$work/PurrBridge.iconset"
cp Info.plist "$bundle/"
cp ../web/{index.html,style.css,archive.js,bridge.js,fixture.js,fixture-panel.js,digits.js,plots.js,app.js} "$bundle/Resources/web/"
plutil -lint "$bundle/Info.plist"
export MACOSX_DEPLOYMENT_TARGET=13.0
xcrun swiftc -swift-version 5 -parse-as-library -O Link.swift DisplayMenu.swift Panel.swift PurrBridge.swift -o "$bundle/MacOS/PurrBridge"
xcrun swift Icon.swift "$work/PurrBridge.iconset"
iconutil -c icns "$work/PurrBridge.iconset" -o "$bundle/Resources/PurrBridge.icns"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --deep "$app"
if test -e "$out/PurrBridge.app"; then
    if ! cmp -s "$out/PurrBridge.app/Contents/Info.plist" Info.plist; then
        echo "A different application already exists in $out" >&2
        exit 1
    fi
    mv "$out/PurrBridge.app" "$work/previous.app"
fi
mv "$app" "$out/PurrBridge.app"
echo "$out/PurrBridge.app"
