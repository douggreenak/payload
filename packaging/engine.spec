# The engine as a standalone program, bundled inside the Mac and Windows apps.
# pyinstaller packaging/engine.spec
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / "packaging/engine_entry.py")], pathex=[str(root)],
             excludes=["tkinter", "gi", "payload.gtk_app", "http.server", "ssl"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="payload-engine", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="engine", upx=False)
