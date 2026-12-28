# subocr

Movies ripped from Blu-ray often carry their subtitles as pictures (PGS) rather
than text. `subocr` reads such a track from a movie file and converts it to an
SRT text file, using the OCR built into macOS. Everything runs locally.

## Installation

With [Homebrew](https://brew.sh), on macOS:

```sh
brew install infogrind/tap/subocr
```

This also installs `ffmpeg`. Alternatively, with
[uv](https://docs.astral.sh/uv/):

```sh
brew install ffmpeg
uv tool install git+https://github.com/infogrind/subocr
```

## Usage

```sh
subocr movie.mkv                 # writes movie.srt
subocr movie.mkv --list          # show the subtitle tracks
subocr movie.mkv -t 4 -l de      # choose the track and the language
subocr movie.mkv -o other.srt    # choose the output file
```

- With several PGS tracks, pick one with `--track`.
- The language defaults to the one the track is tagged with, or English if it
  has no tag.
- An existing SRT file is only overwritten with `--force`.
- A `.sup` file works as input, too.

A 45-minute episode with about 700 subtitles takes around 25 seconds on an Apple
silicon Mac.

## How it works

1. `ffmpeg` extracts the subtitle track, and a small PGS decoder turns it into
   bitmaps with their timing.
1. Music notes (♪), which the OCR can't read, are located by their shape and put
   back into the text afterwards.
1. Apple's Vision framework recognizes the text. Results that look wrong, such as
   an unclosed bracket, are retried at another size.

## Limitations

- Only PGS subtitles are supported, not VobSub (DVD) or DVB.
- Italics and screen positions are not carried over.
- OCR is not perfect: expect the odd misread letter.
- So far it has mostly been tested with English subtitles.

## Development

```sh
uv run pytest
uv run ruff check .
uv run ty check
```

The tests generate their own subtitle streams, so no movie is needed.

## License

[MIT](LICENSE)
