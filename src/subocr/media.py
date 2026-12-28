"""List and extract subtitle tracks with ffprobe and ffmpeg."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import SubocrError

PGS_CODEC = "hdmv_pgs_subtitle"


@dataclass(frozen=True)
class Track:
    index: int  # stream index in the file, as shown by ffprobe
    codec: str
    language: str | None
    title: str | None
    forced: bool

    def __str__(self) -> str:
        parts = [f"track {self.index}: {self.language or 'unknown language'}", self.codec]
        if self.title:
            parts.append(f'"{self.title}"')
        if self.forced:
            parts.append("forced")
        return ", ".join(parts)


def subtitle_tracks(path: Path) -> list[Track]:
    output = _run(
        ["ffprobe", "-v", "error", "-select_streams", "s", "-show_streams", "-of", "json"]
        + [f"file:{path}"]
    )
    tracks = []
    for stream in json.loads(output).get("streams", []):
        tags = stream.get("tags", {})
        language = tags.get("language")
        tracks.append(
            Track(
                index=stream["index"],
                codec=stream.get("codec_name", "unknown"),
                language=None if language == "und" else language,
                title=tags.get("title"),
                forced=bool(stream.get("disposition", {}).get("forced")),
            )
        )
    return tracks


def extract_pgs(path: Path, track: Track) -> bytes:
    """Return the track as a raw `.sup` stream, timed from the start of the movie."""
    if path.suffix.lower() == ".sup":
        # ffmpeg would take the first caption for the start and shift everything.
        try:
            return path.read_bytes()
        except OSError as e:
            raise SubocrError(f"cannot read {path}: {e.strerror}") from None
    return _run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", f"file:{path}"]
        + ["-map", f"0:{track.index}", "-c", "copy", "-f", "sup", "-"]
    )


def _run(command: list[str]) -> bytes:
    try:
        result = subprocess.run(command, capture_output=True, check=False)
    except FileNotFoundError:
        raise SubocrError(
            f"{command[0]} not found (install it with: brew install ffmpeg)"
        ) from None
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip()
        raise SubocrError(f"{command[0]} failed: {message}")
    return result.stdout
