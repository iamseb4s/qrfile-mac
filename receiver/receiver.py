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
    """Acumula trozos decodificados y reensambla al completar.

    Identifica el archivo por (sha256, total). Si el total cambia (otra
    densidad) o el sha cambia, reinicia: mezclar segmentaciones distintas
    dejaría huecos imposibles de completar.
    """

    def __init__(self, ignore: set[bytes] | None = None) -> None:
        self.chunks: dict[int, bytes] = {}
        self.meta: Meta | None = None
        self.frames = 0
        self.dup = 0
        self.bad = 0
        self.ignore = ignore or set()
        self._other_key: tuple[bytes, int] | None = None
        self._other_count = 0
        self._last_got = -1
        self._last_report = 0.0
        self.last_index = -1
        self.last_at = 0.0
        self.started_at: float | None = None
        self.same_again = False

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
            self._accept(*parsed)

    def feed_payload(self, text: str) -> None:
        """Texto base64 ya decodificado en el navegador (POST /payload)."""
        self.frames += 1
        parsed = decode_frame(text.encode("ascii", "ignore"))
        if parsed is None:
            self.bad += 1
            return
        self._accept(*parsed)

    def _accept(self, meta: Meta, index: int, payload: bytes) -> None:
        # Archivo ya entregado: se ignora hasta que el usuario pida repetirlo
        # o llegue uno distinto.
        if meta.sha256 in self.ignore:
            self.same_again = True
            self.last_at = time.time()
            return

        key = (meta.sha256, meta.total)
        if self.meta is None:
            self.meta = meta
            self.started_at = time.time()
            print(f"\narchivo: {meta.name} · {meta.total_size} B · {meta.total} frames")
        elif key != (self.meta.sha256, self.meta.total):
            if self._other_key == key:
                self._other_count += 1
            else:
                self._other_key = key
                self._other_count = 1
            # Otro archivo u otra densidad insistiendo: se reinicia solo.
            if self._other_count < 3:
                return
            print(f"\nreinicio: {meta.name} · {meta.total_size} B · "
                  f"{meta.total} frames (otra segmentación o archivo)")
            self.chunks.clear()
            self.meta = meta
            self.dup = 0
            self._other_count = 0
            # el frame que dispara el reinicio también se aprovecha
        else:
            self._other_count = 0

        if index in self.chunks:
            self.dup += 1
        else:
            self.chunks[index] = payload
        self.last_index = index
        self.last_at = time.time()

    def report(self, force: bool = False) -> None:
        if self.meta is None:
            return
        now = time.time()
        got = len(self.chunks)
        if not force and got == self._last_got and now - self._last_report < 2.0:
            return
        self._last_got = got
        self._last_report = now
        pct = 100.0 * got / max(self.meta.total, 1)
        sys.stdout.write(
            f"\r{got}/{self.meta.total} ({pct:5.1f}%) · frames={self.frames}"
            f" · dup={self.dup} · bad={self.bad} "
        )
        sys.stdout.flush()

    def finish(self, out_dir: str) -> str:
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
        return dest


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


def run_serve(port: int, out_dir: str) -> None:
    """Sirve la página webcam y decodifica frames indefinidamente.

    Al completar un archivo lo escribe y deja de aceptar ese mismo archivo
    hasta que se pida "Recibir otro" (POST /reset) o llegue uno distinto.
    """
    from webcam import Slot, lan_ip, make_server

    box: dict = {"done": [], "last": None, "out": os.path.abspath(os.path.expanduser(out_dir))}
    box["s"] = Session()
    slot = Slot()

    def reset() -> None:
        box["done"].clear()
        box["last"] = None
        box["s"] = Session()
        slot.clear()

    def set_outdir(path: str) -> str:
        """Cambia la carpeta destino. Devuelve '' si ok o el mensaje de error."""
        p = (path or "").strip()
        if p:
            p = os.path.abspath(os.path.expanduser(os.path.expandvars(p)))
            try:
                os.makedirs(p, exist_ok=True)
            except OSError as exc:
                return f"No se pudo crear la carpeta: {exc.strerror or exc}"
            if not os.path.isdir(p):
                return "Esa ruta no es una carpeta."
            if not os.access(p, os.W_OK):
                return "Sin permiso de escritura en esa carpeta."
        if not p:
            return "Ruta vacía."
        box["out"] = p
        print(f"\ncarpeta destino: {p}")
        return ""

    def status() -> dict:
        s = box["s"]
        meta = s.meta
        total = meta.total if meta else 0
        missing = [i for i in range(total) if i not in s.chunks] if total else []
        return {
            "name": meta.name if meta else "",
            "size": meta.total_size if meta else 0,
            "total": total,
            "got": len(s.chunks),
            "got_list": sorted(s.chunks),
            "missing": missing,
            "frames": s.frames,
            "complete": s.complete,
            "last_index": s.last_index,
            "last_at": s.last_at,
            "same_again": s.same_again,
            "done": box["last"],
            "out": box["out"],
        }

    server = make_server(port, slot, status, reset, set_outdir)
    ip = lan_ip()
    print(f"webcam: abre en el Android  http://{ip}:{port}")
    print(f"carpeta destino: {box['out']}")
    print("si Chrome bloquea la cámara, activa una vez la flag para esta origin:")
    print(f"  chrome://flags/#unsafely-treat-insecure-origin-as-secure → http://{ip}:{port}")
    print("se queda escuchando: al completar un archivo reinicia. Ctrl+C para terminar.\n")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seq = 0
    try:
        while True:
            s = box["s"]
            seq, item = slot.get(seq)
            if not item:
                continue
            kind, data = item
            if kind == "payload":
                s.feed_payload(data)
            else:
                if s.meta is None and s.frames and s.frames % 25 == 0:
                    print(f"frames recibidos: {s.frames} · aún sin QR válido (¿encuadre, foco, distancia?)")
                frame = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    continue
                s.feed(frame)
            s.report()
            if s.complete:
                dest = s.finish(box["out"])
                name, size = s.meta.name, s.meta.total_size
                elapsed = time.time() - (s.started_at or time.time())
                box["done"].append(s.meta.sha256)
                box["last"] = {"name": name, "size": size,
                               "elapsed": round(elapsed, 1), "dest": dest}
                time.sleep(0.5)
                slot.clear()
                box["s"] = Session(ignore=set(box["done"]))
                print("\nlisto: ese archivo ya no se acepta hasta 'Recibir otro'.\n")
    finally:
        server.shutdown()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?", help="URL MJPEG (http://ip:8080/video) o archivo de video")
    ap.add_argument("--serve", action="store_true", help="modo webcam propia (página + cámara del teléfono)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--out", default="recibidos", help="carpeta de salida")
    args = ap.parse_args()

    if args.serve:
        try:
            run_serve(args.port, args.out)
        except KeyboardInterrupt:
            print("\ninterrumpido")
        return
    if not args.source:
        ap.print_help()
        raise SystemExit(1)

    session = Session()
    try:
        run_video(args.source, session)
    except KeyboardInterrupt:
        raise SystemExit("\ninterrumpido")
    session.finish(args.out)


if __name__ == "__main__":
    main()
