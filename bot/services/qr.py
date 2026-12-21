from __future__ import annotations

import io

import segno


def make_qr_png(data: str, scale: int = 8, border: int = 2) -> bytes:
    """Generate a PNG QR code in memory with zero native dependencies."""
    qr = segno.make(data, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=scale, border=border, dark="#111111", light="#ffffff")
    return buf.getvalue()
