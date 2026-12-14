"""M0b: simulación de cámara. Renderiza los QR como en pantalla y los degrada
(escala, blur, JPEG, rotación leve) antes de decodificar.

Sirve para elegir CHUNK_SIZE y tamaño de QR sin depender del teléfono.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401

import cv2
import numpy as np
import qrcode
from pyzbar.pyzbar import decode as zbar_decode

from qrfile import CHUNK_SIZE, decode_frame, encode_frame, split_file


def render(frame: bytes, canvas: tuple[int, int], qr_px: int) -> np.ndarray:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(frame)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    img = img.resize((qr_px, qr_px))
    bg = np.full((canvas[1], canvas[0], 3), 17, np.uint8)
    x = (canvas[0] - qr_px) // 2
    y = (canvas[1] - qr_px) // 2
    bg[y:y + qr_px, x:x + qr_px] = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    return bg


def degrade(img: np.ndarray, out_res: tuple[int, int], blur: float, rot: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rot, 1.0)
    img = cv2.warpAffine(img, m, (w, h), borderValue=(17, 17, 17))
    img = cv2.resize(img, out_res, interpolation=cv2.INTER_AREA)
    if blur > 0:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return cv2.imdecode(enc, cv2.IMREAD_COLOR)


def main() -> None:
    data = os.urandom(120_000)
    meta, chunks = split_file(data, "prueba_camara.bin")
    frames = [encode_frame(meta, i, c) for i, c in enumerate(chunks)]
    print(f"{len(frames)} frames · chunk={CHUNK_SIZE} B")

    escenarios = [
        ("ideal 1080p sin blur", (1920, 1080), 900, (1920, 1080), 0.0, 0.0),
        ("cam 1080p→720p blur 0.8", (1920, 1080), 900, (1280, 720), 0.8, 0.0),
        ("cam 1080p→720p blur 0.8 rot 2°", (1920, 1080), 900, (1280, 720), 0.8, 2.0),
        ("cam 4K→1080p blur 1.0", (3840, 2160), 1600, (1920, 1080), 1.0, 0.0),
        ("qr chico 1080p→720p blur 0.8", (1920, 1080), 600, (1280, 720), 0.8, 0.0),
    ]
    muestra = frames[:12]
    for name, canvas, qr_px, out_res, blur, rot in escenarios:
        t0 = time.time()
        ok = 0
        for f in muestra:
            img = degrade(render(f, canvas, qr_px), out_res, blur, rot)
            if any(decode_frame(s.data) is not None for s in zbar_decode(img)):
                ok += 1
        dt = time.time() - t0
        print(f"{name:32s} {ok}/{len(muestra)}  ({dt/len(muestra)*1000:.0f} ms/frame)")


if __name__ == "__main__":
    main()
