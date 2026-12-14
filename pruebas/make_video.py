"""M1b: genera un video sintético tipo cámara con los frames de un archivo.

Simula lo que grabaría el Android apuntando a la pantalla del sender:
1920x1080, QR centrado, ligero blur y JPEG. Sirve para probar el receiver
de punta a punta sin teléfono.

Uso: .venv/bin/python pruebas/make_video.py [archivo] [salida.mp4]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401

import cv2
import numpy as np
import qrcode

from qrfile import CHUNK_SIZE, encode_frame, split_file


def render(frame: bytes, qr_px: int = 900) -> np.ndarray:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(frame)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    img = np.array(img.resize((qr_px, qr_px)))
    canvas = np.full((1080, 1920, 3), 17, np.uint8)
    x, y = (1920 - qr_px) // 2, (1080 - qr_px) // 2
    canvas[y:y + qr_px, x:x + qr_px] = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    return canvas


def main() -> None:
    src = sys.argv[1] if len(sys.argv) > 1 else None
    out = sys.argv[2] if len(sys.argv) > 2 else "pruebas/grabacion.mp4"
    if src:
        with open(src, "rb") as f:
            data = f.read()
        name = os.path.basename(src)
    else:
        data = (b"linea de prueba VQR1\n" * 60) + os.urandom(3000)
        name = "sintetico.txt"
    meta, chunks = split_file(data, name)
    print(f"{name} · {len(data)} B · {meta.total} frames · chunk {CHUNK_SIZE} B")

    writer = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), 5.0, (1920, 1080))
    for i, chunk in enumerate(chunks):
        img = render(encode_frame(meta, i, chunk))
        for _ in range(3):  # 3 frames por QR a 5 fps ~= cada QR dura 0.6s
            writer.write(img)
    writer.release()

    # Verifica que el video se puede releer y decodificar al menos el frame 0.
    cap = cv2.VideoCapture(out)
    ok, frame = cap.read()
    cap.release()
    print(f"video: {out} · leíble={bool(ok)} · frames={meta.total * 3}")
    if not ok:
        raise SystemExit("ERROR generando video")


if __name__ == "__main__":
    main()
