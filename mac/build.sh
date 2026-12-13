#!/bin/sh
# Builds dist/Payload.app. Needs the Swift toolchain (Command Line Tools is
# enough) and PyInstaller for the bundled engine.
set -eu
cd "$(dirname "$0")/.."
VERSION=$(python3 -c "from payload import __version__; print(__version__)")
python3 -m PyInstaller --noconfirm --clean --log-level WARN packaging/engine.spec
APP=dist/Payload.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -parse-as-library -target "$(uname -m)-apple-macos13.0" mac/Sources/*.swift -o "$APP/Contents/MacOS/Payload"
cp -R dist/engine "$APP/Contents/Resources/engine"
cp assets/icon.icns "$APP/Contents/Resources/icon.icns"
sed "s/@VERSION@/$VERSION/" mac/Info.plist > "$APP/Contents/Info.plist"
# Ad-hoc signature (no Apple developer account): inner code first, then the app.
find "$APP/Contents/Resources/engine" -type f \( -name '*.so' -o -name '*.dylib' -o -name 'payload-engine' -o -name 'Python' \) -exec codesign --force --sign - {} \;
codesign --force --sign - "$APP"
codesign --verify --deep "$APP"
