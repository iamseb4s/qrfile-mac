"""Construye sender/sender.html autocontenido a partir de sender/web/.

Uso: python3 sender/build.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
WEB = ROOT / "web"
OUT = ROOT / "sender.html"


def read(path: pathlib.Path, check_script: bool = True) -> str:
    text = path.read_text(encoding="utf-8")
    if check_script and "</script" in text:
        raise SystemExit(f"{path}: contiene </script y rompería el HTML")
    return text


def main() -> None:
    html = read(WEB / "index.html", check_script=False)
    parts = {
        "/*{{QRLIB}}*/": read(WEB / "lib" / "qrcode.js"),
        "/*{{VQR1}}*/": read(WEB / "vqr1.js"),
        "/*{{APP}}*/": read(WEB / "app.js"),
    }
    for token, code in parts.items():
        if token not in html:
            raise SystemExit(f"falta el marcador {token}")
        html = html.replace(token, code)
    OUT.write_text(html, encoding="utf-8")
    size = OUT.stat().st_size
    print(f"{OUT} · {size/1024:.1f} KB")


if __name__ == "__main__":
    main()
