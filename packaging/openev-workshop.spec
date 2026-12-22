# PyInstaller spec for the standalone OpenEV Workshop program.
# Build with:  scripts/build_windows.ps1   (or: pyinstaller packaging/openev-workshop.spec)
#
# The bundle contains application code, the built UI, source manifests, the vehicle catalog, safety rules
# and model recommendations. It contains NO manufacturer documentation and NO model weights: users download
# manuals and models themselves from inside the program.
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
BACKEND = os.path.join(ROOT, "backend")

datas = [
    (os.path.join(ROOT, "frontend", "dist"), os.path.join("frontend", "dist")),
    (os.path.join(ROOT, "sources", "manifests"), os.path.join("sources", "manifests")),
    (os.path.join(ROOT, "models", "configurations"), os.path.join("models", "configurations")),
    (os.path.join(BACKEND, "openev", "vehicles", "catalog.yaml"), os.path.join("openev", "vehicles")),
    (os.path.join(BACKEND, "openev", "safety", "rules.yaml"), os.path.join("openev", "safety")),
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "NOTICE"), "."),
]

hiddenimports = (collect_submodules("openev") + collect_submodules("uvicorn") + ["webview.platforms.edgechromium"])

a = Analysis(
    [os.path.join(ROOT, "packaging", "launcher.py")],
    pathex=[BACKEND],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="OpenEV Workshop",
    console=False,
    icon=os.path.join(ROOT, "packaging", "icon.ico") if os.path.exists(os.path.join(ROOT, "packaging", "icon.ico")) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="OpenEV Workshop")
