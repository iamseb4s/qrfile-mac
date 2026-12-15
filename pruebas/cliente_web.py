"""Cliente de prueba que emula al navegador del Android en modo --serve.

Renderiza los QRs de un archivo como JPEG 1280x720 (con blur leve) y los sube
a /frame por HTTP, igual que la página del teléfono.

Uso: .venv/bin/python pruebas/cliente_web.py archivo [url] [vueltas]
"""
from __future__ import annotations

import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401

import cv2
import numpy as np
import qrcode

from qrfile import encode_frame, split_file


def render(frame: bytes) -> bytes:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(frame)
    qr.make(fit=True)
    img = np.array(qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((720, 720)))
    canvas = np.full((720, 1280, 3), 17, np.uint8)
    canvas[0:720, 280:1000] = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    canvas = cv2.GaussianBlur(canvas, (0, 0), 0.6)
    ok, jpg = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise SystemExit("jpeg falló")
    return jpg.tobytes()


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    path = sys.argv[1]
    url = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8765"
    vueltas = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    limit = int(sys.argv[4]) if len(sys.argv) > 4 else 0

    with open(path, "rb") as f:
        data = f.read()
    meta, chunks = split_file(data, os.path.basename(path))
    jpgs = [render(encode_frame(meta, i, c)) for i, c in enumerate(chunks)]
    print(f"{meta.total} frames · subiendo a {url}/frame")

    # La página existe y es HTML.
    with urllib.request.urlopen(url + "/") as r:
        body = r.read().decode("utf-8", "replace")
    assert r.status == 200 and "vqr1 cam" in body, "la página no responde bien"
    print("GET / OK")

    t0 = time.time()
    subset = jpgs[:limit] if limit else jpgs
    for _ in range(vueltas):
        for jpg in subset:
            req = urllib.request.Request(
                url + "/frame", data=jpg, method="POST",
                headers={"Content-Type": "image/jpeg"},
            )
            with urllib.request.urlopen(req) as r:
                if r.status != 204:
                    raise SystemExit(f"POST /frame -> {r.status}")
            time.sleep(0.2)
    print(f"subidos {meta.total * vueltas} frames en {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
