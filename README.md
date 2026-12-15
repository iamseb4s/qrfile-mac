# qrfile-mac

Transferencia de archivos por **canal óptico**: el sender muestra los datos como una
secuencia de QR en bucle, el Android hace de cámara por WiFi, y esta Mac decodifica y
reensambla el archivo. El archivo nunca se guarda en el teléfono.

```
[PC Windows: sender.py]  →  pantalla con QRs  →  [Android: Chrome + cámara]  →  WiFi  →  [Mac: receiver.py]
```

Sin límite de tamaño: solo cambia el tiempo de transferencia.

## Requisitos

**Receptor (macOS o Windows)**

macOS:

```sh
brew install zbar
python3 -m venv .venv
.venv/bin/pip install -r requirements-receiver.txt
```

Windows:

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements-receiver.txt
```

En Windows `pyzbar` trae la DLL de zbar en el wheel: no hace falta instalar zbar aparte.
Si falla, instala el runtime de Visual C++ y verifica con
`python -c "from pyzbar.pyzbar import decode; print('ok')"`.

**Sender (cualquier sistema con navegador)**

`sender/sender.html` no necesita Python ni instalación.

## Uso

### 1. Sender (cualquier sistema, sin instalar nada)

Abre **`sender/sender.html`** en cualquier navegador. Es un único archivo autocontenido
(generador de QR incluido) que funciona también desde `file://`, sin servidor ni Python.

1. Selecciona el archivo (o arrástralo).
2. Ajusta velocidad (1-15 fps), **densidad** del QR (Baja 256 B / Media 512 B / Alta 1024 B
   por frame) y, si quieres repetir solo algunos frames, escríbelos en **Frames**
   (p. ej. `500, 501, 700-710`; vacío = todos).
3. **Empezar a enviar**: el QR aparece en la tarjeta y se repite en bucle.
   `Espacio` pausa, `Esc` detiene, `F` alterna pantalla completa.

Cambiar de densidad reinicia la recepción en la Mac (es otra segmentación).

Para desarrollo del HTML: edita `sender/web/` y ejecuta `python3 sender/build.py`.

Alternativa en Python (Windows):

```bat
python sender\sender.py C:\ruta\archivo.txt
```

Pantalla completa con los QR en bucle. `Espacio` pausa, `Esc` sale, flechas cambian fps.
`--windowed` lo muestra en una ventana fija (útil para pruebas en un solo equipo).

### 2. Receptor en la Mac (cámara del teléfono)

```sh
.venv/bin/python receiver/receiver.py --serve --port 8765 --out recibidos
```

Imprime la URL, por ejemplo `http://192.168.1.101:8765`.

Los archivos se guardan por defecto en `recibidos/` (relativo a donde lanzas el receptor;
`--out` cambia la carpeta inicial). La página muestra la carpeta destino en el panel
(`→ /ruta`) y el icono de carpeta permite cambiarla en caliente; si la carpeta no existe
se crea.

### 3. Android

Chrome exige *origen seguro* para abrir la cámara. Una vez:

1. Abre `chrome://flags/#unsafely-treat-insecure-origin-as-secure`.
2. Pega `http://192.168.1.101:8765` (la URL que imprimió el receptor) y activa el flag.
3. Relanza Chrome y abre esa URL.
4. **Iniciar cámara** y apunta al QR de la pantalla del sender.

El teléfono decodifica cada QR con **zxing-wasm** y envía solo el texto del frame a
`/payload`; el receptor valida CRC/base64 y acumula. La página muestra una **barra
dividida en frames** (un cuadro por frame, verde si llegó) y el icono de cuadrícula abre
un modal en solo lectura (verde recibido, rojo faltante). El contorno sobre la cámara se
dibuja al instante en el propio teléfono.

Al completar todos los trozos y validar el SHA256 escribe el archivo, apaga la cámara y
muestra un overlay con check verde, nombre, tiempo, ruta final y **Reiniciar** (que
vuelve a encender la cámara). El icono `↺` del panel hace lo mismo. El archivo entregado
se ignora hasta reiniciar.

### Alternativa: fuente de video

```sh
.venv/bin/python receiver/receiver.py http://ip:8080/video --out recibidos   # stream MJPEG
.venv/bin/python receiver/receiver.py grabacion.mp4 --out recibidos          # video
```

## Pruebas (sin teléfono)

```sh
.venv/bin/python tests/m0_roundtrip.py        # codec puro
.venv/bin/python tests/m0_camara_sim.py       # degradación tipo cámara
.venv/bin/python tests/make_video.py          # video sintético
.venv/bin/python tests/mjpeg_server.py /tmp/x # stream MJPEG local
.venv/bin/python tests/cliente_web.py /tmp/x http://127.0.0.1:8765 3  # emula el navegador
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
