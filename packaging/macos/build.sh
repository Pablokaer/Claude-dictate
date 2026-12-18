#!/bin/bash
# Build "Claude Dictate.app" and a DMG for this Mac's architecture.
#   bash packaging/macos/build.sh            -> dist/Claude-Dictate-<version>-macOS-<arch>.dmg
# Needs Python 3.10-3.13 with Tkinter (python.org or actions/setup-python builds).
set -euo pipefail
cd "$(dirname "$0")/../.."

PY=${PYTHON:-python3}
VERSION=$("$PY" -c "import claude_dictate; print(claude_dictate.__version__)")
case "$(uname -m)" in
  arm64) LABEL=Apple-Silicon; export MIN_MACOS=${MIN_MACOS:-14.0} ;;
  *)     LABEL=Intel;         export MIN_MACOS=${MIN_MACOS:-13.0} ;;
esac

echo "== Claude Dictate $VERSION for macOS $LABEL (macOS $MIN_MACOS or later)"
"$PY" -m pip install --upgrade --disable-pip-version-check pip
"$PY" -m pip install --disable-pip-version-check -r requirements.txt "pyinstaller>=6.10"

rm -rf build/macos dist/macos
"$PY" -m PyInstaller --noconfirm --clean --distpath dist/macos --workpath build/macos \
  packaging/macos/claude_dictate.spec

APP="dist/macos/Claude Dictate.app"
# No Apple Developer ID: sign ad hoc so the bundle is consistent (required on Apple silicon).
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

STAGE=build/macos/dmg
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
DMG="dist/Claude-Dictate-$VERSION-macOS-$LABEL.dmg"
rm -f "$DMG"
for attempt in 1 2 3; do  # hdiutil is occasionally "Resource busy" on CI machines
  if hdiutil create -volname "Claude Dictate" -srcfolder "$STAGE" -ov -format UDZO "$DMG"; then break; fi
  [ "$attempt" = 3 ] && exit 1
  sleep 10
done
du -sh "$APP" "$DMG"
echo "== Built $DMG"
