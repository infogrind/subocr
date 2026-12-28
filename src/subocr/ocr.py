"""Text recognition with Apple's Vision framework (macOS only)."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Import the names themselves: PyObjC resolves `Quartz.X` lazily on first use, and
# that lookup is not thread-safe, while recognize() is called from a thread pool.
from Quartz import (
    CGBitmapContextCreate,
    CGBitmapContextCreateImage,
    CGColorSpaceCreateDeviceGray,
    CGContextDrawImage,
    CGContextFillRect,
    CGContextSetGrayFillColor,
    CGContextSetInterpolationQuality,
    CGDataProviderCreateWithCFData,
    CGImageCreate,
    CGRectMake,
    kCGImageAlphaNone,
    kCGInterpolationHigh,
    kCGRenderingIntentDefault,
)
from Vision import (
    VNImageRequestHandler,
    VNRecognizeTextRequest,
    VNRequestTextRecognitionLevelAccurate,
)

from .errors import SubocrError
from .notes import extract_notes, split_at_notes
from .pgs import Image

# Vision misses text that touches the image border.
_PADDING = 30

# Text from a 1080p frame is larger than what Vision reads best: at full size it
# drops closing brackets and invents letters. 0.7 of that size fixed nearly all.
_IDEAL_VIDEO_HEIGHT = 756

# Results that look wrong are retried at other sizes, relative to the ideal one.
_RETRY_FACTORS = (1, 0.9, 1.15, 1.4)


@dataclass(frozen=True)
class Fragment:
    """A recognized piece of text, in pixels from the top left of the image."""

    text: str
    x: float
    top: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


def supported_languages() -> list[str]:
    request = _request()
    languages, error = request.supportedRecognitionLanguagesAndReturnError_(None)
    if languages is None:
        raise SubocrError(f"cannot list the OCR languages: {error}")
    return [str(language) for language in languages]


def recognize(image: Image, language: str) -> str:
    """Return the text in the image, one line per line of the caption."""
    image, notes = extract_notes(image)
    parts = split_at_notes(image, notes)
    ideal = min(_IDEAL_VIDEO_HEIGHT / image.video_height, 1) if image.video_height else 1

    first = None
    for factor in _RETRY_FACTORS:
        fragments = [Fragment("♪", note.left, note.top, note.bottom) for note in notes]
        for part in parts:
            fragments += _read(part, language, ideal * factor)
        text = clean(layout(fragments))
        if not looks_wrong(text):
            return text
        first = first or text
    return first or ""


def _read(image: Image, language: str, scale: float) -> list[Fragment]:
    width = round(image.width * scale) + 2 * _PADDING
    height = round(image.height * scale) + 2 * _PADDING
    request = _request()
    request.setRecognitionLanguages_([language])
    request.setUsesLanguageCorrection_(True)
    handler = VNImageRequestHandler.alloc().initWithCGImage_options_(
        _cgimage(image, scale, width, height), None
    )
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise SubocrError(f"text recognition failed: {error}")

    fragments = []
    for observation in request.results() or []:
        candidates = observation.topCandidates_(1)
        if candidates:
            # The box is 0..1 with y pointing up.
            box = observation.boundingBox()
            x = (box.origin.x * width - _PADDING) / scale
            bottom = ((1 - box.origin.y) * height - _PADDING) / scale
            top = bottom - box.size.height * height / scale
            fragments.append(Fragment(str(candidates[0].string()), x, top, bottom))
    return fragments


def layout(fragments: list[Fragment]) -> str:
    """Join fragments into lines, top to bottom and left to right."""
    lines: list[list[Fragment]] = []
    for fragment in sorted(fragments, key=lambda f: f.middle):
        if lines and any(f.top < fragment.middle < f.bottom for f in lines[-1]):
            lines[-1].append(fragment)
        else:
            lines.append([fragment])
    return "\n".join(" ".join(f.text for f in sorted(line, key=lambda f: f.x)) for line in lines)


def clean(text: str) -> str:
    """Fix mix-ups of I, l, | and /, which look alike, the last one in italics."""
    text = re.sub(r"(?<=[a-z'’])(?:[I|]{2,}|\|)", lambda match: "l" * len(match.group()), text)
    text = re.sub(r"^((?:♪ |-)?)/(?= )", r"\1I", text, flags=re.MULTILINE)
    return text.replace("|", "I")


def looks_wrong(text: str) -> bool:
    """Detect the typical signs of a dropped character (or of no result at all)."""
    return (
        not text
        or text.count("[") != text.count("]")
        or text.count('"') % 2 == 1  # may be a quote across captions, then nothing is lost
        or text.count("(") != text.count(")")
        or re.search(r"^- [a-z]", text, re.MULTILINE) is not None  # "-I am" without the I
    )


def _request():
    request = VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(VNRequestTextRecognitionLevelAccurate)
    return request


def _cgimage(image: Image, scale: float, width: int, height: int):
    """Scale the image and center it on a white canvas of the given size."""
    gray = CGColorSpaceCreateDeviceGray()
    source = CGImageCreate(
        image.width,
        image.height,
        8,
        8,
        image.width,
        gray,
        kCGImageAlphaNone,
        CGDataProviderCreateWithCFData(image.pixels),
        None,
        False,
        kCGRenderingIntentDefault,
    )
    context = CGBitmapContextCreate(None, width, height, 8, 0, gray, kCGImageAlphaNone)
    CGContextSetGrayFillColor(context, 1, 1)
    CGContextFillRect(context, CGRectMake(0, 0, width, height))
    CGContextSetInterpolationQuality(context, kCGInterpolationHigh)
    target = CGRectMake(_PADDING, _PADDING, width - 2 * _PADDING, height - 2 * _PADDING)
    CGContextDrawImage(context, target, source)
    return CGBitmapContextCreateImage(context)
