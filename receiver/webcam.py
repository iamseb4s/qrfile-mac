"""Servidor HTTP de captura: el Android abre la página, usa su cámara y sube
frames JPEG por POST a /frame. El receptor decodifica el último frame recibido.

Chrome exige contexto seguro para getUserMedia. En HTTP plano hay que marcar
esta origen como segura una vez en el teléfono:
  chrome://flags/#unsafely-treat-insecure-origin-as-secure
  añadir:  http://<ip-de-la-mac>:<puerto>
"""
from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>vqr1 cam</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; background:#111; color:#ddd; font:14px/1.4 -apple-system,system-ui,sans-serif; }
  header { padding:10px 12px; display:flex; gap:10px; align-items:center; justify-content:space-between; }
  #state { font-variant-numeric: tabular-nums; color:#8ad; }
  video, canvas { width:100%; background:#000; display:block; }
  video { max-height:66vh; object-fit:contain; }
  canvas { display:none; }
  .bar { padding:12px; display:flex; gap:10px; }
  button { flex:1; padding:14px; border-radius:12px; border:0; font-size:16px; font-weight:600; }
  #start { background:#2d7; color:#031; }
  #stop { background:#333; color:#ddd; }
  #warn { padding:12px; background:#402; color:#fbb; display:none; }
  #warn.show { display:block; }
  #prog { padding:0 12px 12px; display:none; }
  #prog.show { display:block; }
  #track { height:14px; border-radius:7px; background:#222; overflow:hidden; }
  #fill { height:100%; width:0%; background:#2d7; transition:width .2s linear; }
  #ptext { padding-top:6px; font-variant-numeric:tabular-nums; color:#9cf; }
</style>
</head>
<body>
<header><strong>vqr1 cam</strong><span id="state">listo</span></header>
<div id="warn"></div>
<div id="prog"><div id="track"><div id="fill"></div></div><div id="ptext">esperando archivo…</div></div>
<video id="v" playsinline muted></video>
<canvas id="c"></canvas>
<div class="bar">
  <button id="start">Iniciar cámara</button>
  <button id="stop">Detener</button>
</div>
<script>
const FPS = 5, QUALITY = 0.85;
const v = document.getElementById('v'), c = document.getElementById('c');
const state = document.getElementById('state'), warn = document.getElementById('warn');
let stream = null, timer = null, sent = 0, fails = 0, last = performance.now();

function setState(t) { state.textContent = t; }

function noteSecure() {
  if (window.isSecureContext) return true;
  warn.classList.add('show');
  warn.textContent = 'Esta origin no es segura para Chrome. Activa chrome://flags/#unsafely-treat-insecure-origin-as-secure y añade ' + location.origin;
  return false;
}

async function start() {
  if (!noteSecure()) return;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } }
    });
  } catch (e) {
    setState('sin permiso de cámara');
    warn.classList.add('show');
    warn.textContent = 'No se pudo abrir la cámara: ' + e.message;
    return;
  }
  v.srcObject = stream;
  await v.play();
  setState('enviando…');
  sent = 0; fails = 0;
  loop();
}

function stop() {
  if (timer) clearTimeout(timer);
  timer = null;
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null;
  setState('detenido · ' + sent + ' frames');
}

async function loop() {
  if (!stream) return;
  const w = v.videoWidth, h = v.videoHeight;
  if (w && h) {
    c.width = w; c.height = h;
    c.getContext('2d').drawImage(v, 0, 0, w, h);
    c.toBlob(async blob => {
      if (!blob) { schedule(); return; }
      try {
        const r = await fetch('/frame', { method: 'POST', headers: {'Content-Type':'image/jpeg'}, body: blob });
        if (r.ok) sent++; else fails++;
      } catch (e) { fails++; }
      const now = performance.now();
      const fps = 1000 / Math.max(1, now - last); last = now;
      setState(`enviando ${fps.toFixed(1)} fps · ok ${sent} · err ${fails}`);
      schedule();
    }, 'image/jpeg', QUALITY);
  } else {
    schedule();
  }
}

function schedule() { if (stream) timer = setTimeout(loop, 1000 / FPS); }

const prog = document.getElementById('prog'), fill = document.getElementById('fill');
const ptext = document.getElementById('ptext');
async function poll() {
  try {
    const r = await fetch('/status', {cache:'no-store'});
    const s = await r.json();
    if (s.total > 0) {
      prog.classList.add('show');
      const pct = 100 * s.got / s.total;
      fill.style.width = pct.toFixed(1) + '%';
      ptext.textContent = `${s.name} · ${s.got}/${s.total} frames (${pct.toFixed(1)}%) · ${s.size} B`
        + (s.complete ? ' · completo ✔' : '');
      fill.style.background = s.complete ? '#4f8' : '#2d7';
    }
  } catch (e) {}
  setTimeout(poll, 500);
}
poll();

document.getElementById('start').onclick = start;
document.getElementById('stop').onclick = stop;
</script>
</body>
</html>
"""


class FrameSlot:
    """Último frame recibido, con contador para no procesar dos veces el mismo."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._jpeg: bytes | None = None
        self._seq = 0

    def put(self, jpeg: bytes) -> None:
        with self._cond:
            self._jpeg = jpeg
            self._seq += 1
            self._cond.notify_all()

    def get(self, last_seq: int, timeout: float = 1.0) -> tuple[int, bytes | None]:
        with self._cond:
            self._cond.wait_for(lambda: self._seq != last_seq, timeout=timeout)
            return self._seq, self._jpeg


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    finally:
        s.close()


def make_server(port: int, slot: FrameSlot, status_fn) -> ThreadingHTTPServer:
    import json

    page = PAGE.encode("utf-8")

    class QuietServer(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # El navegador corta conexiones al refrescar: no es un error real.
            pass

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path == "/status":
                body = json.dumps(status_fn()).encode("utf-8")
                self._send(200, body, "application/json")
            elif self.path == "/health":
                self._send(200, b"ok", "text/plain")
            else:
                self._send(404, b"no", "text/plain")

        def do_POST(self):
            if self.path != "/frame":
                self._send(404, b"no", "text/plain")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > 8_000_000:
                self._send(413, b"invalid frame", "text/plain")
                return
            body = self.rfile.read(length)
            slot.put(body)
            self._send(204, b"", "text/plain")

    return QuietServer(("0.0.0.0", port), Handler)
