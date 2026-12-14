"""Codec del protocolo VQR1: troceo, frames, validación y reensamblado.

Compartido por sender (Windows) y receiver (Mac). Solo stdlib.
"""
from __future__ import annotations

import base64
import hashlib
import math
import struct
import zlib
from dataclasses import dataclass

MAGIC = b"VQR1"
VERSION = 1
CHUNK_SIZE = 1024

_HEAD = struct.Struct(">4sBB32sH8sI")
_TAIL = struct.Struct(">III")


def _name_bytes(name: str) -> bytes:
    raw = name.encode("utf-8")
    if len(raw) > 255:
        raw = raw[:255]
    return raw


@dataclass
class Meta:
    name: str
    sha256: bytes
    total_size: int
    total: int


def split_file(data: bytes, name: str) -> tuple[Meta, list[bytes]]:
    sha = hashlib.sha256(data).digest()
    total = max(1, math.ceil(len(data) / CHUNK_SIZE)) if data else 0
    chunks = [data[i * CHUNK_SIZE:(i + 1) * CHUNK_SIZE] for i in range(total)]
    return Meta(name=name, sha256=sha, total_size=len(data), total=total), chunks


def encode_frame(meta: Meta, index: int, payload: bytes) -> bytes:
    """Devuelve el contenido ASCII (base64) que va dentro del QR.

    zbar decodifica el contenido del QR como texto y lo re-codifica a UTF-8:
    cualquier byte >= 0x80 se corrompe. Por eso el frame binario viaja en
    base64, que es ASCII puro y pasa intacto.
    """
    if not (0 <= index < meta.total):
        raise ValueError("index fuera de rango")
    if not (1 <= len(payload) <= CHUNK_SIZE):
        raise ValueError("payload fuera de rango")
    name = _name_bytes(meta.name)
    head = _HEAD.pack(MAGIC, VERSION, 0, meta.sha256, len(name),
                      meta.total_size.to_bytes(8, "big"), meta.total)
    tail = _TAIL.pack(index, zlib.crc32(payload) & 0xFFFFFFFF, len(payload))
    return base64.b64encode(head + name + tail + payload)


def decode_frame(raw: bytes) -> tuple[Meta, int, bytes] | None:
    """Recibe el contenido ASCII del QR y devuelve (meta, index, payload) o None."""
    try:
        raw = base64.b64decode(raw.strip(), validate=True)
    except Exception:
        return None
    if len(raw) < _HEAD.size:
        return None
    magic, version, _flags, sha, name_len, size_bytes, total = _HEAD.unpack_from(raw, 0)
    if magic != MAGIC or version != VERSION:
        return None
    pos = _HEAD.size
    if len(raw) < pos + name_len + _TAIL.size:
        return None
    name = raw[pos:pos + name_len].decode("utf-8", "replace")
    pos += name_len
    index, crc, payload_len = _TAIL.unpack_from(raw, pos)
    pos += _TAIL.size
    if payload_len < 1 or len(raw) != pos + payload_len:
        return None
    payload = raw[pos:]
    if zlib.crc32(payload) & 0xFFFFFFFF != crc:
        return None
    if index >= total:
        return None
    meta = Meta(name=name, sha256=sha, total_size=int.from_bytes(size_bytes, "big"), total=total)
    return meta, index, payload


def reassemble(meta: Meta, chunks: dict[int, bytes]) -> bytes:
    if len(chunks) != meta.total:
        missing = meta.total - len(chunks)
        raise ValueError(f"faltan {missing} trozos")
    data = b"".join(chunks[i] for i in range(meta.total))
    if len(data) != meta.total_size:
        raise ValueError(f"tamaño {len(data)} != esperado {meta.total_size}")
    if hashlib.sha256(data).digest() != meta.sha256:
        raise ValueError("SHA256 no coincide")
    return data


def safe_name(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "recibido.bin"
    return "".join(c for c in base if c not in '\x00/\\:*?"<>|') or "recibido.bin"
