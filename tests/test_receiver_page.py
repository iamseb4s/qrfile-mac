"""Prueba de la página del receptor: UI, zoom, barra por frames, modal y reinicio.

Uso: .venv/bin/python tests/test_receiver_page.py
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import qrcode
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from qrfile import encode_frame, split_file  # noqa: E402
PY = os.path.join(ROOT, ".venv", "bin", "python")
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"

CHROME = os.path.expanduser(
    "~/Library/Caches/ms-playwright/chromium-1243/chrome-mac-arm64/"
    "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
)


def wait_health(timeout: float = 15) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=0.5) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise SystemExit("el receptor no arrancó")


def client(path: str, vueltas: int, limit: int = 0) -> None:
    args = [PY, os.path.join(ROOT, "tests", "cliente_web.py"), path, BASE, str(vueltas)]
    if limit:
        args.append(str(limit))
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    out = tempfile.mkdtemp(prefix="qrfile_page_")
    dest_dir = tempfile.mkdtemp(prefix="qrfile_out_")
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tmp:
        tmp.write(os.urandom(20_000))
        payload = tmp.name

    server = subprocess.Popen(
        [PY, os.path.join(ROOT, "receiver", "receiver.py"), "--serve",
         "--port", str(PORT), "--out", out],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        wait_health()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=CHROME if os.path.exists(CHROME) else None,
                args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
            )
            page = browser.new_page(viewport={"width": 420, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(BASE)
            assert not errors, errors

            # Un solo botón de cámara, sin pastilla de detección ni lista de faltantes
            assert page.locator(".cam").count() == 1
            assert page.locator("#v").count() == 1
            assert page.locator("#stop").count() == 0, "no debe existir un segundo botón de cámara"
            assert page.inner_text("#start") == "Iniciar cámara"
            assert page.locator("#det").count() == 0, "la pastilla de detección sobra"
            assert page.locator("#missing").count() == 0, "la lista de faltantes sobra"
            assert page.inner_text("#state") == "cámara detenida"
            assert page.locator(".zoom button").count() == 4
            assert page.is_disabled("#framesBtn")

            # Zoom cambia la escala del video
            page.click(".zoom button[data-z='1.2']")
            transform = page.eval_on_selector("#v", "el => el.style.transform")
            assert transform == "scale(1.2)", f"zoom no aplicado: {transform}"

            # Un solo botón alterna Iniciar / Detener cámara
            page.click("#start")
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Detener cámara'", timeout=5000
            )
            assert page.inner_text("#state") == "cámara activa"
            page.click("#start")
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Iniciar cámara'", timeout=5000
            )
            assert page.inner_text("#state") == "cámara detenida"

            # El endpoint /payload (texto ya decodificado en el teléfono) alimenta la sesión
            d0 = os.urandom(3000)
            m0, ch0 = split_file(d0, "payload.bin")
            frame0 = encode_frame(m0, 0, ch0[0])
            req = urllib.request.Request(BASE + "/payload", data=frame0, method="POST")
            urllib.request.urlopen(req).read()
            time.sleep(0.6)
            with urllib.request.urlopen(BASE + "/status") as r:
                st = json.loads(r.read())
            assert st["total"] == m0.total and st["got"] == 1, f"/payload no cargó el frame: {st}"
            urllib.request.urlopen(urllib.request.Request(BASE + "/reset", data=b"", method="POST")).read()
            page.wait_for_function("document.querySelectorAll('.cell').length === 0", timeout=5000)
            # Carpeta destino: visible en la UI, editable por /outdir, valida errores
            with urllib.request.urlopen(BASE + "/status") as r:
                assert json.loads(r.read())["out"] == out
            req = urllib.request.Request(
                BASE + "/outdir", data=json.dumps({"path": dest_dir}).encode(),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            res = json.loads(urllib.request.urlopen(req).read())
            assert res["ok"] and res["out"] == dest_dir, f"no cambió la carpeta: {res}"
            page.wait_for_function(
                "(p) => document.getElementById('outpath').innerText.includes(p)", arg=dest_dir, timeout=3000
            )
            bad = urllib.request.Request(
                BASE + "/outdir", data=json.dumps({"path": payload}).encode(),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            try:
                urllib.request.urlopen(bad)
                raise AssertionError("una ruta a un archivo debía fallar")
            except urllib.error.HTTPError as he:
                assert he.code == 400
                assert not json.loads(he.read())["ok"]

            # Navegador de carpetas: abre en la carpeta actual, sube y vuelve a entrar
            page.click("#dirBtn")
            page.wait_for_selector("#dirModal.show", timeout=3000)
            page.wait_for_function(
                "(p) => document.getElementById('dirPath').innerText === p", arg=dest_dir, timeout=3000
            )
            assert page.locator(".diritem").count() >= 0
            page.click("#dirUp")
            page.wait_for_function(
                "(p) => document.getElementById('dirPath').innerText !== p", arg=dest_dir, timeout=3000
            )
            base = os.path.basename(dest_dir)
            page.locator(".diritem").filter(has_text=base).first.click()
            page.wait_for_function(
                "(p) => document.getElementById('dirPath').innerText === p", arg=dest_dir, timeout=3000
            )
            # Usar esta carpeta guarda la selección y cierra
            with urllib.request.urlopen(BASE + "/browse") as r:
                br = json.loads(r.read())
            assert br["path"] == dest_dir and isinstance(br["dirs"], list)
            page.click("#dirSave")
            page.wait_for_selector("#dirModal", state="hidden")
            with urllib.request.urlopen(BASE + "/status") as r:
                assert json.loads(r.read())["out"] == dest_dir

            # Sube solo los primeros 9 de 20 frames: la barra debe dividirse
            client(payload, vueltas=1, limit=9)
            page.wait_for_function(
                "document.querySelectorAll('.cell').length === 20", timeout=8000
            )
            page.wait_for_timeout(700)
            lit = page.locator(".cell.on").count()
            assert 1 <= lit < 20, f"celdas marcadas fuera de rango: {lit}"
            info = page.inner_text("#fstat")
            assert "frames" in info and "B" in info, f"progreso raro: {info}"

            # Modal de solo lectura: verde recibido, rojo faltante, sin clic
            page.click("#framesBtn")
            page.wait_for_selector("#framesModal.show", timeout=3000)
            fbtns = page.locator(".fbtn")
            assert fbtns.count() == 20, "un botón por frame"
            red = page.locator(".fbtn.off").count()
            assert red == 20 - lit, f"rojos={red} deberían ser {20 - lit}"
            pe = page.eval_on_selector(".fbtn", "el => getComputedStyle(el).pointerEvents")
            assert pe == "none", f"los botones del modal no deben ser clicables: {pe}"
            assert f"{lit}/20 recibidos" in page.inner_text("#framesSummary")
            page.click("#framesClose")
            page.wait_for_selector("#framesModal", state="hidden")

            # Reiniciar borra el progreso actual
            page.click("#resetBtn")
            page.wait_for_function(
                "document.querySelectorAll('.cell').length === 0", timeout=5000
            )
            assert page.inner_text("#fname") == "Esperando archivo…"

            # Al completar: overlay centrado, cámara encendida antes y apagada al terminar
            if page.inner_text("#start") == "Iniciar cámara":
                page.click("#start")
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Detener cámara'", timeout=5000
            )
            client(payload, vueltas=2)
            page.wait_for_function(
                "document.getElementById('success').classList.contains('show')", timeout=15000
            )
            assert page.inner_text("#start") == "Iniciar cámara", "la cámara debe apagarse al completar"
            assert page.inner_text("#state") == "cámara detenida"
            assert page.locator("#again").count() == 0, "Recibir otro duplicaba a Reiniciar"
            assert page.locator("#done").count() == 0, "el banner viejo no debe existir"
            assert "tmp" in page.inner_text("#sname") or "." in page.inner_text("#sname")
            stime_txt = page.inner_text("#stime")
            assert "en " in stime_txt and "KB" in stime_txt, f"tiempo/tamaño raro: {stime_txt}"
            with urllib.request.urlopen(BASE + "/status") as r:
                st = json.loads(r.read())
            assert st["done"] and st["done"]["elapsed"] > 0, f"done sin elapsed: {st['done']}"
            saved = os.path.join(dest_dir, os.path.basename(payload))
            assert os.path.isfile(saved), f"no se guardó en la carpeta nueva: {saved}"
            assert st["done"]["dest"] == saved, f"dest inesperado: {st['done']}"
            assert dest_dir in page.inner_text("#spath"), f"overlay sin ruta: {page.inner_text('#spath')}"
            # Check verde circular y botón Reiniciar dentro del overlay
            assert page.locator("#success .check").is_visible()
            assert page.inner_text("#sreset") == "Reiniciar"

            # Reiniciar desde el overlay limpia el estado y vuelve a encender la cámara
            page.click("#sreset")
            page.wait_for_function(
                "!document.getElementById('success').classList.contains('show')", timeout=5000
            )
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Detener cámara'", timeout=5000
            )
            page.wait_for_timeout(600)
            assert page.locator(".cell").count() == 0, "la barra no se limpió tras reiniciar"
            assert page.inner_text("#state") == "cámara activa"

            # El botón ↺ del panel también vuelve a encender la cámara si estaba apagada
            page.click("#start")
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Iniciar cámara'", timeout=5000
            )
            page.click("#resetBtn")
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Detener cámara'", timeout=5000
            )
            page.click("#start")  # dejar cámara apagada para el resto
            page.wait_for_function(
                "document.getElementById('start').innerText === 'Iniciar cámara'", timeout=5000
            )

            # Overlay local con zxing-wasm: un QR real dibujado en un ImageData 720x720
            # debe decodificarse y dibujar el contorno, sin esperar al servidor.
            assert page.evaluate("typeof ZXingWASM !== 'undefined'"), "zxing-wasm no cargó"
            d = b"prueba overlay " * 80
            m, ch = split_file(d, "overlay.bin")
            frame = encode_frame(m, 0, ch[0]).decode("ascii")
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=8, border=4)
            qr.add_data(frame)
            qr.make(fit=True)
            buf = io.BytesIO()
            qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
            url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
            res = page.evaluate(
                """async ([url, expected]) => {
                  const img = new Image();
                  img.src = url;
                  await img.decode();
                  const cv = document.createElement('canvas');
                  cv.width = cv.height = 720;
                  const g = cv.getContext('2d');
                  g.fillStyle = '#111'; g.fillRect(0, 0, 720, 720);
                  g.drawImage(img, 40, 40, 640, 640);
                  const data = g.getImageData(0, 0, 720, 720);
                  const r = await ZXingWASM.readBarcodes(data, {
                    formats: ['QRCode'], tryHarder: true, maxNumberOfSymbols: 1,
                  });
                  if (!r || !r.length) return { ok: false, n: 0 };
                  window.__vqr1Show(r[0]);
                  return { ok: r[0].isValid && r[0].text === expected, n: r.length };
                }""",
                [url, frame],
            )
            assert res["ok"], f"zxing-wasm no decodificó el QR de prueba: {res}"
            lit = page.evaluate(
                """() => {
                  const c = document.getElementById('overlay');
                  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                  let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
                  return n;
                }"""
            )
            assert lit > 50, f"el overlay no dibujó el contorno: {lit} píxeles"

            browser.close()
        print("OK · página del receptor · zoom · barra por frames · modal solo lectura · reinicio")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
        os.unlink(payload)


if __name__ == "__main__":
    main()
