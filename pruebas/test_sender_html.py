"""Prueba del sender HTML en Chromium real.

Abre sender/sender.html, carga un archivo, pulsa empezar, captura el canvas y
decodifica el QR con pyzbar, comparándolo con el frame esperado de qrfile.py.

Uso: .venv/bin/python pruebas/test_sender_html.py
"""
from __future__ import annotations

import base64
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zbar_fix  # noqa: F401

import cv2
import numpy as np
from pyzbar.pyzbar import decode as zbar_decode
from playwright.sync_api import sync_playwright

from qrfile import CHUNK_SIZE, decode_frame, encode_frame, split_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "sender", "sender.html")


def expected_frames(path: str) -> tuple:
    with open(path, "rb") as f:
        data = f.read()
    meta, chunks = split_file(data, os.path.basename(path))
    return meta, [encode_frame(meta, i, c).decode("ascii") for i, c in enumerate(chunks)]


def main() -> None:
    payload = os.urandom(7000)
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tmp:
        tmp.write(payload)
        path = tmp.name
    meta, expected = expected_frames(path)
    assert len(expected) == 7, f"esperaba 7 frames, hay {len(expected)}"

    with sync_playwright() as pw:
        chrome = os.path.expanduser(
            "~/Library/Caches/ms-playwright/chromium-1243/chrome-mac-arm64/"
            "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
        )
        browser = pw.chromium.launch(executable_path=chrome if os.path.exists(chrome) else None)
        page = browser.new_page(viewport={"width": 1100, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("file://" + HTML)
        assert not errors, errors

        # UI inicial: botón deshabilitado y sin info de archivo
        assert page.is_disabled("#start"), "Empezar debe estar deshabilitado sin archivo"
        page.set_input_files("#file", path)
        page.wait_for_function("document.getElementById('drop').classList.contains('hasfile')")

        meta_full = page.inner_text("#fileMeta")
        assert "≈" in meta_full and "sha256" in meta_full, f"faltan datos del archivo: {meta_full}"
        assert page.locator("#eta").count() == 0, "el tiempo no debe ir arriba"
        fps_txt = page.inner_text("#fpsLabel")
        assert fps_txt.endswith("fps") and "ms" not in fps_txt, f"etiqueta de velocidad incorrecta: {fps_txt}"
        assert not page.is_disabled("#start"), "Empezar debe habilitarse con archivo"

        # SHA abreviado en pantalla y completo en el tooltip
        sha = meta.sha256.hex()
        meta_text = page.inner_text("#fileMeta").replace("\n", "").replace(" ", "")
        assert sha[:12] in meta_text, f"prefijo de sha ausente: {meta_text}"
        assert sha not in meta_text, "el sha no debe mostrarse completo"
        assert page.get_attribute("#fileMeta", "title") == sha, "el tooltip debe llevar el sha completo"

        # Nombre y datos centrados juntos en el box (sin hueco entre ellos)
        geom = page.evaluate("""() => {
          const box = document.getElementById('drop').getBoundingClientRect();
          const n = document.getElementById('fileName').getBoundingClientRect();
          const m = document.getElementById('fileMeta').getBoundingClientRect();
          return { boxCy: box.top + box.height / 2, nCy: n.top + n.height / 2,
                   mCy: m.top + m.height / 2, gap: m.top - n.bottom };
        }""")
        assert abs(geom["nCy"] - geom["boxCy"]) < 30, f"nombre descentrado: {geom}"
        assert abs(geom["mCy"] - geom["boxCy"]) < 30, f"datos descentrados: {geom}"
        assert geom["gap"] < 6, f"hueco entre nombre y datos: {geom}"

        # Densidad: Baja usa 256 B por frame y multiplica los frames
        page.select_option("#density", "256")
        page.wait_for_timeout(150)
        low_meta = page.inner_text("#fileMeta").replace("\n", "")
        assert f"{len(payload) // 256 + (1 if len(payload) % 256 else 0)} frames" in low_meta, \
            f"densidad baja no recalculó frames: {low_meta}"
        page.select_option("#density", "1024")
        page.wait_for_timeout(150)

        # Velocidad: cambiar a 10 fps debe actualizar la etiqueta
        page.eval_on_selector("#fps", "el => { el.value = 10; el.dispatchEvent(new Event('input')); }")
        assert "10 fps" in page.inner_text("#fpsLabel")

        page.click("#start")
        page.wait_for_selector("#live", state="visible")
        page.wait_for_timeout(400)
        assert page.inner_text("#start") == "Detener", "el botón debe cambiar a Detener"
        assert page.locator("#stop").count() == 0, "no debe existir un segundo Detener"
        assert page.is_visible("#fullscreen"), "pantalla completa solo debe verse al enviar"
        assert "frame " in page.inner_text("#hudFrame"), "HUD sin frame"
        hud_txt = page.inner_text("#hudFrame")
        assert "≈" in hud_txt and "KB" in hud_txt, f"HUD sin tiempo/peso: {hud_txt}"
        assert hud_txt.index("KB") < hud_txt.index("≈") < hud_txt.index("frame"), \
            f"orden esperado peso · tiempo · frame: {hud_txt}"
        assert page.inner_text("#hudName") == "tmp" or "." in page.inner_text("#hudName")

        # Captura el canvas tal cual se dibuja y lo decodifica
        data_url = page.eval_on_selector("#qr", "el => el.toDataURL('image/png')")
        raw = base64.b64decode(data_url.split(",", 1)[1])
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        assert img is not None, "el canvas está vacío"
        # El canvas está a 1 px por módulo; se escala como lo vería una cámara.
        img = cv2.resize(img, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
        symbols = zbar_decode(img)
        assert symbols, "el canvas no contiene un QR decodificable"
        parsed = decode_frame(symbols[0].data)
        assert parsed is not None, "el QR no es un frame VQR1 válido"
        got_meta, index, chunk = parsed
        assert got_meta.sha256 == meta.sha256, "SHA del frame no coincide"
        assert got_meta.total == meta.total
        assert 0 <= index < meta.total
        assert chunk == payload[index * CHUNK_SIZE:(index + 1) * CHUNK_SIZE], "payload distinto"

        # El HUD muestra progreso
        hud = page.inner_text("#hudFrame")
        assert f"/{meta.total}" in hud, f"HUD sin progreso: {hud}"

        # El QR no debe cambiar de tamaño ni de sitio entre frames
        box1 = page.locator("#qr").bounding_box()
        page.wait_for_timeout(1400)
        box2 = page.locator("#qr").bounding_box()
        assert abs(box1["width"] - box2["width"]) < 1, f"el QR cambia de ancho: {box1} vs {box2}"
        assert abs(box1["x"] - box2["x"]) < 1 and abs(box1["y"] - box2["y"]) < 1, \
            f"el QR se mueve: {box1} vs {box2}"

        # Frames en caliente (sin detener): fps lento para muestrear con fiabilidad
        # El tiempo del HUD cambia con la velocidad y con los frames activos
        page.eval_on_selector("#fps", "el => { el.value = 15; el.dispatchEvent(new Event('input')); }")
        t_fast = page.inner_text("#hudFrame").split("·")[1].strip()
        page.eval_on_selector("#fps", "el => { el.value = 1; el.dispatchEvent(new Event('input')); }")
        t_slow = page.inner_text("#hudFrame").split("·")[1].strip()
        assert t_fast != t_slow, f"el tiempo del HUD no cambia con fps: {t_fast} vs {t_slow}"
        page.eval_on_selector("#fps", "el => { el.value = 3; el.dispatchEvent(new Event('input')); }")
        page.wait_for_timeout(400)
        page.click("#framesBtn")
        page.wait_for_selector("#framesModal.show", timeout=3000)
        assert page.locator(".fbtn").count() == meta.total, "un botón por frame"
        assert page.locator(".fbtn.off").count() == 0, "todos verdes al abrir"
        page.locator(".fbtn").nth(3).click()  # apagar frame 4 mientras envía
        page.click("#framesClose")
        page.wait_for_selector("#framesModal", state="hidden")
        seen = set()
        for _ in range(18):
            page.wait_for_timeout(110)
            hud2 = page.inner_text("#hudFrame")
            seen.add(hud2.split("frame ")[1].split("/")[0].strip())
        assert "4" not in seen and len(seen) >= 4, f"el frame 4 apagado no debe salir: {seen}"

        # Deseleccionar todos NO detiene el envío; elegir el 3 reanuda con ese solo
        page.click("#framesBtn")
        page.wait_for_selector("#framesModal.show", timeout=3000)
        page.click("#framesNone")
        page.wait_for_timeout(300)
        assert page.is_visible("#live"), "deseleccionar todos no debe detener el envío"
        assert page.inner_text("#start") == "Detener"
        page.locator(".fbtn").nth(2).click()
        assert page.locator(".fbtn.off").count() == meta.total - 1
        page.click("#framesClose")
        page.wait_for_selector("#framesModal", state="hidden")
        seen = set()
        for _ in range(10):
            page.wait_for_timeout(120)
            hud2 = page.inner_text("#hudFrame")
            seen.add(hud2.split("frame ")[1].split("/")[0].strip())
        assert seen == {"3"}, f"con 1 frame activo debe quedar estático en el 3: {seen}"

        # Activar el 5 en caliente: alterna solo 3 y 5
        page.click("#framesBtn")
        page.wait_for_selector("#framesModal.show", timeout=3000)
        page.locator(".fbtn").nth(4).click()
        page.click("#framesClose")
        seen = set()
        for _ in range(16):
            page.wait_for_timeout(110)
            hud2 = page.inner_text("#hudFrame")
            seen.add(hud2.split("frame ")[1].split("/")[0].strip())
        assert seen == {"3", "5"}, f"con 2 frames activos: {seen}"

        page.click("#start")
        page.wait_for_selector("#live", state="hidden")
        browser.close()

    os.unlink(path)
    print(f"OK · {meta.total} frames esperados · QR decodificado en canvas · frame {index} verificado")


if __name__ == "__main__":
    main()
