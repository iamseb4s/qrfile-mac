"""M0: codec sin cámara. Genera QRs PNG de un archivo y los decodifica de vuelta.

Uso:
  .venv/bin/python pruebas/m0_roundtrip.py            # archivo sintético
  .venv/bin/python pruebas/m0_roundtrip.py mi.bin     # archivo real
"""
from __future__ import annotations

import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401  (debe ir antes que pyzbar)

import qrcode
from pyzbar.pyzbar import decode as zbar_decode
from PIL import Image

from qrfile import (
    CHUNK_SIZE, Meta, decode_frame, encode_frame, reassemble, safe_name, split_file,
)


def make_png(frame: bytes, scale: int = 4) -> Image.Image:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=scale,
        border=4,
    )
    qr.add_data(frame)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def roundtrip(data: bytes, name: str) -> None:
    meta, chunks = split_file(data, name)
    print(f"archivo: {name} · {len(data)} B · {meta.total} frames de {CHUNK_SIZE} B")
    t0 = time.time()
    imgs = []
    for i, chunk in enumerate(chunks):
        frame = encode_frame(meta, i, chunk)
        imgs.append(make_png(frame))
    t_gen = time.time() - t0
    print(f"generados {len(imgs)} QR en {t_gen:.2f}s ({len(imgs)/max(t_gen,1e-9):.1f}/s)")

    got: dict[int, bytes] = {}
    got_meta: Meta | None = None
    failures = 0
    t0 = time.time()
    for img in imgs:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        symbols = zbar_decode(Image.open(buf))
        if not symbols:
            failures += 1
            continue
        parsed = decode_frame(symbols[0].data)
        if parsed is None:
            failures += 1
            continue
        got_meta, index, payload = parsed
        got[index] = payload
    t_dec = time.time() - t0
    print(f"decodificados {len(got)}/{meta.total} en {t_dec:.2f}s · fallos={failures}")

    if got_meta is None:
        raise SystemExit("ERROR: no se decodificó ninguna cabecera")
    out = reassemble(got_meta, got)
    if out != data:
        raise SystemExit("ERROR: el archivo reensamblado no coincide")
    print(f"OK integridad · salida {safe_name(got_meta.name)} · {len(out)} B")


def main() -> None:
    if len(sys.argv) > 1:
        path = sys.argv[1]
        with open(path, "rb") as f:
            data = f.read()
        roundtrip(data, os.path.basename(path))
        return
    casos = [
        (b"hola qrfile\n" * 1, "pequeno.txt"),
        (bytes(range(256)) * 8, "binario_2k.bin"),
        (os.urandom(9_000), "aleatorio_9k.bin"),
        (("línea ñ áéíóú 👍\n" * 80).encode("utf-8"), "acentos.txt"),
    ]
    for data, name in casos:
        roundtrip(data, name)
        print("-" * 60)


if __name__ == "__main__":
    main()
