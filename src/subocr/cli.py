"""Command line interface."""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import languages, media, ocr
from .errors import SubocrError
from .media import Track
from .pgs import Caption, parse_pgs
from .srt import Cue, format_srt

# Vision does the work outside the GIL; more threads than this gain nothing.
_THREADS = 6


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subocr",
        description="Convert the image-based (PGS) subtitles of a movie to an SRT file with OCR.",
    )
    parser.add_argument("input_path", metavar="MOVIE", type=Path, help="movie or .sup file")
    parser.add_argument(
        "-o", "--output", type=Path, help="SRT file to write (default: next to the movie)"
    )
    parser.add_argument(
        "-t", "--track", type=int, help="subtitle track to use, if there are several (see --list)"
    )
    parser.add_argument(
        "-l", "--language", help="language of the text, e.g. en or deu (default: the track's)"
    )
    parser.add_argument("--list", action="store_true", help="list the subtitle tracks and exit")
    parser.add_argument("-f", "--force", action="store_true", help="overwrite an existing SRT file")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.list:
            return _list(args.input_path)
        return _run(args.input_path, args.output, args.track, args.language, args.force)
    except SubocrError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _list(input_path: Path) -> int:
    for track in _tracks(input_path):
        print(track)
    return 0


def _run(
    input_path: Path, output_path: Path | None, index: int | None, language: str | None, force: bool
) -> int:
    track = select_track(_tracks(input_path), index)
    if output_path is None:
        output_path = input_path.with_suffix(".srt")
    if output_path.exists() and not force:
        raise SubocrError(f"output file already exists: {output_path} (use --force to overwrite)")
    if not output_path.parent.is_dir():
        raise SubocrError(f"output folder not found: {output_path.parent}")

    if language is None and track.language is None:
        _log(f"The track has no language tag, assuming {languages.DEFAULT} (see --language).")
    code = language or track.language or languages.DEFAULT
    language = languages.resolve(code, ocr.supported_languages())

    _log(f"Reading {track}")
    captions = parse_pgs(media.extract_pgs(input_path, track))
    if not captions:
        raise SubocrError("the track contains no subtitles")
    texts = _recognize_all(captions, language)

    cues = []
    for caption, text in zip(captions, texts, strict=True):
        if text:
            cues.append(Cue(caption.start, caption.end, text))
        else:
            _log(f"Warning: no text recognized at {caption.start:.1f}s, skipped")
    try:
        output_path.write_text(format_srt(cues), encoding="utf-8")
    except OSError as e:
        raise SubocrError(f"cannot write {output_path}: {e.strerror}") from None
    print(f"Wrote {len(cues)} subtitles to {output_path}")
    return 0


def _tracks(input_path: Path) -> list[Track]:
    if not input_path.is_file():
        raise SubocrError(f"input file not found: {input_path}")
    return media.subtitle_tracks(input_path)


def select_track(tracks: list[Track], index: int | None) -> Track:
    """Pick the requested track, or the only one that needs OCR."""
    listing = "".join(f"\n  {track}" for track in tracks)
    if index is not None:
        for track in tracks:
            if track.index == index:
                if track.codec != media.PGS_CODEC:
                    raise SubocrError(f"only PGS subtitles are supported, not {track}")
                return track
        raise SubocrError(f"there is no subtitle track {index}; found:{listing or ' none'}")

    usable = [track for track in tracks if track.codec == media.PGS_CODEC]
    if not usable:
        raise SubocrError(f"no PGS subtitle track; found:{listing or ' none'}")
    if len(usable) > 1:
        raise SubocrError(f"several subtitle tracks, choose one with --track:{listing}")
    return usable[0]


def _recognize_all(captions: list[Caption], language: str) -> list[str]:
    texts = []
    with ThreadPoolExecutor(_THREADS) as pool:
        for text in pool.map(lambda caption: ocr.recognize(caption.image, language), captions):
            texts.append(text)
            if sys.stderr.isatty():
                end = "\n" if len(texts) == len(captions) else ""
                print(f"\rRecognizing {len(texts)}/{len(captions)}", end=end, file=sys.stderr)
    return texts


def _log(message: str) -> None:
    print(message, file=sys.stderr)
