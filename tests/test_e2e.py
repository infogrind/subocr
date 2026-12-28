"""The whole pipeline, with real ffmpeg and real OCR, on a generated movie."""

import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import caption

from subocr import cli

GOLDEN = Path(__file__).parent / "testdata" / "movie.srt"


pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


@pytest.fixture
def sup(tmp_path):
    path = tmp_path / "in.sup"
    path.write_bytes(
        caption(1, 2.5, "Where did you put the keys?")
        + caption(3, 5, "-I left them in the kitchen.\n-[sighs] Not again.")
        + caption(5, 7.25, "[choir] ♪ The river runs to the sea ♪")
        + caption(3600, 3602, "[indistinct chatter]")
    )
    return path


def test_movie_to_srt(sup, tmp_path):
    movie = tmp_path / "A: movie.mkv"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-copyts", "-f", "lavfi", "-t", "1", "-i", "anullsrc"]
        + ["-i", sup, "-map", "0", "-map", "1", "-c:s", "copy"]
        + ["-metadata:s:s:0", "language=eng", f"file:{movie}"],
        check=True,
    )

    assert cli.main([str(movie)]) == 0

    assert movie.with_suffix(".srt").read_text(encoding="utf-8") == GOLDEN.read_text("utf-8")


def test_sup_file_keeps_its_timing(sup):
    assert cli.main([str(sup)]) == 0
    assert sup.with_suffix(".srt").read_text(encoding="utf-8") == GOLDEN.read_text("utf-8")
