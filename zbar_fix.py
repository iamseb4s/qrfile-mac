"""Carga de zbar sin variables de entorno manuales.

En macOS, pyzbar busca libzbar con dyld y no la encuentra si Homebrew está en
/opt/homebrew. Este módulo debe importarse ANTES que pyzbar.
"""
from __future__ import annotations

import os
import sys


def ensure_zbar() -> None:
    if sys.platform != "darwin":
        return
    candidates = [
        "/opt/homebrew/lib/libzbar.dylib",
        "/usr/local/lib/libzbar.dylib",
    ]
    if not os.environ.get("DYLD_FALLBACK_LIBRARY_PATH"):
        libs = [p for p in candidates if os.path.exists(p)]
        if libs:
            os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = os.path.dirname(libs[0])


ensure_zbar()
