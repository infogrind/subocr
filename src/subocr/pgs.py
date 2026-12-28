"""Decoder for PGS (Blu-ray, `.sup`) subtitle streams.

A stream is a series of segments, grouped into display sets that end with an
END segment. Each display set replaces what is on screen; an empty one clears it.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

from .errors import SubocrError

_PALETTE = 0x14
_OBJECT = 0x15
_COMPOSITION = 0x16
_END = 0x80

_HEADER = struct.Struct(">2sIIBH")
_CLOCK_HZ = 90_000

# How long to show a caption that the stream never clears.
_FALLBACK_DURATION = 5.0


@dataclass(frozen=True)
class Image:
    """An 8-bit grayscale image: dark text on a white background."""

    width: int
    height: int
    pixels: bytes
    video_height: int  # of the frame it was authored for, which tells the text size


@dataclass(frozen=True)
class Caption:
    """One bitmap and the time it is on screen, in seconds."""

    start: float
    end: float
    image: Image


@dataclass(frozen=True)
class _Placement:
    object_id: int
    x: int
    y: int
    crop: tuple[int, int, int, int] | None  # x, y, width, height


@dataclass
class _Object:
    width: int
    height: int
    size: int  # expected length of the RLE data
    rle: bytearray = field(default_factory=bytearray)


@dataclass
class _Composition:
    time: float
    video_height: int
    palette_id: int
    placements: list[_Placement]


def parse_pgs(data: bytes) -> list[Caption]:
    """Decode every caption in a `.sup` stream."""
    captions: list[Caption] = []
    palettes: dict[int, dict[int, int]] = {}
    objects: dict[int, _Object] = {}
    composition: _Composition | None = None
    shown: tuple[float, Image] | None = None

    for time, kind, body in _segments(data):
        if kind == _COMPOSITION:
            composition, new_epoch = _parse_composition(time, body)
            if new_epoch:
                palettes.clear()
                objects.clear()
        elif kind == _PALETTE:
            _parse_palette(body, palettes)
        elif kind == _OBJECT:
            _parse_object(body, objects)
        elif kind == _END and composition is not None:
            image = _render(composition, palettes.get(composition.palette_id, {}), objects)
            now = composition.time
            composition = None
            if shown is not None:
                if image == shown[1]:
                    continue  # a refresh of the same picture
                if now > shown[0]:
                    captions.append(Caption(shown[0], now, shown[1]))
            shown = (now, image) if image is not None else None

    if shown is not None:
        captions.append(Caption(shown[0], shown[0] + _FALLBACK_DURATION, shown[1]))
    return captions


def _segments(data: bytes) -> Iterator[tuple[float, int, bytes]]:
    pos = 0
    while pos < len(data):
        if len(data) - pos < _HEADER.size:
            raise SubocrError("PGS subtitle data is truncated")
        magic, pts, _dts, kind, size = _HEADER.unpack_from(data, pos)
        if magic != b"PG":
            raise SubocrError("not a valid PGS subtitle stream")
        pos += _HEADER.size
        if pos + size > len(data):
            raise SubocrError("PGS subtitle data is truncated")
        yield pts / _CLOCK_HZ, kind, data[pos : pos + size]
        pos += size


def _parse_composition(time: float, body: bytes) -> tuple[_Composition, bool]:
    (video_height,) = struct.unpack_from(">H", body, 2)
    state, palette_id, count = body[7], body[9], body[10]
    placements = []
    pos = 11
    for _ in range(count):
        object_id, _window, flags, x, y = struct.unpack_from(">HBBHH", body, pos)
        pos += 8
        crop = None
        if flags & 0x80:
            crop = struct.unpack_from(">HHHH", body, pos)
            pos += 8
        placements.append(_Placement(object_id, x, y, crop))
    # 0x80 starts an epoch; 0x40 is an acquisition point, which resends
    # everything it needs, so nothing has to be dropped for it.
    return _Composition(time, video_height, palette_id, placements), state == 0x80


def _parse_palette(body: bytes, palettes: dict[int, dict[int, int]]) -> None:
    """Store each entry as its gray level, composited on black and inverted.

    Captions are light text with a dark outline. On black the outline
    disappears, and inverting gives the black-on-white that OCR handles best.
    """
    palette = palettes.setdefault(body[0], {})
    for pos in range(2, len(body) - 4, 5):
        entry, luma, _cr, _cb, alpha = body[pos : pos + 5]
        level = min(max((luma - 16) * 255 // 219, 0), 255)  # limited to full range
        palette[entry] = 255 - level * alpha // 255


def _parse_object(body: bytes, objects: dict[int, _Object]) -> None:
    object_id, _version, flags = struct.unpack_from(">HBB", body)
    if flags & 0x80:  # first fragment
        size = int.from_bytes(body[4:7]) - 4  # the size includes width and height
        width, height = struct.unpack_from(">HH", body, 7)
        objects[object_id] = _Object(width, height, size, bytearray(body[11:]))
    elif object_id in objects:
        objects[object_id].rle += body[4:]


def _render(
    composition: _Composition, palette: dict[int, int], objects: dict[int, _Object]
) -> Image | None:
    """Draw all objects on one white canvas that just fits them."""
    lookup = bytes(palette.get(i, 255) for i in range(256))
    parts: list[tuple[int, int, int, list[bytes]]] = []
    for placement in composition.placements:
        obj = objects.get(placement.object_id)
        if obj is None or len(obj.rle) < obj.size:
            continue  # missing or incomplete, nothing sensible to draw
        rows = [row.translate(lookup) for row in _decode_rle(bytes(obj.rle), obj.width, obj.height)]
        width = obj.width
        if placement.crop is not None:
            left, top, crop_width, crop_height = placement.crop
            rows = [row[left : left + crop_width] for row in rows[top : top + crop_height]]
            width = len(rows[0]) if rows else 0
        if width and rows:
            parts.append((placement.x, placement.y, width, rows))

    if not parts:
        return None
    x0 = min(x for x, _, _, _ in parts)
    y0 = min(y for _, y, _, _ in parts)
    canvas_width = max(x + w for x, _, w, _ in parts) - x0
    canvas_height = max(y + len(rows) for _, y, _, rows in parts) - y0
    canvas = bytearray(b"\xff" * (canvas_width * canvas_height))
    for x, y, width, rows in parts:
        for i, row in enumerate(rows):
            offset = (y - y0 + i) * canvas_width + x - x0
            canvas[offset : offset + width] = row
    if min(canvas) == 255:
        return None  # fully transparent
    return Image(canvas_width, canvas_height, bytes(canvas), composition.video_height)


def _decode_rle(rle: bytes, width: int, height: int) -> list[bytes]:
    """Expand run-length data to rows of palette indexes.

    CC: one pixel of color CC. 00 00: end of line. Otherwise 00 is followed by
    a flag byte: bit 6 = 14-bit length, bit 7 = color byte follows (else 0).
    """
    rows: list[bytes] = []
    row = bytearray()
    pos = 0
    try:
        while pos < len(rle) and len(rows) < height:
            color, length = rle[pos], 1
            pos += 1
            if color == 0:
                flags = rle[pos]
                pos += 1
                if flags == 0:
                    rows.append(bytes(row[:width].ljust(width, b"\0")))
                    row.clear()
                    continue
                length = flags & 0x3F
                if flags & 0x40:
                    length = length << 8 | rle[pos]
                    pos += 1
                if flags & 0x80:
                    color = rle[pos]
                    pos += 1
            row += bytes((color,)) * length
    except IndexError:
        raise SubocrError("PGS subtitle image data is corrupt") from None
    if row and len(rows) < height:
        rows.append(bytes(row[:width].ljust(width, b"\0")))
    rows += [bytes(width)] * (height - len(rows))
    return rows
