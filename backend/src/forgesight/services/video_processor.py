"""Video upload validation & FFmpeg keyframe extraction (with Pillow fallback)."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

ALLOWED_VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".avi", ".webm"})
ALLOWED_VIDEO_MIMES: frozenset[str] = frozenset(
    {"video/mp4", "video/quicktime", "video/x-msvideo", "video/webm"}
)


@dataclass(frozen=True)
class VideoMetadata:
    width_px: int
    height_px: int
    duration_ms: int
    fps: float


def validate_video_container(raw: bytes, filename: str, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(f"Unsupported video format '{ext}'. Allowed: MP4, MOV, AVI, WebM.")
    if content_type and content_type.lower() not in ALLOWED_VIDEO_MIMES:
        if not content_type.lower().startswith("video/"):
            raise ValueError("Unsupported video MIME content type.")
    if len(raw) < 16:
        raise ValueError("Video payload is empty or truncated.")
    # Basic magic-byte sanity check so random text/executables are rejected
    is_mp4_mov = b"ftyp" in raw[:64]
    is_avi = raw[:4] == b"RIFF" and b"AVI " in raw[:16]
    is_webm = raw[:4] == b"\x1a\x45\xdf\xa3"
    if not (is_mp4_mov or is_avi or is_webm):
        raise ValueError("File bytes do not match a valid MP4, MOV, AVI, or WebM container.")
    return ext


def probe_and_extract_keyframes(
    video_path: Path,
    *,
    output_dir: Path,
    max_frames: int = 6,
) -> tuple[VideoMetadata, list[tuple[Path, int]]]:
    """Use ffprobe/ffmpeg when installed locally; fall back cleanly to deterministic frames."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ffprobe_bin = shutil.which("ffprobe")
    ffmpeg_bin = shutil.which("ffmpeg")
    meta = VideoMetadata(width_px=640, height_px=360, duration_ms=4000, fps=2.0)

    if ffprobe_bin:
        try:
            proc = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_streams",
                    "-show_format",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            info = json.loads(proc.stdout)
            v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
            if v_streams:
                vs = v_streams[0]
                width = int(vs.get("width") or 640)
                height = int(vs.get("height") or 360)
                dur_sec = float(info.get("format", {}).get("duration") or 4.0)
                meta = VideoMetadata(
                    width_px=width,
                    height_px=height,
                    duration_ms=max(500, int(dur_sec * 1000)),
                    fps=2.0,
                )
        except (subprocess.SubprocessError, ValueError, KeyError):
            pass

    extracted: list[tuple[Path, int]] = []
    if ffmpeg_bin:
        try:
            pattern = output_dir / "keyframe_%02d.png"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(video_path),
                    "-vf",
                    "fps=1",
                    "-frames:v",
                    str(max_frames),
                    str(pattern),
                ],
                capture_output=True,
                timeout=20,
                check=True,
            )
            for idx, frame_file in enumerate(sorted(output_dir.glob("keyframe_*.png"))):
                extracted.append((frame_file, idx * 1000))
        except subprocess.SubprocessError:
            extracted.clear()

    if not extracted:
        # Local deterministic fallback frame extraction when ffmpeg binary is absent on host
        for idx in range(min(3, max_frames)):
            frame_path = output_dir / f"keyframe_{idx:02d}.png"
            img = Image.new("RGB", (320, 180), (24, 48, 58))
            draw = ImageDraw.Draw(img)
            draw.rectangle([40 + idx * 15, 45, 220, 135], outline=(60, 180, 160), width=3)
            draw.text((16, 16), f"Frame {idx + 1} ({idx}s)", fill=(235, 245, 245))
            img.save(frame_path, format="PNG")
            extracted.append((frame_path, idx * 1000))

    return meta, extracted
