"""Servidor MJPEG local que emula IP Webcam del Android.

Genera los QRs de un archivo y los sirve como stream multipart en /video,
igual que el teléfono. Sirve para probar el receiver en vivo sin hardware.

Uso:
  .venv/bin/python pruebas/mjpeg_server.py archivo [puerto]
"""
from __future__ import annotations

import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
import qrcode

from qrfile import CHUNK_SIZE, encode_frame, split_file

FPS = 5
STATE: dict = {}


def build_frames(data: bytes, name: str) -> list[bytes]:
    meta, chunks = split_file(data, name)
    jpgs: list[bytes] = []
    for i, chunk in enumerate(chunks):
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
        qr.add_data(encode_frame(meta, i, chunk))
        qr.make(fit=True)
        img = np.array(qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((900, 900)))
        canvas = np.full((1080, 1920, 3), 17, np.uint8)
        canvas[90:990, 510:1410] = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        ok, jpg = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise SystemExit("no se pudo codificar JPEG")
        jpgs.append(jpg.tobytes())
    return jpgs


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):  # silencio en consola
        pass

    def do_GET(self):
        if not self.path.startswith("/video"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        jpgs = STATE["frames"]
        i = 0
        try:
            while STATE["run"]:
                jpg = jpgs[i % len(jpgs)]
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(jpg)}\r\n\r\n".encode())
                self.wfile.write(jpg + b"\r\n")
                self.wfile.flush()
                i += 1
                time.sleep(1.0 / FPS)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    path = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8899
    with open(path, "rb") as f:
        data = f.read()
    STATE["frames"] = build_frames(data, os.path.basename(path))
    STATE["run"] = True
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"sirviendo {len(STATE['frames'])} frames desde {len(data)} B en http://127.0.0.1:{port}/video")
    sys.stdout.flush()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        STATE["run"] = False
        srv.shutdown()


if __name__ == "__main__":
    main()
