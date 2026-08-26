"""Small dependency-free raster primitives and NDV diagnostic stills."""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path

Color = tuple[int, int, int]

BLACK: Color = (0, 0, 0)
WHITE: Color = (255, 255, 255)
GREY: Color = (127, 127, 127)
RED: Color = (255, 0, 0)
GREEN: Color = (0, 255, 0)
BLUE: Color = (0, 0, 255)
CYAN: Color = (0, 255, 255)
MAGENTA: Color = (255, 0, 255)
YELLOW: Color = (255, 255, 0)


FONT = {
    " ": ("000",) * 5,
    "-": ("000", "000", "111", "000", "000"),
    ".": ("000", "000", "000", "000", "010"),
    "/": ("001", "001", "010", "100", "100"),
    "%": ("101", "001", "010", "100", "101"),
    ":": ("000", "010", "000", "010", "000"),
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "J": ("001", "001", "001", "101", "010"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("10001", "11011", "10101", "10001", "10001"),
    "N": ("1001", "1101", "1011", "1001", "1001"),
    "O": ("010", "101", "101", "101", "010"),
    "P": ("110", "101", "110", "100", "100"),
    "Q": ("010", "101", "101", "011", "001"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("10001", "10001", "10101", "11011", "10001"),
    "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"),
    "Z": ("111", "001", "010", "100", "111"),
}


class Raster:
    def __init__(self, width: int, height: int, color: Color = BLACK) -> None:
        self.width = width
        self.height = height
        self.data = bytearray(bytes(color) * width * height)

    def rect(self, x: int, y: int, width: int, height: int, color: Color) -> None:
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + width), min(self.height, y + height)
        if x0 >= x1 or y0 >= y1:
            return
        row = bytes(color) * (x1 - x0)
        for py in range(y0, y1):
            start = (py * self.width + x0) * 3
            self.data[start : start + len(row)] = row

    def border(self, inset: int, thickness: int, color: Color) -> None:
        self.rect(inset, inset, self.width - 2 * inset, thickness, color)
        self.rect(
            inset,
            self.height - inset - thickness,
            self.width - 2 * inset,
            thickness,
            color,
        )
        self.rect(inset, inset, thickness, self.height - 2 * inset, color)
        self.rect(
            self.width - inset - thickness,
            inset,
            thickness,
            self.height - 2 * inset,
            color,
        )

    def circle(
        self, cx: int, cy: int, radius: int, thickness: int, color: Color
    ) -> None:
        outer = radius * radius
        inner = max(0, radius - thickness) ** 2
        for dy in range(-radius, radius + 1):
            span_outer = int(max(0, outer - dy * dy) ** 0.5)
            span_inner = int(max(0, inner - dy * dy) ** 0.5) if dy * dy <= inner else -1
            self.rect(cx - span_outer, cy + dy, span_outer - span_inner, 1, color)
            self.rect(cx + span_inner + 1, cy + dy, span_outer - span_inner, 1, color)

    def text(
        self, x: int, y: int, value: str, scale: int, color: Color = WHITE
    ) -> None:
        cursor = x
        for character in value.upper():
            glyph = FONT.get(character, FONT[" "])
            glyph_width = len(glyph[0])
            for row, bits in enumerate(glyph):
                for column, bit in enumerate(bits):
                    if bit == "1":
                        self.rect(
                            cursor + column * scale,
                            y + row * scale,
                            scale,
                            scale,
                            color,
                        )
            cursor += (glyph_width + 1) * scale

    def gradient(self, y: int, height: int, channels: tuple[bool, bool, bool]) -> None:
        row = bytearray()
        for x in range(self.width):
            level = round(255 * x / max(1, self.width - 1))
            row.extend(level if enabled else 0 for enabled in channels)
        for py in range(max(0, y), min(self.height, y + height)):
            start = py * self.width * 3
            self.data[start : start + len(row)] = row

    def write_png(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = b"".join(
            b"\x00" + self.data[y * self.width * 3 : (y + 1) * self.width * 3]
            for y in range(self.height)
        )

        def chunk(kind: bytes, payload: bytes) -> bytes:
            return (
                struct.pack(">I", len(payload))
                + kind
                + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
            )

        encoded = b"\x89PNG\r\n\x1a\n"
        encoded += chunk(
            b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        )
        encoded += chunk(b"IDAT", zlib.compress(raw, level=9))
        encoded += chunk(b"IEND", b"")
        path.write_bytes(encoded)


def _text_width(value: str, scale: int) -> int:
    advances = [len(FONT.get(character, FONT[" "])[0]) + 1 for character in value.upper()]
    return max(0, sum(advances) * scale - scale)


def _label(image: Raster, name: str) -> None:
    scale = max(2, image.height // 360)
    value = f"NDV {name} {image.width}X{image.height}"
    x, y = image.width // 25, image.height // 25
    plaque_width = min(image.width - x * 2, _text_width(value, scale) + 4 * scale)
    plaque_height = 9 * scale
    image.rect(x, y, plaque_width, plaque_height, (20, 20, 20))
    image.rect(x, y, plaque_width, scale, WHITE)
    image.rect(x, y + plaque_height - scale, plaque_width, scale, WHITE)
    image.rect(x, y, scale, plaque_height, WHITE)
    image.rect(x + plaque_width - scale, y, scale, plaque_height, WHITE)
    image.text(x + 2 * scale, y + 2 * scale, value, scale)


def geometry(width: int, height: int) -> Raster:
    image = Raster(width, height, (24, 24, 24))
    thin = max(1, height // 720)
    for x in range(0, width, max(1, width // 16)):
        image.rect(x, 0, thin, height, (55, 55, 55))
    for y in range(0, height, max(1, height // 9)):
        image.rect(0, y, width, thin, (55, 55, 55))
    image.border(thin, 2 * thin, WHITE)
    image.border(round(min(width, height) * 0.05), 2 * thin, YELLOW)
    image.border(round(min(width, height) * 0.10), 2 * thin, GREEN)
    image.circle(width // 2, height // 2, round(height * 0.30), 2 * thin, WHITE)
    image.circle(width // 2, height // 2, round(height * 0.15), 2 * thin, CYAN)
    image.rect(width // 2 - thin, 0, 2 * thin, height, RED)
    image.rect(0, height // 2 - thin, width, 2 * thin, RED)
    marker = max(8, height // 36)
    for x, y in (
        (0, 0),
        (width - marker, 0),
        (0, height - marker),
        (width - marker, height - marker),
    ):
        image.rect(x, y, marker, marker, MAGENTA)
    _label(image, "GEOMETRY CROP SAFE AREA")
    return image


def color_bars(width: int, height: int) -> Raster:
    image = Raster(width, height)
    colors = (GREY, YELLOW, CYAN, GREEN, MAGENTA, RED, BLUE, BLACK)
    top = round(height * 0.68)
    for index, color in enumerate(colors):
        x0, x1 = index * width // len(colors), (index + 1) * width // len(colors)
        image.rect(x0, 0, x1 - x0, top, color)
    levels = (0, 16, 32, 64, 96, 128, 160, 192, 219, 235, 255)
    y = top
    for index, level in enumerate(levels):
        x0, x1 = index * width // len(levels), (index + 1) * width // len(levels)
        image.rect(x0, y, x1 - x0, height - y, (level, level, level))
    _label(image, "COLOUR BARS AND LEVELS")
    return image


def luma(width: int, height: int) -> Raster:
    image = Raster(width, height, (16, 16, 16))
    image.gradient(height // 5, height // 3, (True, True, True))
    levels = tuple(range(0, 256, 16)) + (255,)
    y = height * 3 // 5
    block_height = height // 5
    for index, level in enumerate(levels):
        x0, x1 = index * width // len(levels), (index + 1) * width // len(levels)
        image.rect(x0, y, x1 - x0, block_height, (level, level, level))
    near = (0, 1, 2, 4, 8, 16, 235, 239, 247, 251, 254, 255)
    y2 = height * 4 // 5
    for index, level in enumerate(near):
        x0, x1 = index * width // len(near), (index + 1) * width // len(near)
        image.rect(x0, y2, x1 - x0, height - y2, (level, level, level))
    _label(image, "LUMA RAMP STEPS NEAR BLACK WHITE")
    return image


def gradients(width: int, height: int) -> Raster:
    image = Raster(width, height)
    bands = (
        (True, True, True),
        (True, False, False),
        (False, True, False),
        (False, False, True),
    )
    band_height = height // len(bands)
    for index, channels in enumerate(bands):
        image.gradient(index * band_height, band_height, channels)
    _label(image, "GRADIENT BANDING RGB")
    return image


def detail(width: int, height: int) -> Raster:
    image = Raster(width, height, GREY)
    sizes = (1, 2, 4, 8, 16, 32)
    section_width = width // len(sizes)
    split = height // 2
    for index, size in enumerate(sizes):
        x0, x1 = index * section_width, (index + 1) * section_width
        image.rect(x0, 0, x1 - x0, height, BLACK)
        for x in range(x0, x1, size * 2):
            image.rect(x, 0, min(size, x1 - x), split, WHITE)
        for y in range(split, height, size * 2):
            image.rect(x0, y, x1 - x0, min(size, height - y), WHITE)
        image.text(
            x0 + max(2, height // 360),
            split - max(14, height // 30),
            f"{size}PX",
            max(2, height // 360),
            RED,
        )
    image.circle(
        width // 2, height // 2, min(width, height) // 4, max(1, height // 720), GREEN
    )
    _label(image, "DETAIL SCALING 1 2 4 8 16 32 PX")
    return image


def chroma(width: int, height: int) -> Raster:
    image = Raster(width, height)
    pairs = ((RED, GREEN), (BLUE, RED), (MAGENTA, GREEN), (CYAN, RED))
    widths = (1, 2, 4, 8)
    section_height = height // len(pairs)
    for row, (left, right) in enumerate(pairs):
        y0, y1 = row * section_height, (row + 1) * section_height
        section_width = width // len(widths)
        for column, stripe in enumerate(widths):
            x0, x1 = column * section_width, (column + 1) * section_width
            image.rect(x0, y0, x1 - x0, y1 - y0, left)
            for x in range(x0, x1, stripe * 2):
                image.rect(x, y0, min(stripe, x1 - x), y1 - y0, right)
            image.text(
                x0 + 4,
                y0 + max(12, height // 40),
                f"{stripe}PX",
                max(2, height // 360),
                WHITE,
            )
    _label(image, "CHROMA SUBSAMPLING COLOUR EDGES")
    return image


def cadence(width: int, height: int, odd: bool) -> Raster:
    image = Raster(width, height, GREY)
    patch_width, patch_height = width // 4, height // 4
    image.rect(
        (width - patch_width) // 2,
        (height - patch_height) // 2,
        patch_width,
        patch_height,
        CYAN if odd else RED,
    )
    state = "B CYAN" if odd else "A RED"
    state_scale = max(2, height // 240)
    image.text(
        (width - _text_width(state, state_scale)) // 2,
        height // 2 - 2 * state_scale,
        state,
        state_scale,
        BLACK,
    )
    image.border(max(1, height // 720), max(2, height // 360), WHITE)
    image.text(
        width // 12,
        height * 4 // 5,
        "ALTERNATE A B AT DISPLAY RATE PATCH SHOULD LOOK GREY",
        max(2, height // 360),
        BLACK,
    )
    _label(image, "CADENCE TEST CENTRAL PATCH ALTERNATES")
    return image


def border_pattern(width: int, height: int, thickness: int) -> Raster:
    """Render an exact-width active-picture edge reference."""
    # Match timvideos/test-patterns edges.py: a black field with a white edge.
    image = Raster(width, height, BLACK)
    image.border(0, thickness, WHITE)
    return image


def line_pattern(
    width: int,
    height: int,
    thickness: int,
    first: Color,
    second: Color,
    vertical: bool,
) -> Raster:
    """Render exact-width alternating lines without resolution scaling."""
    image = Raster(width, height, first)
    if vertical:
        row = bytearray()
        for x in range(width):
            row.extend(first if (x // thickness) % 2 == 0 else second)
        image.data = row * height
    else:
        first_row = bytes(first) * width
        second_row = bytes(second) * width
        image.data = bytearray(
            b"".join(
                first_row if (y // thickness) % 2 == 0 else second_row
                for y in range(height)
            )
        )
    return image


def checker_pattern(width: int, height: int, size: int) -> Raster:
    """Render an exact-pixel black/white checkerboard."""
    image = Raster(width, height)
    rows: list[bytes] = []
    for parity in (0, 1):
        row = bytearray()
        for x in range(width):
            row.extend(WHITE if ((x // size) + parity) % 2 == 0 else BLACK)
        rows.append(bytes(row))
    image.data = bytearray(b"".join(rows[(y // size) % 2] for y in range(height)))
    return image


def concentric_pattern(width: int, height: int, thickness: int) -> Raster:
    """Render concentric exact-width rings for scaling and focus checks."""
    image = Raster(width, height, BLACK)
    centre_x, centre_y = width // 2, height // 2
    spacing = max(8, thickness * 4)
    radius = spacing
    while radius < int((width * width + height * height) ** 0.5 / 2) + spacing:
        image.circle(centre_x, centre_y, radius, thickness, WHITE)
        radius += spacing
    return image


def annotate(image: Raster, label: str) -> Raster:
    """Add an identification plaque while leaving most diagnostic pixels intact."""
    scale = max(2, image.height // 360)
    plaque_height = 11 * scale
    plaque_width = min(image.width - 4 * scale, _text_width(label, scale) + 4 * scale)
    x = (image.width - plaque_width) // 2
    y = (image.height - plaque_height) // 2
    image.rect(x, y, plaque_width, plaque_height, BLACK)
    image.rect(x, y, plaque_width, scale, WHITE)
    image.rect(x, y + plaque_height - scale, plaque_width, scale, WHITE)
    image.rect(x, y, scale, plaque_height, WHITE)
    image.rect(x + plaque_width - scale, y, scale, plaque_height, WHITE)
    image.text(x + 2 * scale, y + 3 * scale, label, scale, WHITE)
    return image


def family_patterns(width: int, height: int) -> Iterator[tuple[str, str, Raster, str]]:
    """Return the explicit pixel-width families from the upstream suite."""
    widths = (1, 2, 4, 8, 16, 32, 64, 128, 256)
    for thickness in widths:
        yield (
            f"border-{thickness}px",
            f"exact {thickness}-pixel active-picture border",
            annotate(
                border_pattern(width, height, thickness),
                f"{width}X{height} {thickness}PX BORDER",
            ),
            "borders",
        )
    pairs = (
        ("black-white", BLACK, WHITE),
        ("red-green", RED, GREEN),
        ("blue-red", BLUE, RED),
    )
    for thickness in widths:
        for pair_name, first, second in pairs:
            for orientation, vertical in (("vertical", True), ("horizontal", False)):
                yield (
                    f"lines-{pair_name}-{orientation}-{thickness}px",
                    f"exact {thickness}-pixel {orientation} {pair_name} lines",
                    annotate(
                        line_pattern(width, height, thickness, first, second, vertical),
                        f"{width}X{height} {thickness}PX {pair_name} {orientation}",
                    ),
                    "lines",
                )
    for thickness in (1, 4, 16, 32, 64):
        yield (
            f"concentric-{thickness}px",
            f"concentric circles with exact {thickness}-pixel strokes",
            annotate(
                concentric_pattern(width, height, thickness),
                f"{width}X{height} {thickness}PX CIRCLES",
            ),
            "circles",
        )
    for size in (1, 2, 4, 8):
        yield (
            f"checkers-{size}px",
            f"exact {size}-pixel black/white checkerboard",
            annotate(
                checker_pattern(width, height, size),
                f"{width}X{height} {size}PX CHECKERS",
            ),
            "sources",
        )
    for name, description, renderer in PATTERNS:
        yield name, description, renderer(width, height), "diagnostic"


PATTERNS: tuple[tuple[str, str, Callable[[int, int], Raster]], ...] = (
    ("geometry", "geometry, crop markers, safe areas, aspect, and centring", geometry),
    ("color-bars", "RGB colour bars and full/video-range luma references", color_bars),
    ("luma-ramp", "continuous luma ramp, steps, near-black, and near-white", luma),
    (
        "gradient-banding",
        "continuous grayscale and RGB gradients for banding",
        gradients,
    ),
    ("detail-scaling", "native 1/2/4/8/16/32-pixel detail and circles", detail),
    ("chroma-subsampling", "fine complementary-colour edges for chroma loss", chroma),
    (
        "cadence-a",
        "even half of the complementary-colour cadence pair",
        lambda w, h: cadence(w, h, False),
    ),
    (
        "cadence-b",
        "odd half of the complementary-colour cadence pair",
        lambda w, h: cadence(w, h, True),
    ),
)
