# protocolo.md — v1

Canal visual unidireccional: sender muestra QRs en bucle, Android captura, Mac decodifica.
Sin límite de tamaño por diseño (solo cambia el tiempo). Sin red entre sender y Mac.

## Constantes

| Constante       | Valor      |
|-----------------|------------|
| MAGIC           | `VQR1`     |
| VERSION         | `1`        |
| CHUNK_SIZE      | 256-1024 B (elegible en el sender; receptor usa `payload_len`) |
| CRC             | CRC32 por frame (`zlib.crc32`) |
| Integridad final| SHA256 del archivo completo |
| Nivel QR        | L (máx capacidad), byte mode |
| Borde QR        | quiet zone 4 módulos (blanco) |

## Frame

```
magic       4 B   "VQR1"
version     1 B   = 1
flags       1 B   0
sha256     32 B   SHA256 del archivo completo
name_len    2 B   big-endian
name        n B   UTF-8, basename
total_size  8 B   big-endian, bytes del archivo
total       4 B   big-endian, número de frames = ceil(total_size/CHUNK_SIZE)
index       4 B   big-endian, 0-based
crc32       4 B   big-endian, CRC32 del payload (sin el frame completo)
payload_len 4 B   big-endian
payload     n B   trozo del archivo, 1..CHUNK_SIZE
```

Frame mínimo (payload 0) no existe: el último frame lleva el resto (>0).
Overhead = 63 B + name_len ≈ 64-90 B.

## Flujo

1. Sender calcula SHA256 y trocea; hace bucle `index 0..total-1`, con pausa configurable.
   Puede emitir solo un subconjunto de frames (repetición manual de los que falten).
2. Receiver identifica el archivo por `(sha256, total)`: si cambia el total (otra densidad)
   o el sha, reinicia la sesión. Descarta duplicados y valida CRC.
3. Al tener `total` trozos válidos: verifica SHA256, reensambla en orden y escribe el archivo.
4. Si falta algo, sigue capturando: los frames se repiten infinitamente hasta completar.

## Seguridad

Canal óptico: cualquiera que vea la pantalla puede grabar los QRs. El protocolo no cifra.
Para datos sensibles: cifrar antes (`age`/`gpg`) y pasar el contenedor como archivo.
