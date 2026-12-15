# -*- mode: python ; coding: utf-8 -*-
"""Lightweight portable build for the core quiz application.

The optional camera/Whisper stack is kept in source code but excluded
from this release build. The GUI already handles those imports as optional and
falls back gracefully to Google TTS or disabled camera controls.
"""

from pathlib import Path
import sys

project_dir = Path(SPECPATH)
python_dir = Path(sys.base_prefix)
tcl_dir = python_dir / "tcl"

a = Analysis(
    [str(project_dir / "gui_main_v2_new.py")],
    pathex=[str(project_dir)],
    binaries=[(str(python_dir / "DLLs" / "_tkinter.pyd"), ".")],
    datas=[
        (str(python_dir / "Lib" / "tkinter"), "tkinter"),
        (str(tcl_dir / "tcl8.6"), "tcl/tcl8.6"),
        (str(tcl_dir / "tk8.6"), "tcl/tk8.6"),
        (str(project_dir / "data"), "data"),
        (str(project_dir / "config.json"), "."),
        (str(project_dir / "logo.ico"), "."),
        (str(project_dir / "logo.bmp"), "."),
        (str(project_dir / "anh1.gif"), "."),
    ],
    hiddenimports=["tkinter", "tkinter.font"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(project_dir / "tk_runtime_hook.py")],
    excludes=[
        "speech_recognition",
        "PIL",
        "cv2",
        "numpy",
        "openai",
        "whisper",
        "torch",
        "torchaudio",
        "torchvision",
        "tensorflow",
        "pandas",
        "pyarrow",
        "numba",
        "llvmlite",
        "soundfile",
        "grpc",
        "grpc_tools",
        "pyaudio",
    ],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="LanguageQuizApp",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_dir / "logo.ico"),
)
