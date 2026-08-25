#!/usr/bin/env python3
"""Generate the complete consumer bundle and its integrity manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from patterns import family_patterns

ROOT = Path(__file__).resolve().parents[1]
TOOLCHAIN = json.loads((ROOT / "toolchain.json").read_text(encoding="utf-8"))
FFMPEG_IMAGE = str(TOOLCHAIN["ffmpeg_image"])
PYTHON_IMAGE = str(TOOLCHAIN["python_image"])
RESOLUTIONS = ((1280, 720), (1920, 1080), (3840, 2160))
VIDEO_DURATION = 6


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _asset(path: Path, root: Path, **properties: Any) -> dict[str, Any]:
    return {
        "path": path.relative_to(root).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": _sha256(path),
        **properties,
    }


def _generate_stills_locally(output: Path) -> list[dict[str, Any]]:
    assets: list[dict[str, Any]] = []
    for width, height in RESOLUTIONS:
        for name, description, image, family in family_patterns(width, height):
            target = output / "stills" / f"{width}x{height}" / family / f"{name}.png"
            image.write_png(target)
            assets.append(
                _asset(
                    target,
                    output,
                    kind="still",
                    format="png",
                    width=width,
                    height=height,
                    family=family,
                    description=description,
                )
            )
    return assets


def generate_stills(output: Path) -> list[dict[str, Any]]:
    """Generate PNG bytes inside the digest-pinned Python/zlib environment."""
    output.mkdir(parents=True, exist_ok=True)
    metadata = output / ".stills-assets.json"
    command = [
        "docker",
        "run",
        "--rm",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--entrypoint",
        "python3",
        "-v",
        f"{ROOT}:/repo:ro",
        "-v",
        f"{output}:/output",
        PYTHON_IMAGE,
        "/repo/scripts/generate.py",
        "--stills-only",
        "--output",
        "/output",
        "--metadata",
        "/output/.stills-assets.json",
    ]
    subprocess.run(command, check=True)
    try:
        assets = json.loads(metadata.read_text(encoding="utf-8"))
    finally:
        metadata.unlink(missing_ok=True)
    if not isinstance(assets, list):
        raise ValueError("pinned still generator returned invalid metadata")
    return assets


def include_third_party(output: Path) -> list[dict[str, Any]]:
    source_dir = ROOT / "imports" / "bbc-rd"
    sources = json.loads((source_dir / "sources.json").read_text(encoding="utf-8"))
    assets: list[dict[str, Any]] = []
    collection = source_dir / "simple-free-sync-seq-1"
    for source_name, output_name in (
        ("README.txt", "README.txt"),
        ("LICENCE.txt", "CC-BY-3.0-LICENCE.txt"),
    ):
        source = collection / source_name
        target = output / "third-party" / "bbc-rd" / output_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        assets.append(
            _asset(
                target,
                output,
                kind="document",
                format="text",
                family="third-party-broadcast-sync",
                license=sources["license"],
                description=f"BBC R&D source {output_name}",
            )
        )
    for item in sources["assets"]:
        source = source_dir / item["source"]
        if _sha256(source) != item["sha256"]:
            raise ValueError(f"third-party source checksum mismatch: {source}")
        target = output / "third-party" / "bbc-rd" / "720x576" / item["output"]
        metadata_target = target.with_suffix(".timing.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        assets.append(
            _asset(
                target,
                output,
                kind="video",
                format="mp4",
                video_codec="h264",
                audio_codec="aac",
                audio_sample_rate=48000,
                audio_channels=2,
                width=720,
                height=576,
                frame_rate="25/1",
                duration_seconds=900,
                family="third-party-broadcast-sync",
                license=sources["license"],
                attribution=sources["attribution"],
                source_url=sources["archive_url"],
                timing_metadata_path=metadata_target.relative_to(output).as_posix(),
                sync_probe={"x": 112, "y": 288},
                description=item["description"],
            )
        )
        metadata_source = source_dir / item["metadata"]
        shutil.copyfile(metadata_source, metadata_target)
        assets.append(
            _asset(
                metadata_target,
                output,
                kind="metadata",
                format="json",
                family="third-party-broadcast-sync",
                license=sources["license"],
                description=f"event timing metadata for {item['output']}",
            )
        )
    return assets


def _common_video_filters(
    rate: int,
    title: str,
    frame_expression: str,
    width: int,
    height: int,
) -> list[str]:
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

    def p(value: int) -> int:
        return round(value * height / 1080)

    return [
        "format=yuv420p",
        f"drawgrid=w={p(120)}:h={p(120)}:t={max(1, p(1))}:c=white@0.10",
        f"drawtext=fontfile={font}:text='{title}  {width}X{height}  {rate} FPS':x={p(50)}:y={p(35)}:fontsize={p(42)}:fontcolor=white",
        f"drawtext=fontfile={font}:text='{frame_expression}':x={p(50)}:y={p(92)}:fontsize={p(30)}:fontcolor=white",
    ]


def _sync_filter(rate: int, width: int, height: int) -> str:
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

    def p(value: int) -> int:
        return round(value * height / 1080)

    filters = _common_video_filters(
        rate, "NDV A/V SYNC METER", "FRAME %{n}", width, height
    )
    filters.extend(
        [
            f"drawbox=x={p(40)}:y={p(870)}:w={p(100)}:h={p(100)}:color=black:t=fill",
            f"drawbox=x={p(40)}:y={p(870)}:w={p(100)}:h={p(100)}:color=white:t=fill:enable='gte(n,{rate})*eq(mod(n\\,{rate})\\,0)'",
            f"drawtext=fontfile={font}:text='FLASH PROBE':x={p(35)}:y={p(985)}:fontsize={p(20)}:fontcolor=white",
            f"drawbox=x={p(380)}:y={p(650)}:w={p(1120)}:h={max(2, p(4))}:color=white:t=fill",
            f"drawbox=x={p(937)}:y={p(590)}:w={max(3, p(7))}:h={p(125)}:color=green:t=fill",
            f"drawtext=fontfile={font}:text='1 FRAME = {1000 / rate:.2f} MS':x={p(1320)}:y={p(95)}:fontsize={p(26)}:fontcolor=yellow",
        ]
    )
    for offset in range(-12, 13):
        x = p(940 + 45 * offset)
        tick_height = p(65 if offset % 3 == 0 else 38)
        filters.extend(
            [
                f"drawbox=x={x - max(1, p(2))}:y={p(650)}:w={max(2, p(4))}:h={tick_height}:color=white:t=fill",
                f"drawtext=fontfile={font}:text='{offset:+d}':x={x - p(16)}:y={p(722)}:fontsize={p(18)}:fontcolor=white",
            ]
        )
    filters.extend(
        [
            f"drawtext=fontfile={font}:text='●':x={p(900)}:y='{p(690)}-{p(500)}*abs(sin(PI*n/{rate}))':fontsize={p(120)}:fontcolor=yellow",
            f"drawtext=fontfile={font}:text='▼':x='{p(920)}+{p(45)}*clip(mod(n+{rate}/2\\,{rate})-{rate}/2\\,-12\\,12)':y={p(565)}:fontsize={p(58)}:fontcolor=cyan",
            f"drawtext=fontfile={font}:text='ENCODED OFFSET %{{eif\\:clip(mod(n+{rate}/2\\,{rate})-{rate}/2\\,-12\\,12)\\:d}} FRAMES':x=(w-text_w)/2:y={p(505)}:fontsize={p(34)}:fontcolor=cyan",
            f"drawtext=fontfile={font}:text='NEGATIVE = PICTURE BEHIND SOUND    POSITIVE = PICTURE AHEAD':x=(w-text_w)/2:y={p(790)}:fontsize={p(22)}:fontcolor=white",
            f"drawtext=fontfile={font}:text='IMPACT + ZERO + FLASH + 1 KHZ PULSE SHOULD COINCIDE':x=(w-text_w)/2:y={p(930)}:fontsize={p(27)}:fontcolor=white",
            f"drawtext=fontfile={font}:text='REPEATS EACH SECOND; READ THE RULER WHEN THE PULSE IS HEARD':x=(w-text_w)/2:y={p(980)}:fontsize={p(24)}:fontcolor=white",
        ]
    )
    return ",".join(filters)


def _motion_filter(rate: int, paired: bool, width: int, height: int) -> str:
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

    def p(value: int) -> int:
        return round(value * height / 1080)

    logical = "floor(n/2)" if paired else "n"
    title = "NDV PAIRED CADENCE / INTERPOLATION" if paired else "NDV NATIVE MOTION"
    frame_label = (
        "SOURCE %{eif\\:floor(n/2)\\:d}  EACH COMPLETE FRAME APPEARS TWICE"
        if paired
        else "FRAME %{n}  EVERY FRAME UNIQUE"
    )
    filters = _common_video_filters(rate, title, frame_label, width, height)
    colors = ("white", "yellow", "cyan", "magenta")
    for index, (speed, color) in enumerate(zip((1, 2, 4, 8), colors, strict=True)):
        y = p(220 + index * 125)
        filters.extend(
            [
                f"drawtext=fontfile={font}:text='{speed} PX / SOURCE FRAME':x={p(50)}:y={y + p(22)}:fontsize={p(22)}:fontcolor=white",
                f"drawtext=fontfile={font}:text='████':x='{p(240)}+mod({logical}*{speed}\\,{width - p(380)})':y={y}:fontsize={p(64)}:fontcolor={color}",
            ]
        )
    filters.extend(
        [
            f"drawtext=fontfile={font}:text='●':x='{p(240)}+mod({logical}*7\\,{width - p(460)})':y='{p(735)}+{p(90)}*sin({logical}*0.23)':fontsize={p(100)}:fontcolor=yellow",
            f"drawbox=x={p(780)}:y={p(700)}:w={p(24)}:h={p(235)}:color=black:t=fill",
            f"drawbox=x={p(860)}:y={p(700)}:w={p(24)}:h={p(235)}:color=black:t=fill",
            f"drawbox=x={p(940)}:y={p(700)}:w={p(24)}:h={p(235)}:color=black:t=fill",
            f"drawbox=x={p(1020)}:y={p(700)}:w={p(24)}:h={p(235)}:color=black:t=fill",
            f"drawbox=x={p(1100)}:y={p(700)}:w={p(24)}:h={p(235)}:color=black:t=fill",
            f"drawtext=fontfile={font}:text='OCCLUSION FENCE':x={p(830)}:y={p(945)}:fontsize={p(20)}:fontcolor=white",
            f"drawbox=x={p(1530)}:y={p(65)}:w={p(300)}:h={p(130)}:color=red:t=fill:enable='not(mod({logical}\\,2))'",
            f"drawbox=x={p(1530)}:y={p(65)}:w={p(300)}:h={p(130)}:color=cyan:t=fill:enable='mod({logical}\\,2)'",
            f"drawtext=fontfile={font}:text='FRAME PARITY':x={p(1590)}:y={p(210)}:fontsize={p(20)}:fontcolor=white",
        ]
    )
    for cell in range(30):
        x = p(210 + cell * 50)
        filters.append(
            f"drawbox=x={x}:y={p(1010)}:w={p(38)}:h={p(38)}:color=white:t=fill:enable='eq(mod({logical}\\,30)\\,{cell})'"
        )
    filters.append(
        f"drawtext=fontfile={font}:text='LONG EXPOSURE FRAME-SKIP GRID':x={p(210)}:y={p(975)}:fontsize={p(20)}:fontcolor=white"
    )
    return ",".join(filters)


def generate_video(
    output: Path, rate: int, family: str, width: int, height: int
) -> dict[str, Any]:
    video_dir = output / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    target = video_dir / f"{width}x{height}" / f"{family}-{rate}fps.mkv"
    target.parent.mkdir(parents=True, exist_ok=True)
    container_target = f"/work/{width}x{height}/{target.name}"
    is_sync = family == "av-sync-meter"
    audio = (
        "aevalsrc=0.6*sin(2*PI*1000*t)*"
        f"lt(mod(n\\,48000)\\,{48000 // rate})*gte(n\\,48000):"
        f"s=48000:d={VIDEO_DURATION}"
        if is_sync
        else f"anullsrc=r=48000:cl=stereo:d={VIDEO_DURATION}"
    )
    video_filter = (
        _sync_filter(rate, width, height)
        if is_sync
        else _motion_filter(rate, family == "motion-paired", width, height)
    )
    command = [
        "docker",
        "run",
        "--rm",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "-v",
        f"{video_dir.resolve()}:/work",
        FFMPEG_IMAGE,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x20242a:s={width}x{height}:r={rate}:d={VIDEO_DURATION}",
        "-f",
        "lavfi",
        "-i",
        audio,
        "-vf",
        video_filter,
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-flags:v",
        "+bitexact",
        "-flags:a",
        "+bitexact",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "0",
        "-pix_fmt",
        "yuv420p",
        "-x264-params",
        f"asm=0:threads=1:keyint={rate}:min-keyint={rate}:scenecut=0:bframes=0",
        "-c:a",
        "pcm_s16le",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-fps_mode",
        "cfr",
        "-shortest",
        "-y",
        container_target,
    ]
    subprocess.run(command, check=True)
    return _asset(
        target,
        output,
        kind="video",
        format="matroska",
        video_codec="h264",
        audio_codec="pcm_s16le",
        width=width,
        height=height,
        frame_rate=f"{rate}/1",
        duration_seconds=VIDEO_DURATION,
        audio_sample_rate=48000,
        audio_channels=2,
        family=family,
        source_frame_rate=(
            f"{rate // 2}/1" if family == "motion-paired" else f"{rate}/1"
        ),
        expected_cadence=(
            "each source frame repeated exactly twice"
            if family == "motion-paired"
            else "every frame unique"
        ),
        sync_events_seconds=list(range(1, VIDEO_DURATION)) if is_sync else [],
        sync_probe=(
            {
                "x": (round(80 * height / 1080) // 2) * 2,
                "y": (round(910 * height / 1080) // 2) * 2,
                "event_frames": [rate * second for second in range(1, VIDEO_DURATION)],
                "audio_event_samples": [
                    48000 * second for second in range(1, VIDEO_DURATION)
                ],
                "audio_event_samples_per_pulse": 48000 // rate,
            }
            if is_sync
            else None
        ),
        ruler_probe=(
            {
                "x": (round(300 * height / 1080) // 2) * 2,
                "y": (round(560 * height / 1080) // 2) * 2,
                "width": (round(1320 * height / 1080) // 2) * 2,
                "height": (round(90 * height / 1080) // 2) * 2,
                "marker_left_at_zero": round(620 * height / 1080),
                "pixels_per_frame": round(45 * height / 1080),
            }
            if is_sync
            else None
        ),
        description={
            "av-sync-meter": "bouncing impact, +/-12-frame ruler, one-frame probe flash, and aligned one-frame 1 kHz pulse",
            "motion-native": "native-rate controlled motion, parity, occlusion, and camera-readable frame-skip grid",
            "motion-paired": "deliberately doubled source cadence with controlled motion and occlusion for interpolation detection",
        }[family],
    )


def generate(output: Path) -> None:
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    assets = generate_stills(output)
    assets.extend(include_third_party(output))
    video_jobs = [
        (output, rate, family, width, height)
        for width, height in RESOLUTIONS
        for rate in (50, 60)
        for family in ("av-sync-meter", "motion-native", "motion-paired")
    ]
    with ThreadPoolExecutor(max_workers=2) as workers:
        assets.extend(
            workers.map(lambda arguments: generate_video(*arguments), video_jobs)
        )
    manifest = {
        "schema_version": 1,
        "suite_version": "0.3.0",
        "license": "Apache-2.0",
        "provenance": [
            {
                "project": "timvideos/test-patterns",
                "url": "https://github.com/timvideos/test-patterns",
                "commit": "692e222d98d7581951d61082d0b6384b7e4b84e4",
                "relationship": "conceptual inspiration and independently implemented extension",
            },
            {
                "document": "BBC R&D White Paper WHP 175",
                "url": "https://downloads.bbc.co.uk/rd/pubs/whp/whp-pdf-files/WHP175.pdf",
                "relationship": "A/V sync flash and transient alignment principles; no media copied",
            },
            {
                "project": "BBC R&D dvbcss-synctiming",
                "url": "https://github.com/bbc/dvbcss-synctiming",
                "commit": "f9a1848a6406e866ff493506446036dadd3d6f8c",
                "relationship": "Apache-2.0 pulse-train and machine-readable probe principles; independently implemented; no media copied",
            },
            {
                "collection": "BBC R&D simple-free-sync-seq-1",
                "url": "https://hbbtv-testing.virt.ch.bbc.co.uk/streams/simple-companion-seqs",
                "license": "CC-BY-3.0",
                "relationship": "two calibrated broadcast flash/beep sequences, timing metadata, README, and licence redistributed unchanged",
            },
        ],
        "generation": {
            "python_image": PYTHON_IMAGE,
            "python_version": TOOLCHAIN["python_version"],
            "ffmpeg_image": FFMPEG_IMAGE,
            "ffmpeg_version": TOOLCHAIN["ffmpeg_version"],
        },
        "assets": sorted(assets, key=lambda asset: str(asset["path"])),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--stills-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--metadata", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.stills_only:
        if args.metadata is None:
            parser.error("--stills-only requires --metadata")
        assets = _generate_stills_locally(output)
        args.metadata.write_text(
            json.dumps(assets, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    else:
        if args.metadata is not None:
            parser.error("--metadata requires --stills-only")
        generate(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
