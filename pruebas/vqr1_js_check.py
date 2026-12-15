"""Valida los frames generados por la implementación JS contra qrfile.py.

Uso: .venv/bin/python pruebas/vqr1_js_check.py archivo frames.json
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qrfile import decode_frame, reassemble


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(1)
    path, frames_path = sys.argv[1], sys.argv[2]
    with open(path, "rb") as f:
        original = f.read()
    with open(frames_path, encoding="utf-8") as f:
        payload = json.load(f)

    chunks: dict[int, bytes] = {}
    meta = None
    for i, b64 in enumerate(payload["frames"]):
        parsed = decode_frame(b64.encode("ascii"))
        if parsed is None:
            raise SystemExit(f"frame {i} inválido")
        m, index, chunk = parsed
        if meta is None:
            meta = m
        elif m.sha256 != meta.sha256:
            raise SystemExit(f"frame {i} con sha distinto")
        chunks[index] = chunk

    assert meta is not None
    data = reassemble(meta, chunks)
    if data != original:
        raise SystemExit("ERROR: el reensamblado JS no coincide")
    if len(chunks) != len(payload["frames"]):
        raise SystemExit("ERROR: faltan frames")
    print(f"OK · {payload['total']} frames · {len(data)} B · SHA256 coincide · nombre={meta.name}")


if __name__ == "__main__":
    main()
