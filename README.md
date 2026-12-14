# qrfile-mac

Transferencia de archivos por **canal óptico**: el sender muestra los datos como una
secuencia de QR en bucle, el Android hace de cámara por WiFi, y esta Mac decodifica y
reensambla el archivo. El archivo nunca se guarda en el teléfono.

```
[PC Windows: sender.py]  →  pantalla con QRs  →  [Android: Chrome + cámara]  →  WiFi  →  [Mac: receiver.py]
```

Sin límite de tamaño: solo cambia el tiempo de transferencia.

## Requisitos

**Mac (receptor)**

```sh
brew install zbar
python3 -m venv .venv
.venv/bin/pip install -r requirements-receiver.txt
```

**Windows (sender)**

```bat
python -m pip install -r requirements-sender.txt
```

Copia la carpeta completa del repo al Windows (incluye `qrfile.py` y `sender/`).

## Uso

### 1. Sender (Windows)

```bat
python sender\sender.py C:\ruta\archivo.txt
```

Pantalla completa con los QR en bucle. `Espacio` pausa, `Esc` sale, flechas cambian fps.
`--windowed` lo muestra en una ventana fija (útil para pruebas en un solo equipo).

Alternativa sin ventana: `sender_html.py` genera una página HTML autocontenida con los QR
embebidos, que cualquier navegador cicla sola:

```sh
python sender/sender_html.py archivo.bin /tmp/sender.html && open /tmp/sender.html
```

### 2. Receptor en la Mac (cámara del teléfono)

```sh
.venv/bin/python receiver/receiver.py --serve --port 8765 --out recibidos
```

Imprime la URL, por ejemplo `http://192.168.1.101:8765`.

### 3. Android

Chrome exige *origen seguro* para abrir la cámara. Una vez:

1. Abre `chrome://flags/#unsafely-treat-insecure-origin-as-secure`.
2. Pega `http://192.168.1.101:8765` (la URL que imprimió el receptor) y activa el flag.
3. Relanza Chrome y abre esa URL.
4. **Iniciar cámara** y apunta al QR de la pantalla del sender.

La página sube ~5 fps al receptor y muestra una **barra de progreso** con nombre del
archivo, trozos recibidos y tamaño. Cuando el receptor completa todos los trozos y el
SHA256 coincide, escribe el archivo en `recibidos/` y termina.

### Alternativa: fuente de video

```sh
.venv/bin/python receiver/receiver.py http://ip:8080/video --out recibidos   # stream MJPEG
.venv/bin/python receiver/receiver.py grabacion.mp4 --out recibidos          # video
```

## Pruebas (sin teléfono)

```sh
.venv/bin/python pruebas/m0_roundtrip.py        # codec puro
.venv/bin/python pruebas/m0_camara_sim.py       # degradación tipo cámara
.venv/bin/python pruebas/make_video.py          # video sintético
.venv/bin/python pruebas/mjpeg_server.py /tmp/x # stream MJPEG local
.venv/bin/python pruebas/cliente_web.py /tmp/x http://127.0.0.1:8765 3  # emula el navegador
```

## Protocolo

Ver [protocolo.md](protocolo.md). Resumen: frame `VQR1` = cabecera (SHA256, nombre,
tamaño, total) + índice + CRC32 + 1024 B de payload, codificado en **base64** dentro del QR
(zbar re-codifica binario a UTF-8 y lo corrompería). El sender repite en bucle; el receptor
descarta duplicados y valida al final.

## Rendimiento medido

| Etapa | Medición |
|---|---|
| Decode por frame (720p, blur, rotación) | ~84 ms → 11 fps máx |
| Sender recomendado | 5 fps (0.2 s por QR) |
| Throughput útil | ~5 KB/s (5 fps × 1 KB) |

Referencia: 1 MB ≈ 3.5 min · 5 MB ≈ 17 min · 20 MB ≈ 70 min.

## Notas

- QR: nivel L, base64, borde 4 módulos. Brillo alto y app fija en pantalla ayudan.
- zbar puede imprimir un warning de *databar* al ver imágenes sin QR; es ruido, no afecta.
- Cifrado opcional antes de enviar (`age`/`gpg`): el canal es visible.
