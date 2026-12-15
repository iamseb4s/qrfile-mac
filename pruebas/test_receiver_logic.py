"""Pruebas de la lógica del receptor sin cámara:

- cambio de densidad a mitad de envío: reinicia con la segmentación nueva
- archivo ya entregado: se ignora hasta "Recibir otro"

Uso: .venv/bin/python pruebas/test_receiver_logic.py
"""
from __future__ import annotations

import hashlib
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "receiver"))

import zbar_fix  # noqa: F401

import cv2
import numpy as np
import qrcode

from qrfile import Meta, encode_frame, reassemble
from receiver import Session


def build_frames(data: bytes, name: str, chunk: int):
    sha = hashlib.sha256(data).digest()
    total = max(1, math.ceil(len(data) / chunk))
    meta = Meta(name=name, sha256=sha, total_size=len(data), total=total)
    imgs = []
    for i in range(total):
        payload = data[i * chunk:(i + 1) * chunk]
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=4, border=4)
        qr.add_data(encode_frame(meta, i, payload))
        qr.make(fit=True)
        rgb = np.array(qr.make_image(fill_color="black", back_color="white").convert("RGB"))
        imgs.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    return meta, imgs


def main() -> None:
    data = os.urandom(4000)
    name = "logica.bin"
    meta_fine, imgs_fine = build_frames(data, name, 256)     # 16 frames
    meta_coarse, imgs_coarse = build_frames(data, name, 1024)  # 4 frames
    assert meta_fine.total == 16 and meta_coarse.total == 4

    # 1) Empieza en densidad baja (256) y a mitad cambia a alta (1024)
    s = Session()
    for img in imgs_fine[:8]:
        s.feed(img)
    assert s.meta is not None and s.meta.total == 16
    assert len(s.chunks) == 8, f"esperaba 8 trozos, hay {len(s.chunks)}"
    for _ in range(2):
        for img in imgs_coarse:
            s.feed(img)
            if s.complete:
                break
        if s.complete:
            break
    assert s.meta is not None and s.meta.total == 4, f"no reinició con la densidad nueva: {s.meta.total}"
    assert s.complete, f"no completó tras el cambio: {len(s.chunks)}/{s.meta.total}"
    assert reassemble(s.meta, s.chunks) == data, "datos reensamblados no coinciden"
    print("OK · cambio de densidad a mitad reinicia y completa con la nueva segmentación")

    # 2) Archivo ya entregado: se ignora
    s2 = Session(ignore={meta_coarse.sha256})
    for _ in range(2):
        for img in imgs_coarse:
            s2.feed(img)
    assert not s2.complete, "no debería completar un archivo ya entregado"
    assert s2.same_again, "debe marcar same_again para avisar en la UI"
    assert s2.meta is None
    print("OK · archivo ya entregado se ignora y marca same_again")


if __name__ == "__main__":
    main()
