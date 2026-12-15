"""Make bundled Tcl/Tk discoverable in a PyInstaller one-file executable."""

import os
import sys


if getattr(sys, "frozen", False):
    tcl_root = os.path.join(sys._MEIPASS, "tcl")
    os.environ.setdefault("TCL_LIBRARY", os.path.join(tcl_root, "tcl8.6"))
    os.environ.setdefault("TK_LIBRARY", os.path.join(tcl_root, "tk8.6"))
