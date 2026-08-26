# NDV test patterns

Reproducible still and motion references for diagnosing production video paths.
The checked-in `output/` tree is the distributable suite; it needs no generator
runtime and is intended to be installed verbatim on recording laptops.

The suite extends the ideas in
[`timvideos/test-patterns`](https://github.com/timvideos/test-patterns):

- PNGs at 1280×720, 1920×1080, and 3840×2160 include the original explicit
  1/2/4/8/16/32/64/128/256-pixel edge and line families, 1/4/16/32/64-pixel
  circles, 1/2/4/8-pixel checkers, plus geometry, crop/safe areas, colour bars,
  luma, gradients, fine detail, chroma, and cadence references.
- Eighteen six-second generated clips cover all three resolutions at exact 50
  fps and 60 fps in three deliberately separate families: A/V sync, native
  motion, and paired cadence.
- Two unchanged BBC R&D 720×576/25 H.264/AAC clips add professional 15-minute
  calibrated flash/beep sequences with event timing metadata (CC BY 3.0).
- `output/manifest.json` records media properties, provenance, file sizes, and
  SHA-256 checksums for downstream installers.

## Operator use

View PNGs at 100% with scaling disabled. In particular, alternating
`cadence-a.png` and `cadence-b.png` at the display refresh rate should make the
small labelled patch look neutral grey; persistent red/cyan flashes indicate a
cadence mismatch or a duplicated frame.

The edge images intentionally have a black field and an exact-width white
perimeter, matching the polarity of the upstream `edges.py`. Each generated
image has a compact inset identification plaque; it never covers the active
edge or corners and leaves large uninterrupted measurement regions. View PNGs
at 100%; image scaling defeats the exact-pixel tests.

Generated clips are grouped under `video/<resolution>/`. Play the clip matching
the display mode without frame-rate conversion:

- `av-sync-meter-*`: once per second the bouncing ball impacts, the indicator
  reaches the green zero tick on a fully labelled −12…+12 frame ruler, the
  probe square flashes for one frame, and a 1 kHz pulse lasts one frame. Read
  the indicated offset when the pulse is heard. Negative means picture behind
  sound; positive means picture ahead of sound.
- `motion-native-*`: every output frame is unique. Four objects move at exact
  1/2/4/8 pixels per frame, a ball crosses an occlusion fence, a parity patch
  alternates, and a long-exposure grid exposes skipped frames.
- `motion-paired-*`: every complete source frame is present exactly twice
  (25→50 or 30→60). Frame interpolation should be disabled; invented in-between
  positions, edge tearing around the fence, or unexpectedly smooth motion
  reveal interpolation or cadence processing.
- `third-party/bbc-rd/720x576/*.mp4`: unchanged BBC R&D broadcast engineering
  sequences contain calibrated flash/beep events. The adjacent timing JSON
  lists every event centre; use it with sensor-based measurement or the BBC
  `dvbcss-synctiming` tooling. Attribution and full licence text are included.

Validation decodes every clip. It checks exact frame count and cadence, proves
paired frames are pixel-identical, rejects duplicates in native-motion clips,
samples the flash frame and PCM pulse boundaries, and locates the decoded cyan
ruler indicator at −12, 0, and +12 frames. SHA-256 hashes then protect the files
distributed to laptops.

> Photosensitivity caution: the motion videos contain a small patch that
> alternates red and cyan. It is deliberately limited to a labelled area; stop
> playback if it causes discomfort.

## Regeneration

Only contributors need the generation environment. Digest-pinned,
multi-architecture Python and FFmpeg containers generate PNGs and videos, so
the checked byte stream does not depend on the host Python or zlib version.

```bash
make generate
make ci
```

`make ci` validates the checked-in bundle and regenerates it in a temporary
directory, requiring byte-for-byte equality. See `NOTICE` for provenance.
