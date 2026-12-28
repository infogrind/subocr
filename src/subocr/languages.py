"""Map the language tags of movie files to the identifiers Vision uses."""

from __future__ import annotations

from .errors import SubocrError

DEFAULT = "en-US"

# Movie files use three-letter codes, some of them in two variants.
_TWO_LETTER = {
    "ara": "ar", "ces": "cs", "chi": "zh", "cze": "cs", "dan": "da", "deu": "de", "dut": "nl",
    "eng": "en", "fin": "fi", "fra": "fr", "fre": "fr", "ger": "de", "hin": "hi", "ind": "id",
    "ita": "it", "jpn": "ja", "kor": "ko", "mar": "mr", "may": "ms", "msa": "ms", "nld": "nl",
    "nno": "nn", "nob": "nb", "nor": "no", "pol": "pl", "por": "pt", "ron": "ro", "rum": "ro",
    "rus": "ru", "spa": "es", "swe": "sv", "tha": "th", "tur": "tr", "ukr": "uk", "vie": "vi",
    "zho": "zh",
}  # fmt: skip


def resolve(code: str, supported: list[str]) -> str:
    """Accept `eng`, `en` or `en-US` and return the matching Vision identifier."""
    for language in supported:
        if language.lower() == code.lower():
            return language
    primary = code.lower().replace("_", "-").split("-")[0]
    primary = _TWO_LETTER.get(primary, primary)
    for language in supported:
        if language.split("-")[0] == primary:
            return language
    raise SubocrError(
        f"no OCR support for language '{code}' (choose one with --language: {', '.join(supported)})"
    )
