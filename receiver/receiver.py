"""Receiver VQR1. Dos modos:

  # 1) Fuente de video: stream MJPEG (otra app de cámara) o archivo de video
  .venv/bin/python receiver/receiver.py http://192.168.1.50:8080/video --out recibidos

  # 2) Webcam propia: sirve una página, el Android abre la URL y usa su cámara
  .venv/bin/python receiver/receiver.py --serve --port 8765 --out recibidos

En el modo webcam, el teléfono debe abrir la URL que imprime el programa.
Chrome exige origen seguro: activar una vez
chrome://flags/#unsafely-treat-insecure-origin-as-secure con http://<ip>:<puerto>
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401  (debe ir antes que pyzbar)

import cv2
import numpy as np
from pyzbar.pyzbar import decode as zbar_decode

from qrfile import Meta, decode_frame, reassemble, safe_name


class Session:
    """Acumula trozos decodificados y reensambla al completar."""

    def __init__(self) -> None:
        self.chunks: dict[int, bytes] = {}
        self.meta: Meta | None = None
        self.frames = 0
        self.dup = 0
        self.bad = 0
        self._last_report = 0.0

    @property
    def complete(self) -> bool:
        return self.meta is not None and len(self.chunks) == self.meta.total

    def feed(self, image) -> None:
        self.frames += 1
        for sym in zbar_decode(image):
            parsed = decode_frame(sym.data)
            if parsed is None:
                self.bad += 1
                continue
            meta, index, payload = parsed
            if self.meta is None:
                self.meta = meta
                print(f"\narchivo: {meta.name} · {meta.total_size} B · {meta.total} frames")
            elif meta.sha256 != self.meta.sha256:
                self.bad += 1
                continue
            if index in self.chunks:
                self.dup += 1
                continue
            self.chunks[index] = payload

    def report(self, force: bool = False) -> None:
        if self.meta is None:
            return
        now = time.time()
        if not force and now - self._last_report < 0.5:
            return
        self._last_report = now
        pct = 100.0 * len(self.chunks) / max(self.meta.total, 1)
        sys.stdout.write(
            f"\r{len(self.chunks)}/{self.meta.total} ({pct:5.1f}%) · frames={self.frames}"
            f" · dup={self.dup} · bad={self.bad} "
        )
        sys.stdout.flush()

    def finish(self, out_dir: str) -> None:
        if self.meta is None:
            raise SystemExit("\nno se detectó ningún frame VQR1")
        self.report(force=True)
        missing = [i for i in range(self.meta.total) if i not in self.chunks]
        if missing:
            print(f"\nfaltan {len(missing)} trozos: {missing[:10]}{'…' if len(missing) > 10 else ''}")
        try:
            data = reassemble(self.meta, self.chunks)
        except ValueError as exc:
            raise SystemExit(f"\nincompleto: {exc}. vuelve a correr el sender y reintenta.")
        name = safe_name(self.meta.name)
        os.makedirs(out_dir, exist_ok=True)
        dest = os.path.join(out_dir, name)
        with open(dest, "wb") as f:
            f.write(data)
        print(f"\nOK · {dest} · {len(data)} B · SHA256 válido")


def run_video(source: str, session: Session) -> None:
    is_stream = source.lower().startswith(("http://", "https://", "rtsp://"))
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        alt = source.rstrip("/").rsplit("/", 1)[0] + "/videofeed"
        if alt != source:
            cap = cv2.VideoCapture(alt)
    if not cap.isOpened():
        raise SystemExit(f"no se pudo abrir la fuente: {source}")
    try:
        while not session.complete:
            ok, frame = cap.read()
            if not ok:
                if not is_stream:
                    break
                time.sleep(0.02)
                continue
            session.feed(frame)
            session.report()
    finally:
        cap.release()


def run_serve(port: int, session: Session) -> None:
    from webcam import FrameSlot, lan_ip, make_server

    slot = FrameSlot()

    def status() -> dict:
        meta = session.meta
        return {
            "name": meta.name if meta else "",
            "size": meta.total_size if meta else 0,
            "total": meta.total if meta else 0,
            "got": len(session.chunks),
            "frames": session.frames,
            "complete": session.complete,
        }

    server = make_server(port, slot, status)
    ip = lan_ip()
    print(f"webcam: abre en el Android  http://{ip}:{port}")
    print("si Chrome bloquea la cámara, activa una vez la flag para esta origin:")
    print(f"  chrome://flags/#unsafely-treat-insecure-origin-as-secure → http://{ip}:{port}")
    print("Ctrl+C para terminar.\n")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seq = 0
    received = 0
    try:
        while not session.complete:
            seq, jpeg = slot.get(seq)
            if not jpeg:
                continue
            received += 1
            if session.meta is None and received % 25 == 0:
                print(f"frames recibidos: {received} · aún sin QR válido (¿encuadre, foco, distancia?)")
            frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                continue
            session.feed(frame)
            session.report()
    finally:
        # deja la página del teléfono mostrando el 100% un momento antes de cerrar
        if session.complete:
            time.sleep(2)
        server.shutdown()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?", help="URL MJPEG (http://ip:8080/video) o archivo de video")
    ap.add_argument("--serve", action="store_true", help="modo webcam propia (página + cámara del teléfono)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--out", default="recibidos", help="carpeta de salida")
    args = ap.parse_args()

    session = Session()
    try:
        if args.serve:
            run_serve(args.port, session)
        elif args.source:
            run_video(args.source, session)
        else:
            ap.print_help()
            raise SystemExit(1)
    except KeyboardInterrupt:
        raise SystemExit("\ninterrumpido")
    session.finish(args.out)


if __name__ == "__main__":
    main()
