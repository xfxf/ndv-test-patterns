#!/usr/bin/env python3
"""Validate media integrity and optionally prove clean regeneration."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from generate import FFMPEG_IMAGE, generate

MAX_BUNDLE_BYTES = 384 * 1024 * 1024


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    if len(data) != 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"not a PNG with an IHDR: {path}")
    return struct.unpack(">II", data[16:24])


def probe(path: Path) -> dict[str, Any]:
    command = [
        "docker",
        "run",
        "--rm",
        "--entrypoint",
        "/usr/local/bin/ffprobe",
        "-v",
        f"{path.parent.resolve()}:/work:ro",
        FFMPEG_IMAGE,
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        f"/work/{path.name}",
    ]
    completed = subprocess.run(command, check=True, text=True, capture_output=True)
    return json.loads(completed.stdout)


def ffmpeg_bytes(path: Path, arguments: list[str]) -> bytes:
    command = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{path.parent.resolve()}:/work:ro",
        FFMPEG_IMAGE,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        f"/work/{path.name}",
        *arguments,
    ]
    return subprocess.run(command, check=True, capture_output=True).stdout


def frame_hashes(path: Path) -> list[str]:
    output = ffmpeg_bytes(path, ["-map", "0:v:0", "-f", "framemd5", "pipe:1"])
    return [
        line.rsplit(",", 1)[-1].strip()
        for line in output.decode("ascii").splitlines()
        if line and not line.startswith("#")
    ]


def validate_cadence(path: Path, item: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    hashes = frame_hashes(path)
    expected_frames = int(item["duration_seconds"]) * int(
        str(item["frame_rate"]).split("/", 1)[0]
    )
    if len(hashes) != expected_frames:
        return [f"decoded frame count mismatch: {item['path']}: {len(hashes)}"]
    if item.get("family") == "motion-paired":
        if any(
            hashes[index] != hashes[index + 1] for index in range(0, len(hashes), 2)
        ):
            errors.append(f"paired frames are not identical: {item['path']}")
        if any(
            hashes[index] == hashes[index + 2] for index in range(0, len(hashes) - 2, 2)
        ):
            errors.append(f"adjacent source-frame pairs are not unique: {item['path']}")
    elif item.get("family") == "motion-native" and len(set(hashes)) != len(hashes):
        errors.append(f"native motion contains duplicate frames: {item['path']}")
    return errors


def validate_sync_events(path: Path, item: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    probe_spec = item["sync_probe"]
    x, y = probe_spec["x"], probe_spec["y"]
    pixels = ffmpeg_bytes(
        path,
        [
            "-map",
            "0:v:0",
            "-vf",
            f"crop=2:2:{x}:{y},format=gray",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
    )
    event_frames = set(probe_spec["event_frames"])
    for frame in range(len(pixels) // 4):
        value = pixels[frame * 4]
        expected_on = frame in event_frames
        if expected_on != (value > 180):
            errors.append(
                f"flash probe mismatch: {item['path']}: frame {frame}, value {value}"
            )
            break

    raw_audio = ffmpeg_bytes(
        path,
        ["-map", "0:a:0", "-ac", "1", "-ar", "48000", "-f", "s16le", "pipe:1"],
    )
    samples = array.array("h")
    samples.frombytes(raw_audio)
    pulse_length = int(probe_spec["audio_event_samples_per_pulse"])
    for start in probe_spec["audio_event_samples"]:
        pulse = samples[start : start + pulse_length]
        before = samples[max(0, start - pulse_length) : start]
        after = samples[start + pulse_length : start + 2 * pulse_length]
        if not pulse or max(abs(value) for value in pulse) < 10_000:
            errors.append(f"audio pulse missing: {item['path']}: sample {start}")
        if any(abs(value) > 8 for value in before) or any(
            abs(value) > 8 for value in after
        ):
            errors.append(
                f"audio pulse exceeds one-frame window: {item['path']}: sample {start}"
            )

    rate = int(str(item["frame_rate"]).split("/", 1)[0])
    selected = (rate - 12, rate, rate + 12)
    expression = "+".join(f"eq(n\\,{frame})" for frame in selected)
    ruler_spec = item["ruler_probe"]
    width, height = ruler_spec["width"], ruler_spec["height"]
    ruler = ffmpeg_bytes(
        path,
        [
            "-map",
            "0:v:0",
            "-vf",
            f"select='{expression}',crop={width}:{height}:{ruler_spec['x']}:{ruler_spec['y']},format=rgb24",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
    )
    frame_bytes = width * height * 3
    if len(ruler) != frame_bytes * 3:
        errors.append(f"ruler probe frame count mismatch: {item['path']}")
    else:
        for index, offset in enumerate((-12, 0, 12)):
            frame = ruler[index * frame_bytes : (index + 1) * frame_bytes]
            cyan_x = []
            for pixel in range(0, len(frame), 3):
                red, green, blue = frame[pixel : pixel + 3]
                if red < 100 and green > 130 and blue > 130:
                    cyan_x.append((pixel // 3) % width)
            expected_left = (
                ruler_spec["marker_left_at_zero"]
                + ruler_spec["pixels_per_frame"] * offset
            )
            if not cyan_x or not any(
                expected_left - 3 <= position <= expected_left + 48
                for position in cyan_x
            ):
                errors.append(
                    f"ruler indicator mismatch: {item['path']}: {offset:+d} frames"
                )
    return errors


def validate_bbc_sync_events(path: Path, item: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    try:
        timing_path = root / str(item["timing_metadata_path"])
        timing = json.loads(timing_path.read_text(encoding="utf-8"))
        expected = [float(value) for value in timing["eventCentreTimes"]]
        fps = int(timing["fps"])
        probe_spec = item["sync_probe"]
    except (KeyError, OSError, TypeError, ValueError) as exc:
        return [f"BBC timing metadata is invalid: {item['path']}: {exc}"]
    pixels = ffmpeg_bytes(
        path,
        [
            "-map",
            "0:v:0",
            "-vf",
            f"crop=2:2:{probe_spec['x']}:{probe_spec['y']},format=gray",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
    )
    on_frames = [frame for frame in range(len(pixels) // 4) if pixels[frame * 4] > 180]
    runs: list[tuple[int, int]] = []
    for frame in on_frames:
        if not runs or frame != runs[-1][1] + 1:
            runs.append((frame, frame))
        else:
            runs[-1] = (runs[-1][0], frame)
    observed = [(start + end + 1) / (2 * fps) for start, end in runs]
    if len(observed) != len(expected):
        return [
            (
                f"BBC flash event count mismatch: {item['path']}: "
                f"{len(observed)} decoded, {len(expected)} declared"
            )
        ]
    for index, ((start, end), actual, declared) in enumerate(
        zip(runs, observed, expected, strict=True)
    ):
        if end - start + 1 != 3:
            errors.append(f"BBC flash duration mismatch: {item['path']}: event {index}")
            break
        if abs(actual - declared) > 0.001:
            errors.append(
                f"BBC flash timing mismatch: {item['path']}: event {index}: "
                f"{actual:.3f} != {declared:.3f}"
            )
            break
    return errors


def validate(root: Path) -> list[str]:
    errors: list[str] = []
    manifest_path = root / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read manifest: {exc}"]
    if manifest.get("schema_version") != 1:
        errors.append("manifest schema_version must be 1")
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        return [*errors, "manifest assets must be a list"]
    declared: set[str] = set()
    total = 0
    for item in assets:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            errors.append("manifest contains an invalid asset entry")
            continue
        relative = item["path"]
        candidate = Path(relative)
        if candidate.is_absolute() or ".." in candidate.parts or relative in declared:
            errors.append(f"unsafe or duplicate asset path: {relative}")
            continue
        declared.add(relative)
        path = root / candidate
        if not path.is_file() or path.is_symlink():
            errors.append(f"missing or unsafe asset: {relative}")
            continue
        size = path.stat().st_size
        total += size
        if size != item.get("bytes"):
            errors.append(f"size mismatch: {relative}")
        if sha256(path) != item.get("sha256"):
            errors.append(f"checksum mismatch: {relative}")
        if item.get("kind") == "still":
            try:
                dimensions = png_dimensions(path)
            except ValueError as exc:
                errors.append(str(exc))
            else:
                if dimensions != (item.get("width"), item.get("height")):
                    errors.append(f"PNG dimensions mismatch: {relative}")
        elif item.get("kind") == "video":
            try:
                metadata = probe(path)
                streams = metadata["streams"]
                video = next(
                    stream for stream in streams if stream["codec_type"] == "video"
                )
                audio = next(
                    (stream for stream in streams if stream["codec_type"] == "audio"),
                    None,
                )
                duration = float(metadata["format"]["duration"])
            except (
                KeyError,
                StopIteration,
                TypeError,
                ValueError,
                subprocess.SubprocessError,
            ) as exc:
                errors.append(f"cannot probe {relative}: {exc}")
                continue
            expected_video = (
                item.get("video_codec"),
                item.get("width"),
                item.get("height"),
                item.get("frame_rate"),
            )
            actual_video = (
                video.get("codec_name"),
                video.get("width"),
                video.get("height"),
                video.get("avg_frame_rate"),
            )
            if actual_video != expected_video:
                errors.append(
                    f"video properties mismatch: {relative}: {actual_video!r}"
                )
            if item.get("audio_codec") is None:
                if audio is not None:
                    errors.append(f"unexpected audio stream: {relative}")
            elif audio is None:
                errors.append(f"missing audio stream: {relative}")
            else:
                expected_audio = (
                    item.get("audio_codec"),
                    str(item.get("audio_sample_rate")),
                    item.get("audio_channels"),
                )
                actual_audio = (
                    audio.get("codec_name"),
                    audio.get("sample_rate"),
                    audio.get("channels"),
                )
                if actual_audio != expected_audio:
                    errors.append(
                        f"audio properties mismatch: {relative}: {actual_audio!r}"
                    )
            if abs(duration - float(item["duration_seconds"])) > 0.001:
                errors.append(f"duration mismatch: {relative}: {duration}")
            try:
                if item.get("family") in {"motion-native", "motion-paired"}:
                    errors.extend(validate_cadence(path, item))
                if item.get("family") == "av-sync-meter":
                    errors.extend(validate_sync_events(path, item))
                elif item.get("family") == "third-party-broadcast-sync":
                    errors.extend(validate_bbc_sync_events(path, item, root))
            except (KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
                errors.append(
                    f"cannot validate decoded semantics for {relative}: {exc}"
                )
        elif item.get("kind") not in {"document", "metadata"}:
            errors.append(f"unknown asset kind: {relative}")
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path != manifest_path and path.name != ".DS_Store"
    }
    for relative in sorted(actual ^ declared):
        errors.append(f"undeclared or absent output: {relative}")
    if total > MAX_BUNDLE_BYTES:
        errors.append(f"bundle is {total} bytes; maximum is {MAX_BUNDLE_BYTES}")
    return errors


def compare(expected: Path, actual: Path) -> list[str]:
    expected_files = {
        path.relative_to(expected)
        for path in expected.rglob("*")
        if path.is_file() and path.name != ".DS_Store"
    }
    actual_files = {
        path.relative_to(actual)
        for path in actual.rglob("*")
        if path.is_file() and path.name != ".DS_Store"
    }
    errors = [
        f"regeneration path mismatch: {path}"
        for path in sorted(expected_files ^ actual_files)
    ]
    for relative in sorted(expected_files & actual_files):
        if sha256(expected / relative) != sha256(actual / relative):
            errors.append(f"regeneration differs: {relative}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--regenerate", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    errors = validate(root)
    if args.regenerate and not errors:
        with tempfile.TemporaryDirectory(prefix="ndv-patterns-") as temporary:
            regenerated = Path(temporary) / "output"
            generate(regenerated)
            errors.extend(validate(regenerated))
            errors.extend(compare(root, regenerated))
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: {len(tuple(root.rglob('*')))} generated suite entries are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
