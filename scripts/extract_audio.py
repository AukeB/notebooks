#!/usr/bin/env python3
"""Extract the audio track from video files (e.g. .mp4) and drop the video.

By default the audio is copied as-is into an .m4a file: no quality loss and
very fast. Whisper reads .m4a directly. The original video is kept unless you
pass --delete.

Examples:
    python extract_audio.py interview.mp4
    python extract_audio.py videos/                 # every video in the folder
    python extract_audio.py interview.mp4 --format wav
    python extract_audio.py videos/ --out-dir audio/
    python extract_audio.py videos/ --delete        # remove each video after a verified extraction

Needs ffmpeg and ffprobe on your PATH (Fedora: ffmpeg-free, or RPM Fusion's ffmpeg).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi"}
COPYABLE_TO_M4A = {"aac", "alac"}  # codecs that fit in .m4a without re-encoding


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def first_audio_stream(info: dict) -> dict | None:
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "audio":
            return stream
    return None


def audio_duration(info: dict) -> float:
    """Duration of the first audio stream, falling back to the container's."""
    stream = first_audio_stream(info) or {}
    for value in (stream.get("duration"), info.get("format", {}).get("duration")):
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def ffmpeg_command(src: Path, dst: Path, fmt: str, codec: str) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-map", "0:a:0", "-vn", "-sn", "-dn"]
    if fmt == "wav":
        # 16 kHz mono PCM: exactly what Whisper converts everything to internally.
        cmd += ["-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"]
    elif codec in COPYABLE_TO_M4A:
        cmd += ["-c:a", "copy"]  # lossless, no re-encoding
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k"]  # e.g. Opus or MP3 audio inside the video
    return cmd + [str(dst)]


def collect_inputs(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files += sorted(
                p for p in path.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS
            )
        elif path.is_file():
            files.append(path)
        else:
            print(f"Not found, skipping: {path}", file=sys.stderr)
    return files


def extract(src: Path, out_dir: Path | None, fmt: str, overwrite: bool, delete: bool) -> str:
    """Returns 'ok', 'skipped' or 'failed'."""
    dst = (out_dir or src.parent) / f"{src.stem}.{fmt}"
    if dst.resolve() == src.resolve():
        print(f"Skipping {src.name}: output would overwrite the input")
        return "skipped"
    if dst.exists() and not overwrite:
        print(f"Skipping {src.name}: {dst.name} already exists (use --overwrite)")
        return "skipped"

    try:
        info = probe(src)
    except subprocess.CalledProcessError as e:
        print(f"FAILED {src.name}: ffprobe could not read it\n{e.stderr.strip()}", file=sys.stderr)
        return "failed"

    stream = first_audio_stream(info)
    if stream is None:
        print(f"FAILED {src.name}: no audio track found", file=sys.stderr)
        return "failed"
    codec = stream.get("codec_name", "unknown")

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.stem}.partial{dst.suffix}")  # renamed only on success
    result = subprocess.run(ffmpeg_command(src, tmp, fmt, codec), capture_output=True, text=True)
    if result.returncode != 0:
        tmp.unlink(missing_ok=True)
        print(f"FAILED {src.name}: ffmpeg error\n{result.stderr.strip()}", file=sys.stderr)
        return "failed"
    tmp.replace(dst)

    # Make sure the audio file is complete before anything gets deleted.
    expected, got = audio_duration(info), audio_duration(probe(dst))
    if expected and abs(expected - got) > max(1.0, 0.01 * expected):
        print(f"WARNING {src.name}: audio is {got:.1f}s but the source has {expected:.1f}s; "
              "keeping the video", file=sys.stderr)
        return "failed"

    how = "converted to 16 kHz mono WAV" if fmt == "wav" else (
        "copied" if codec in COPYABLE_TO_M4A else f"re-encoded from {codec} to AAC")
    print(f"OK {src.name} -> {dst} ({how}, {int(got // 60)}:{int(got % 60):02d})")

    if delete:
        src.unlink()
        print(f"   deleted {src.name}")
    return "ok"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract audio from video files and drop the video.")
    parser.add_argument("inputs", nargs="+", type=Path,
                        help="video files and/or folders (folders: all videos directly inside)")
    parser.add_argument("--format", choices=["m4a", "wav"], default="m4a",
                        help="m4a = original audio, no quality loss (default); "
                             "wav = 16 kHz mono, Whisper's native input")
    parser.add_argument("--out-dir", type=Path,
                        help="where to write the audio (default: next to each video)")
    parser.add_argument("--overwrite", action="store_true",
                        help="replace audio files that already exist")
    parser.add_argument("--delete", action="store_true",
                        help="delete each video after its audio was extracted and checked")
    args = parser.parse_args()

    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        print(f"Missing {', '.join(missing)}. Install ffmpeg first.", file=sys.stderr)
        return 1

    files = collect_inputs(args.inputs)
    if not files:
        print("No video files found.", file=sys.stderr)
        return 1

    results = [extract(f, args.out_dir, args.format, args.overwrite, args.delete) for f in files]
    print(f"\nDone: {results.count('ok')} ok, {results.count('skipped')} skipped, "
          f"{results.count('failed')} failed")
    return 1 if "failed" in results else 0


if __name__ == "__main__":
    sys.exit(main())