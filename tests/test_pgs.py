import pytest
from conftest import bitmap, composition, end, palette, segment

from subocr.errors import SubocrError
from subocr.pgs import parse_pgs

WHITE = {1: (235, 255)}


def rows(image):
    return [image.pixels[i : i + image.width] for i in range(0, len(image.pixels), image.width)]


def show(time, picture, **options):
    return composition(time, (0, 0, 0)) + palette(time, WHITE) + bitmap(time, picture, **options)


def test_timing_and_inverted_colors():
    data = show(1.5, [b"\0\1\1"]) + end(1.5) + composition(3, state=0) + end(3)
    (caption,) = parse_pgs(data)
    assert (caption.start, caption.end) == (1.5, 3)
    assert rows(caption.image) == [b"\xff\0\0"]
    assert caption.image.video_height == 1080


def test_dark_outline_disappears():
    data = composition(0, (0, 0, 0)) + palette(0, {1: (235, 255), 2: (16, 255)})
    (caption,) = parse_pgs(data + bitmap(0, [b"\2\1\2"]) + end(0))
    assert rows(caption.image) == [b"\xff\0\xff"]


@pytest.mark.parametrize("length", [1, 63, 64, 300])
@pytest.mark.parametrize("color", [0, 1])
def test_run_lengths(length, color):
    row = b"\1" + bytes((color,)) * length + b"\1"
    (caption,) = parse_pgs(show(0, [row, row]) + end(0))
    assert rows(caption.image) == [row.translate(bytes((255, 0)) + bytes(254))] * 2


def test_object_split_into_fragments():
    picture = [b"\0\1" * 20, b"\1\0" * 20]
    whole = parse_pgs(show(0, picture) + end(0))
    assert parse_pgs(show(0, picture, fragments=3) + end(0)) == whole


def test_direct_replacement_ends_the_previous_caption():
    data = show(1, [b"\1"]) + end(1) + show(2, [b"\1\1"]) + end(2) + composition(3) + end(3)
    assert [(c.start, c.end) for c in parse_pgs(data)] == [(1, 2), (2, 3)]


def test_repeated_picture_is_one_caption():
    refresh = composition(2, (0, 0, 0), state=0x40) + end(2)
    data = show(1, [b"\1"]) + end(1) + refresh + composition(3) + end(3)
    assert [(c.start, c.end) for c in parse_pgs(data)] == [(1, 3)]


def test_two_objects_are_placed_relative_to_each_other():
    data = composition(0, (0, 100, 50), (1, 101, 52)) + palette(0, WHITE)
    data += bitmap(0, [b"\1"]) + bitmap(0, [b"\1"], object_id=1) + end(0)
    (caption,) = parse_pgs(data)
    assert rows(caption.image) == [b"\0\xff", b"\xff\xff", b"\xff\0"]


def test_crop():
    data = composition(0, (0, 0, 0, (1, 1, 2, 1))) + palette(0, WHITE)
    (caption,) = parse_pgs(data + bitmap(0, [b"\1\1\1", b"\0\1\0"]) + end(0))
    assert rows(caption.image) == [b"\0\xff"]


def test_never_cleared_caption_still_ends():
    (caption,) = parse_pgs(show(10, [b"\1"]) + end(10))
    assert caption.end > caption.start


def test_transparent_picture_is_ignored():
    assert parse_pgs(show(0, [b"\0\0"]) + end(0)) == []


@pytest.mark.parametrize("data", [b"garbage and more", segment(0, 0x16, bytes(11))[:-3], b"PG"])
def test_invalid_data(data):
    with pytest.raises(SubocrError):
        parse_pgs(data)
