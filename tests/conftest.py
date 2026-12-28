"""Builders for PGS streams, so that no test needs a real movie."""

from __future__ import annotations

import itertools
import struct

from AppKit import (
    NSAttributedString,
    NSFont,
    NSFontAttributeName,
    NSGraphicsContext,
)
from Foundation import NSMakePoint
from Quartz import (
    CGBitmapContextCreate,
    CGBitmapContextCreateImage,
    CGColorSpaceCreateDeviceGray,
    CGContextFillRect,
    CGContextSetGrayFillColor,
    CGDataProviderCopyData,
    CGImageGetDataProvider,
    CGRectMake,
    kCGImageAlphaNone,
)

from subocr.pgs import Image


def segment(time: float, kind: int, body: bytes = b"") -> bytes:
    return struct.pack(">2sIIBH", b"PG", round(time * 90_000), 0, kind, len(body)) + body


def composition(
    time: float, *objects: tuple, state: int = 0x80, palette: int = 0, height: int = 1080
) -> bytes:
    """Each object is (id, x, y) or (id, x, y, (crop x, y, width, height))."""
    body = struct.pack(">HHBHBBBB", 1920, height, 0x10, 0, state, 0, palette, len(objects))
    for object_id, x, y, *crop in objects:
        body += struct.pack(">HBBHH", object_id, 0, 0x80 if crop else 0, x, y)
        if crop:
            body += struct.pack(">HHHH", *crop[0])
    return segment(time, 0x16, body)


def palette(time: float, entries: dict[int, tuple[int, int]], number: int = 0) -> bytes:
    """Entries map a color index to (luma, alpha)."""
    body = bytes((number, 0))
    for index, (luma, alpha) in entries.items():
        body += bytes((index, luma, 128, 128, alpha))
    return segment(time, 0x14, body)


def rle(rows: list[bytes]) -> bytes:
    out = bytearray()
    for row in rows:
        for color, group in itertools.groupby(row):
            left = len(list(group))
            while left:
                run = min(left, 0x3FFF)
                left -= run
                flags = 0x80 if color else 0
                out += b"\0"
                out += (
                    struct.pack(">H", run | 0x4000 | flags << 8)
                    if run > 63
                    else bytes((run | flags,))
                )
                out += bytes((color,)) if color else b""
        out += b"\0\0"
    return bytes(out)


def bitmap(time: float, rows: list[bytes], object_id: int = 0, fragments: int = 1) -> bytes:
    data = rle(rows)
    head = (len(data) + 4).to_bytes(3) + struct.pack(">HH", len(rows[0]), len(rows))
    step = -(-len(data) // fragments)
    out = b""
    for i in range(fragments):
        flags = (0x80 if i == 0 else 0) | (0x40 if i == fragments - 1 else 0)
        body = struct.pack(">HBB", object_id, 0, flags) + (head if i == 0 else b"")
        out += segment(time, 0x15, body + data[i * step : (i + 1) * step])
    return out


def end(time: float) -> bytes:
    return segment(time, 0x80)


def text_image(text: str, font: str = "Arial", size: float = 54, video_height: int = 1080) -> Image:
    """Draw text the way captions look after decoding: black on white."""
    lines = text.split("\n")
    line_height = round(size * 1.5)
    width, height = 1400, line_height * len(lines)
    gray = CGColorSpaceCreateDeviceGray()
    context = CGBitmapContextCreate(None, width, height, 8, width, gray, kCGImageAlphaNone)
    CGContextSetGrayFillColor(context, 1, 1)
    CGContextFillRect(context, CGRectMake(0, 0, width, height))
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(
        NSGraphicsContext.graphicsContextWithCGContext_flipped_(context, False)
    )
    attributes = {NSFontAttributeName: NSFont.fontWithName_size_(font, size)}
    for i, line in enumerate(reversed(lines)):
        drawn = NSAttributedString.alloc().initWithString_attributes_(line, attributes)
        drawn.drawAtPoint_(NSMakePoint(10, i * line_height + size * 0.2))
    NSGraphicsContext.restoreGraphicsState()
    pixels = CGDataProviderCopyData(CGImageGetDataProvider(CGBitmapContextCreateImage(context)))
    return Image(width, height, bytes(pixels), video_height)


def caption(start: float, stop: float, text: str) -> bytes:
    """A full caption with light text, shown from start to stop."""
    image = text_image(text)
    # Use 16 gray levels as the color index; index 0 is transparent.
    levels = bytes(15 - p // 16 for p in range(256))
    pixels = image.pixels.translate(levels)
    rows = [pixels[i : i + image.width] for i in range(0, len(pixels), image.width)]
    entries = {i: (235, i * 17) for i in range(16)}
    shown = composition(start, (0, 260, 900)) + palette(start, entries) + bitmap(start, rows)
    return shown + end(start) + composition(stop, state=0) + end(stop)
