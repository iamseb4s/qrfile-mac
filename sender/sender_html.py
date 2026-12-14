"""Sender en HTML autocontenido: genera una página con los QR embebidos
(base64) que los cicla en el navegador. No depende de Python al mostrarse.

Uso:
  .venv/bin/python sender/sender_html.py archivo [salida.html]
"""
from __future__ import annotations

import base64
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qrcode

from qrfile import encode_frame, split_file

HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>vqr1 sender</title>
<style>
  html,body {{ margin:0; height:100%; background:#111; color:#bbb;
    font:14px system-ui,sans-serif; overflow:hidden; }}
  img {{ position:fixed; inset:0; margin:auto; max-width:96vw; max-height:92vh;
    image-rendering:pixelated; }}
  #hud {{ position:fixed; top:8px; left:12px; font-variant-numeric:tabular-nums; }}
</style></head>
<body>
<div id="hud"></div>
<img id="q">
<script>
const frames = [{frames}];
const ms = {ms};
let i = 0;
const q = document.getElementById('q'), hud = document.getElementById('hud');
function show() {{
  q.src = frames[i];
  hud.textContent = '{name} · frame ' + (i + 1) + '/' + frames.length;
  i = (i + 1) % frames.length;
}}
show();
setInterval(show, ms);
</script>
</body></html>
"""


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    path = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/vqr1_sender.html"
    with open(path, "rb") as f:
        data = f.read()
    meta, chunks = split_file(data, os.path.basename(path))
    uris = []
    for i, chunk in enumerate(chunks):
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=8, border=4)
        qr.add_data(encode_frame(meta, i, chunk))
        qr.make(fit=True)
        buf = io.BytesIO()
        qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
        uris.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
    html = HTML.format(frames=",".join(f'"{u}"' for u in uris), ms=200,
                       name=meta.name)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"{out} · {meta.total} frames · {meta.total_size} B")


if __name__ == "__main__":
    main()
