from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from check import png_dimensions, validate
from patterns import (
    BLACK,
    PATTERNS,
    WHITE,
    Raster,
    border_pattern,
    cadence,
    family_patterns,
)


class PatternTests(unittest.TestCase):
    def test_png_writer_is_deterministic_rgb(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            first = Path(temporary) / "first.png"
            second = Path(temporary) / "second.png"
            image = Raster(32, 18, (12, 34, 56))
            image.rect(2, 3, 7, 5, (255, 255, 255))
            image.write_png(first)
            image.write_png(second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(png_dimensions(first), (32, 18))
            self.assertEqual(first.read_bytes()[24:29], b"\x08\x02\x00\x00\x00")

    def test_every_pattern_renders_at_small_test_size(self) -> None:
        for name, _description, renderer in PATTERNS:
            with self.subTest(name=name):
                image = renderer(320, 180)
                self.assertEqual((image.width, image.height), (320, 180))
                self.assertGreater(len(set(image.data)), 1)

    def test_validation_rejects_unsafe_manifest_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "manifest.json").write_text(
                json.dumps({"schema_version": 1, "assets": [{"path": "../escape"}]}),
                encoding="utf-8",
            )
            self.assertIn("unsafe or duplicate asset path: ../escape", validate(root))

    def test_border_width_and_polarity_match_upstream_edges(self) -> None:
        image = border_pattern(32, 18, 2)

        def pixel(x: int, y: int) -> tuple[int, int, int]:
            offset = (y * image.width + x) * 3
            return tuple(image.data[offset : offset + 3])  # type: ignore[return-value]

        self.assertEqual(pixel(0, 0), WHITE)
        self.assertEqual(pixel(1, 9), WHITE)
        self.assertEqual(pixel(2, 9), BLACK)
        self.assertEqual(pixel(16, 9), BLACK)

    def test_explicit_upstream_families_are_complete(self) -> None:
        patterns = list(family_patterns(64, 36))
        names = {name for name, _description, _image, _family in patterns}
        self.assertEqual(len(patterns), 80)
        for width in (1, 2, 4, 8, 16, 32, 64, 128, 256):
            self.assertIn(f"border-{width}px", names)
            self.assertIn(f"lines-black-white-vertical-{width}px", names)
            self.assertIn(f"lines-red-green-horizontal-{width}px", names)
            self.assertIn(f"lines-blue-red-vertical-{width}px", names)
        for width in (1, 4, 16, 32, 64):
            self.assertIn(f"concentric-{width}px", names)

    def test_checked_output_matrix_is_complete(self) -> None:
        root = Path(__file__).parents[1]
        manifest = json.loads((root / "output/manifest.json").read_text())
        paths = {item["path"] for item in manifest["assets"]}
        stills = {path for path in paths if path.startswith("stills/")}
        self.assertEqual(len(stills), 240)
        for resolution in ("1280x720", "1920x1080", "3840x2160"):
            self.assertEqual(
                len(
                    [
                        path
                        for path in stills
                        if path.startswith(f"stills/{resolution}/")
                    ]
                ),
                80,
            )
            for rate in (50, 60):
                for family in ("av-sync-meter", "motion-native", "motion-paired"):
                    self.assertIn(
                        f"video/{resolution}/{family}-{rate}fps.mkv",
                        paths,
                    )
        self.assertIn(
            "third-party/bbc-rd/720x576/bbc-rd-sync-sequence-a-720x576-25fps.mp4",
            paths,
        )
        self.assertIn(
            "third-party/bbc-rd/720x576/bbc-rd-sync-sequence-b-720x576-25fps.mp4",
            paths,
        )

    def test_cadence_pair_changes_only_inside_central_patch(self) -> None:
        for width, height in ((320, 180), (1280, 720)):
            first = cadence(width, height, False)
            second = cadence(width, height, True)
            patch_width, patch_height = width // 4, height // 4
            x0, y0 = (width - patch_width) // 2, (height - patch_height) // 2
            x1, y1 = x0 + patch_width, y0 + patch_height
            for y in range(height):
                for x in range(width):
                    if x0 <= x < x1 and y0 <= y < y1:
                        continue
                    offset = (y * width + x) * 3
                    self.assertEqual(
                        first.data[offset : offset + 3],
                        second.data[offset : offset + 3],
                    )


if __name__ == "__main__":
    unittest.main()
