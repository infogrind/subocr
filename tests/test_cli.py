import pytest

from subocr import cli, media
from subocr.errors import SubocrError
from subocr.media import Track


def track(index=2, codec=media.PGS_CODEC, language="eng", title=None, forced=False):
    return Track(index, codec, language, title, forced)


@pytest.fixture
def movie(tmp_path, monkeypatch):
    """A movie file with one PGS track, without needing ffmpeg."""
    monkeypatch.setattr(media, "subtitle_tracks", lambda path: [track()])
    path = tmp_path / "movie.mkv"
    path.touch()
    return path


def test_missing_input(tmp_path, capsys):
    assert cli.main([str(tmp_path / "nope.mkv")]) == 1
    assert "input file not found" in capsys.readouterr().err


def test_existing_output_is_kept(movie, capsys):
    movie.with_suffix(".srt").write_text("mine")
    assert cli.main([str(movie)]) == 1
    assert "--force" in capsys.readouterr().err
    assert movie.with_suffix(".srt").read_text() == "mine"


def test_missing_output_folder(movie, tmp_path, capsys):
    assert cli.main([str(movie), "-o", str(tmp_path / "no" / "x.srt")]) == 1
    assert "output folder not found" in capsys.readouterr().err


def test_empty_track(movie, monkeypatch, capsys):
    monkeypatch.setattr(media, "extract_pgs", lambda path, track: b"")
    assert cli.main([str(movie)]) == 1
    assert "no subtitles" in capsys.readouterr().err


def test_list(movie, capsys):
    assert cli.main([str(movie), "--list"]) == 0
    assert capsys.readouterr().out == "track 2: eng, hdmv_pgs_subtitle\n"


def test_missing_ffmpeg(tmp_path, monkeypatch, capsys):
    path = tmp_path / "movie.mkv"
    path.touch()
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cli.main([str(path)]) == 1
    assert "ffprobe not found" in capsys.readouterr().err


def test_select_track():
    text = track(3, codec="subrip")
    assert cli.select_track([track(2), text], None).index == 2
    assert cli.select_track([track(2), track(4)], 4).index == 4
    with pytest.raises(SubocrError, match="several subtitle tracks"):
        cli.select_track([track(2), track(4)], None)
    with pytest.raises(SubocrError, match="only PGS"):
        cli.select_track([track(2), text], 3)
    with pytest.raises(SubocrError, match="no PGS subtitle track"):
        cli.select_track([text], None)
    with pytest.raises(SubocrError, match="no subtitle track 9"):
        cli.select_track([track(2)], 9)
