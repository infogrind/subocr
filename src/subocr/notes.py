"""Find music notes in a caption by their shape.

Vision has no idea what a ♪ is and returns `&`, `s`, `J` or nothing, so the
notes are located in the bitmap and removed from it before the OCR runs.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

from .pgs import Image

_INK = 128  # pixels darker than this belong to a glyph
_MIN_HEIGHT = 12


@dataclass(frozen=True)
class Box:
    """Pixel coordinates from the top left; right and bottom are exclusive."""

    left: int
    top: int
    right: int
    bottom: int
    line_top: int  # of the whole line of text it is in
    line_bottom: int


def extract_notes(image: Image) -> tuple[Image, list[Box]]:
    """Return the image with all ♪ painted over, and where they were."""
    notes = [box for box in _glyphs(image) if _is_note(image, box)]
    if not notes:
        return image, []
    pixels = bytearray(image.pixels)
    for box in notes:
        # One pixel more on each side for the antialiased edge.
        left, right = max(box.left - 1, 0), min(box.right + 1, image.width)
        for y in range(max(box.top - 1, 0), min(box.bottom + 1, image.height)):
            offset = y * image.width
            pixels[offset + left : offset + right] = b"\xff" * (right - left)
    return replace(image, pixels=bytes(pixels)), notes


def split_at_notes(image: Image, notes: list[Box]) -> list[Image]:
    """Separate the text on either side of a note within a line.

    With the note gone, the OCR would join both sides to one text, and there
    would be no telling where the note belongs.
    """
    parts = [image]
    for note in notes:
        parts = [half for part in parts for half in _split(part, note)]
    return parts


def _split(image: Image, note: Box) -> list[Image]:
    before, after = bytearray(image.pixels), bytearray(b"\xff" * len(image.pixels))
    text_on_left = False
    for y in range(note.line_top, note.line_bottom):
        start, middle, end = (y * image.width + x for x in (0, note.right, image.width))
        after[middle:end] = before[middle:end]
        before[middle:end] = b"\xff" * (end - middle)
        text_on_left = text_on_left or min(before[start:middle]) < _INK
    if text_on_left and min(after) < _INK:
        return [replace(image, pixels=bytes(before)), replace(image, pixels=bytes(after))]
    return [image]


def _glyphs(image: Image) -> Iterator[Box]:
    """Yield the shapes that have blank space around them, line by line."""
    width, pixels = image.width, image.pixels
    rows = [min(pixels[y * width : (y + 1) * width]) < _INK for y in range(image.height)]
    for top, bottom in _runs(rows):
        band = pixels[top * width : bottom * width]
        for left, right in _runs([min(band[x::width]) < _INK for x in range(width)]):
            inked = [min(band[i + left : i + right]) < _INK for i in range(0, len(band), width)]
            first = inked.index(True)
            last = len(inked) - inked[::-1].index(True)
            yield Box(left, top + first, right, top + last, top, bottom)


def _runs(flags: list[bool]) -> Iterator[tuple[int, int]]:
    start = None
    for i, flag in enumerate([*flags, False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            yield start, i
            start = None


def _is_note(image: Image, box: Box) -> bool:
    """An eighth note: solid head at the bottom left, a stem, a flag at the top right."""
    width, height = box.right - box.left, box.bottom - box.top
    if height < _MIN_HEIGHT or not 0.35 <= width / height <= 0.95:
        return False

    def ink(x0: float, y0: float, x1: float, y1: float) -> float:
        """How much of a region is filled, given as fractions of the box."""
        left, right = box.left + round(x0 * width), box.left + round(x1 * width)
        top, bottom = box.top + round(y0 * height), box.top + round(y1 * height)
        rows = (
            image.pixels[y * image.width + left : y * image.width + right]
            for y in range(top, bottom)
        )
        return sum(p < _INK for row in rows for p in row) / max((right - left) * (bottom - top), 1)

    rows = (y * image.width for y in range(box.top, box.bottom))
    return (
        all(min(image.pixels[row + box.left : row + box.right]) < _INK for row in rows)  # not ;
        and ink(0.10, 0.78, 0.45, 0.94) > 0.8  # head, not hollow as in d or J
        and ink(0.0, 0.0, 0.3, 0.6) < 0.03  # nothing above the head
        and ink(0.75, 0.75, 1.0, 1.0) < 0.03  # nothing right of the head
        and ink(0.7, 0.05, 1.0, 0.5) > 0.15  # flag
    )
