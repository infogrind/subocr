"""Everything between the picture and the SRT file, without running the OCR."""

import pytest
from conftest import text_image

from subocr.errors import SubocrError
from subocr.languages import resolve
from subocr.notes import extract_notes, split_at_notes
from subocr.ocr import Fragment, clean, layout, looks_wrong
from subocr.srt import Cue, format_srt


def test_layout_orders_lines_and_columns():
    fragments = [
        Fragment("world", 50, 1, 11),
        Fragment("below", 0, 20, 30),
        Fragment("hello", 0, 0, 10),
    ]
    assert layout(fragments) == "hello world\nbelow"


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("-WeII--", "-Well--"),
        ("We||--", "Well--"),
        ("I'II go", "I'll go"),
        ("| am, | said", "I am, I said"),
        ("♪ / am ♪", "♪ I am ♪"),
        ("/ am", "I am"),
        ("World War II", "World War II"),
        ("yes / no", "yes / no"),
    ],
)
def test_clean(raw, fixed):
    assert clean(raw) == fixed


@pytest.mark.parametrize(
    "text", ["", "[door closes", "(sighs", 'I "care.', "Yes.\n- appreciate it."]
)
def test_looks_wrong(text):
    assert looks_wrong(text)


@pytest.mark.parametrize("text", ["[door closes]", "-Hi.\n-Hey.", "- Hi."])
def test_looks_right(text):
    assert not looks_wrong(text)


def test_notes_are_found_and_removed():
    image, notes = extract_notes(text_image("♪ La la ♪\nla ♪"))
    assert len(notes) == 3
    assert extract_notes(image) == (image, [])


def test_letters_are_not_notes():
    text = "ABCDEFGHIJKLMNOPQRSTUVWXYZ\nabcdefghijklmnopqrstuvwxyz\n0123456789 &?!$%#@[](){}/;:"
    for font in ("Arial", "Arial-ItalicMT", "Helvetica-Bold", "Verdana", "TimesNewRomanPSMT"):
        assert extract_notes(text_image(text, font))[1] == []


def test_split_only_at_notes_inside_a_line():
    for text, parts in [("♪ La ♪", 1), ("A ♪ b", 2), ("A ♪ b\nCdef ♪ g", 3), ("la\n♪ la", 1)]:
        assert len(split_at_notes(*extract_notes(text_image(text)))) == parts, text


def test_srt_format():
    cues = [Cue(1.5, 2.0004, "Hi"), Cue(3661.9996, 3663, "a\nb")]
    assert format_srt(cues) == (
        "1\n00:00:01,500 --> 00:00:02,000\nHi\n\n2\n01:01:02,000 --> 01:01:03,000\na\nb\n\n"
    )


def test_languages():
    supported = ["en-US", "de-DE", "zh-Hans", "zh-Hant"]
    assert resolve("eng", supported) == "en-US"
    assert resolve("ger", supported) == resolve("deu", supported) == "de-DE"
    assert resolve("zh-hant", supported) == "zh-Hant"
    assert resolve("de", supported) == "de-DE"
    with pytest.raises(SubocrError, match="no OCR support"):
        resolve("gre", supported)
