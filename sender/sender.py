"""Sender VQR1: muestra los frames QR de un archivo en bucle fullscreen.

Windows:
  pip install qrcode pillow
  python sender.py archivo.bin              # pantalla completa
  python sender.py archivo.bin --windowed   # ventana fija encima (pruebas)

Controles: Espacio pausa/cancela · Esc salir · flechas +/- velocidad
Boucle infinito: los frames se repiten hasta que cierres.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qrcode
import tkinter as tk
from PIL import Image, ImageTk

from qrfile import CHUNK_SIZE, encode_frame, split_file

BG = "#111111"


def build_images(meta, chunks, box: int):
    imgs = []
    for i, chunk in enumerate(chunks):
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=box,
            border=4,
        )
        qr.add_data(encode_frame(meta, i, chunk))
        qr.make(fit=True)
        imgs.append(qr.make_image(fill_color="black", back_color="white").convert("RGB"))
    return imgs


class Sender(tk.Tk):
    def __init__(self, path: str, fps: float = 5.0, windowed: bool = False):
        super().__init__()
        self.withdraw()
        self.title("vqr1 sender")
        self.configure(bg=BG)
        if windowed:
            self.geometry("1000x1000+40+40")
            self.attributes("-topmost", True)
        else:
            self.attributes("-fullscreen", True)
        self.path = path
        self.interval = 1.0 / fps
        self.index = 0
        self.paused = False
        self.running = True

        with open(path, "rb") as f:
            data = f.read()
        self.meta, self.chunks = split_file(data, os.path.basename(path))
        if self.meta.total == 0:
            raise SystemExit("archivo vacío")
        self.images = build_images(self.meta, self.chunks, box=6)

        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.photo = None
        self._img_id = self.canvas.create_image(0, 0, anchor="nw")
        self._txt_id = self.canvas.create_text(
            20, 20, anchor="nw", fill="#bbbbbb", font=("Consolas", 14), text=""
        )
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<space>", self.toggle_pause)
        self.bind("<plus>", lambda e: self.change_fps(1))
        self.bind("<minus>", lambda e: self.change_fps(-1))
        self.bind("<Right>", lambda e: self.change_fps(1))
        self.bind("<Left>", lambda e: self.change_fps(-1))
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.after(50, self.redraw)
        self.after(80, self.tick)
        self.deiconify()

    def change_fps(self, delta: float) -> None:
        fps = min(15.0, max(1.0, 1.0 / self.interval + delta))
        self.interval = 1.0 / fps

    def toggle_pause(self, _event=None) -> None:
        self.paused = not self.paused

    def redraw(self) -> None:
        if not self.images:
            return
        img = self.images[self.index]
        w = self.canvas.winfo_width() or 800
        h = self.canvas.winfo_height() or 600
        avail = max(50, min(w, h) - 90)
        scaled = img.resize((avail, avail), Image.NEAREST)
        self.photo = ImageTk.PhotoImage(scaled)
        self.canvas.itemconfig(self._img_id, image=self.photo)
        self.canvas.coords(self._img_id, (w - avail) // 2, (h - avail) // 2 + 10)
        self.canvas.coords(self._txt_id, 16, 12)
        self.canvas.itemconfig(
            self._txt_id,
            text=(f"{self.meta.name}  ·  frame {self.index + 1}/{self.meta.total}"
                  f"  ·  {1/self.interval:.0f} fps  ·  "
                  f"{'PAUSA' if self.paused else 'enviando'}"
                  f"  ·  (Esc salir, espacio pausa)"),
        )

    def tick(self) -> None:
        if not self.running:
            return
        if not self.paused:
            self.index = (self.index + 1) % self.meta.total
            self.redraw()
        self.after(int(self.interval * 1000), self.tick)


def main() -> None:
    windowed = "--windowed" in sys.argv
    path = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    if not path:
        print(__doc__)
        raise SystemExit(1)
    if not os.path.isfile(path):
        raise SystemExit(f"no existe: {path}")
    # Referencia fuerte: si el objeto Tk solo vive como temporal, el GC
    # destruye la ventana y mainloop() retorna al instante.
    app = Sender(path, windowed=windowed)
    app.mainloop()


if __name__ == "__main__":
    main()
