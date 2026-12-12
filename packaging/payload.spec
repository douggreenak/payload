# PyInstaller build: pyinstaller packaging/payload.spec
import sys
from pathlib import Path

sys.path.insert(0, str(Path(SPECPATH).parent))
from payload import __version__

root = Path(SPECPATH).parent
a = Analysis([str(root / "packaging/entry.py")], pathex=[str(root)],
             datas=[(str(root / "payload/ui.html"), "payload"),
                    (str(root / "payload/icon.png"), "payload")])
pyz = PYZ(a.pure)
icon = str(root / "assets" / ("icon.icns" if sys.platform == "darwin" else "icon.ico"))
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Payload", console=False,
          icon=None if sys.platform.startswith("linux") else icon, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Payload", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Payload.app", icon=icon,
                 bundle_identifier="io.github.douggreenak.payload", version=__version__,
                 info_plist={
                     "LSUIElement": True,
                     "NSHighResolutionCapable": True,
                     "NSRemovableVolumesUsageDescription":
                         "Payload copies footage from your SD card to your external drive.",
                     "NSNetworkVolumesUsageDescription":
                         "Payload can copy footage to a network drive you choose.",
                 })
