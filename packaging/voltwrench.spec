# PyInstaller spec for the standalone VoltWrench program.
# Build with:  scripts/build_windows.ps1   (or: pyinstaller packaging/voltwrench.spec)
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
    (os.path.join(BACKEND, "voltwrench", "vehicles", "catalog.yaml"), os.path.join("voltwrench", "vehicles")),
    (os.path.join(BACKEND, "voltwrench", "safety", "rules.yaml"), os.path.join("voltwrench", "safety")),
    (os.path.join(BACKEND, "voltwrench", "retrieval", "glossary.yaml"), os.path.join("voltwrench", "retrieval")),
    (os.path.join(BACKEND, "voltwrench", "diagnostics", "trees.yaml"), os.path.join("voltwrench", "diagnostics")),
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "NOTICE"), "."),
]

hiddenimports = (collect_submodules("voltwrench") + collect_submodules("uvicorn") + ["webview.platforms.edgechromium"])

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
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VoltWrench",
    console=False,
    icon=os.path.join(ROOT, "packaging", "icon.ico") if os.path.exists(os.path.join(ROOT, "packaging", "icon.ico")) else None,
)
