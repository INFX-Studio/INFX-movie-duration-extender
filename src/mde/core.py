"""영상/이미지 시퀀스 길이 연장·사이즈 조절 로직."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from .ffmpeg_bin import ffmpeg_path, ffprobe_path
from .ffmpeg_cmd import (
    DNXHR_SPECS,
    EVEN_SCALE_FILTER,
    H264_HIGH_DELIVERY_SPEC,
    H264_LOSSLESS_RGB_SPEC,
    H265_MAIN10_SPEC,
    HIGH_BIT_PIX_FMT_RE,
    PRORES_SPECS,
    X264_PROFILES,
    X265_PROFILES,
    color_filters,
    is_yuv_video_fmt,
    needs_even_scale,
    output_encode_args,
    target_pix_fmt,
)

VIDEO_EXTENSIONS = {".mov", ".mp4"}
SEQUENCE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
SUPPORTED_EXTENSIONS = VIDEO_EXTENSIONS | SEQUENCE_EXTENSIONS
OUTPUT_VIDEO_EXTENSIONS = {".mov", ".mp4"}
OUTPUT_SEQUENCE_EXTENSIONS = {".jpg", ".png"}
OUTPUT_EXTENSIONS = OUTPUT_VIDEO_EXTENSIONS | OUTPUT_SEQUENCE_EXTENSIONS
DEFAULT_SEQUENCE_FPS = 24.0
# 이미지 시퀀스 출력의 시작 프레임 번호입니다. 입력 번호와 상관없이 씁니다(ORG 맞춤만 ORG 첫 프레임 번호를 따릅니다).
OUTPUT_START_FRAME = 1001
SEQUENCE_RE = re.compile(r"^(.*?)([._])(\d+)(\.[^.]+)$", re.IGNORECASE)
FIT_PAD = "pad"
FIT_CROP = "crop"
FIT_STRETCH = "stretch"
FIT_MODES = (FIT_PAD, FIT_CROP, FIT_STRETCH)
# ORG 맞춤 FPS 방식. 프레임 1:1(컷 편집)은 입력 N번째 프레임이 그대로 ORG N번째 프레임이 되고,
# 시간 유지는 초 단위 움직임을 지키도록 프레임을 복제·생략해 FPS 를 바꿉니다.
FPS_MODE_FRAME = "frame"
FPS_MODE_TIME = "time"
# Windows 의 창 없는 앱에서 ffmpeg 를 실행할 때 콘솔 창이 뜨지 않게 합니다.
_SUBPROCESS_OPTIONS = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


class MediaDurationError(Exception):
    """길이 연장 처리 중 사용자에게 보여줄 수 있는 오류."""


@dataclass(frozen=True)
class MediaInfo:
    path: str
    media_type: str
    extension: str
    fps: float
    frame_count: int
    duration_seconds: float
    start_frame: int | None = None
    end_frame: int | None = None
    padding: int | None = None
    sequence_pattern: str | None = None
    last_frame_path: str | None = None
    width: int = 0
    height: int = 0
    codec_name: str = ""
    codec_profile: str = ""
    pix_fmt: str = ""
    color_space: str = ""
    color_range: str = ""

    @property
    def display_type(self) -> str:
        if self.media_type == "video":
            return self.extension.lstrip(".").upper()
        return f"{self.extension.lstrip('.').upper()} SEQ"


@dataclass(frozen=True)
class ResizeSpec:
    """출력 해상도와 비율이 다를 때의 맞춤 방식.

    Attributes:
        width: 출력 가로 픽셀.
        height: 출력 세로 픽셀.
        fit: 맞춤 방식. pad(여백), crop(크롭), stretch(늘리기) 중 하나.
    """

    width: int
    height: int
    fit: str = FIT_PAD

    @property
    def size_text(self) -> str:
        return f"{self.width}x{self.height}"


@dataclass(frozen=True)
class OrgInfo:
    """입력 파일의 샷에서 찾은 최신 org 플레이트 정보.

    Attributes:
        shot_code: 샷 코드.
        source: org 플레이트 ShotGrid Version 의 code.
        first: 플레이트 첫 프레임.
        last: 플레이트 끝 프레임.
        fps: 프로젝트 납품 FPS(sg_delivery_fps). 모르면 None.
    """

    shot_code: str
    source: str
    first: int
    last: int
    fps: float | None = None

    @property
    def frame_count(self) -> int:
        return self.last - self.first + 1


def is_supported_path(path: str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def normalize_output_extension(extension: str | None) -> str:
    ext = (extension or "").strip().lower()
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    if ext == ".jpeg":
        ext = ".jpg"
    if ext not in OUTPUT_EXTENSIONS:
        raise MediaDurationError(f"지원하지 않는 출력 포맷입니다: {extension}")
    return ext


def target_frame_count(target_seconds: float, fps: float) -> int:
    if target_seconds <= 0:
        raise MediaDurationError("목표 길이는 0초보다 커야 합니다.")
    if fps <= 0:
        raise MediaDurationError("FPS는 0보다 커야 합니다.")
    return math.ceil((target_seconds * fps) - 0.000001)


def validate_target(info: MediaInfo, target_seconds: float) -> int:
    frames = target_frame_count(target_seconds, info.fps)
    if frames < info.frame_count:
        raise MediaDurationError(
            f"목표 길이가 원본보다 짧습니다. "
            f"원본 {info.duration_seconds:.3f}초, 목표 {target_seconds:.3f}초"
        )
    return frames


def validate_resize(resize: ResizeSpec | None, output_ext: str) -> None:
    """리사이즈 설정이 출력 포맷에서 인코딩 가능한지 확인합니다.

    Args:
        resize: 리사이즈 설정. None 이면 원본 크기를 유지합니다.
        output_ext: 정규화된 출력 확장자.

    Raises:
        MediaDurationError: 크기나 맞춤 방식이 잘못됐거나, 영상 출력인데 홀수 크기일 때.
    """
    if resize is None:
        return
    if resize.width <= 0 or resize.height <= 0:
        raise MediaDurationError("출력 가로·세로는 0보다 커야 합니다.")
    if resize.fit not in FIT_MODES:
        raise MediaDurationError(f"지원하지 않는 맞춤 방식입니다: {resize.fit}")
    if output_ext in OUTPUT_VIDEO_EXTENSIONS and (resize.width % 2 or resize.height % 2):
        raise MediaDurationError("MOV·MP4 출력은 가로·세로가 짝수여야 합니다.")


def build_resize_filter(resize: ResizeSpec) -> str:
    """리사이즈 설정을 ffmpeg 비디오 필터 문자열로 만듭니다. 픽셀 비율은 1:1 로 맞춥니다."""
    w, h = resize.width, resize.height
    if resize.fit == FIT_CROP:
        return (
            f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={w}:{h},setsar=1"
        )
    if resize.fit == FIT_STRETCH:
        return f"scale={w}:{h}:flags=lanczos,setsar=1"
    return (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
    )


def default_output_path(
    info: MediaInfo,
    target_seconds: float,
    output_extension: str | None = None,
    resize: ResizeSpec | None = None,
    org_frames: int | None = None,
) -> str:
    output_ext = normalize_output_extension(output_extension or info.extension)
    # 길이를 늘리지 않고 사이즈만 바꿀 때는 hold 표기를 빼고, 그 외에는 기존 이름 규칙을 유지합니다.
    extended = (target_seconds * info.fps) - 0.000001 > info.frame_count
    tags = []
    if org_frames is not None:
        tags.append(f"org{org_frames}f")
    elif extended or resize is None:
        tags.append(f"hold_{_format_seconds_for_name(target_seconds)}s")
    if resize is not None:
        tags.append(resize.size_text)
    tag = "_".join(tags)
    source = Path(info.path)
    stem = source.stem
    parent = source.parent

    if info.media_type == "sequence":
        pattern = Path(info.sequence_pattern or info.path)
        stem = _sequence_stem(pattern)
        parent = pattern.parent

    if output_ext in OUTPUT_VIDEO_EXTENSIONS:
        return str(parent / f"{stem}_{tag}{output_ext}")

    padding = info.padding or 4
    out_dir = parent / f"{stem}_{tag}"
    return str(out_dir / f"{stem}.%0{padding}d{output_ext}")


def org_output_fps(info: MediaInfo, org: OrgInfo) -> float:
    """ORG 맞춤 출력 FPS. ORG FPS 를 모르면 입력 FPS 를 그대로 씁니다."""
    return org.fps if org.fps and org.fps > 0 else info.fps


def ffmpeg_rate(fps: float) -> str:
    """ffmpeg 에 넘길 프레임레이트 문자열. 23.976·29.97·59.94 는 정확한 1001 분모 분수로 바꿉니다."""
    for base in (24, 30, 60):
        if abs(fps - base * 1000 / 1001) < 0.01:
            return f"{base * 1000}/1001"
    return f"{fps:.6g}"


def discover_inputs(paths: Iterable[str], sequence_fps: float = DEFAULT_SEQUENCE_FPS) -> list[MediaInfo]:
    infos: list[MediaInfo] = []
    seen: set[str] = set()
    video_paths: list[str] = []

    for raw_path in paths:
        path = str(Path(raw_path))
        if os.path.isdir(path):
            for info in discover_folder(path, sequence_fps=sequence_fps):
                key = info.sequence_pattern or info.path
                if key not in seen:
                    infos.append(info)
                    seen.add(key)
            continue

        if not os.path.isfile(path):
            continue

        ext = Path(path).suffix.lower()
        if ext in VIDEO_EXTENSIONS:
            video_paths.append(path)
        elif ext in SEQUENCE_EXTENSIONS:
            info = analyze_sequence_file(path, fps=sequence_fps)
            key = info.sequence_pattern or info.path
            if key not in seen:
                infos.append(info)
                seen.add(key)

    if video_paths:
        with ThreadPoolExecutor(max_workers=min(8, len(video_paths))) as executor:
            futures = {executor.submit(probe_video, p): p for p in video_paths}
            for future in as_completed(futures):
                try:
                    info = future.result()
                    key = info.sequence_pattern or info.path
                    if key not in seen:
                        infos.append(info)
                        seen.add(key)
                except MediaDurationError:
                    pass

    return infos


def discover_folder(folder_path: str, sequence_fps: float = DEFAULT_SEQUENCE_FPS) -> list[MediaInfo]:
    infos: list[MediaInfo] = []
    for root, _, files in os.walk(folder_path):
        sequence_groups: dict[tuple[str, str, int, str], list[int]] = {}
        sequence_names: set[str] = set()
        video_paths: list[str] = []

        for name in files:
            ext = Path(name).suffix.lower()
            full_path = str(Path(root) / name)

            if ext in VIDEO_EXTENSIONS:
                video_paths.append(full_path)
                continue

            match = SEQUENCE_RE.match(name)
            if match and ext in SEQUENCE_EXTENSIONS:
                prefix, sep, frame_text, seq_ext = match.groups()
                sequence_groups.setdefault((prefix, sep, len(frame_text), seq_ext.lower()), []).append(
                    int(frame_text)
                )
                sequence_names.add(name)

        if video_paths:
            with ThreadPoolExecutor(max_workers=min(8, len(video_paths))) as executor:
                futures = {executor.submit(probe_video, p): p for p in video_paths}
                for future in as_completed(futures):
                    try:
                        infos.append(future.result())
                    except MediaDurationError:
                        pass

        for (prefix, sep, padding, ext), frames in sequence_groups.items():
            infos.append(_build_sequence_info(root, prefix, sep, padding, ext, frames, sequence_fps))

        for name in files:
            if name in sequence_names:
                continue
            ext = Path(name).suffix.lower()
            if ext in SEQUENCE_EXTENSIONS:
                infos.append(_build_single_image_info(str(Path(root) / name), sequence_fps))

    return infos


def probe_video(path: str, ffprobe_bin: str | None = None) -> MediaInfo:
    ffprobe_bin = ffprobe_bin or ffprobe_path()
    cmd = [
        str(ffprobe_bin),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        (
            "stream=nb_frames,r_frame_rate,avg_frame_rate,duration,width,height,"
            "codec_name,profile,pix_fmt,color_space,color_range"
        ),
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        path,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True, **_SUBPROCESS_OPTIONS)
    except FileNotFoundError as exc:
        raise MediaDurationError(f"ffprobe 실행 파일을 찾을 수 없습니다: {ffprobe_bin}") from exc
    except subprocess.CalledProcessError as exc:
        raise MediaDurationError(f"ffprobe 분석 실패: {exc.stderr}") from exc

    try:
        data = json.loads(result.stdout or "{}")
        stream = (data.get("streams") or [{}])[0]
    except Exception as exc:
        raise MediaDurationError("ffprobe 결과를 읽을 수 없습니다.") from exc

    fps = _parse_rate(stream.get("r_frame_rate")) or _parse_rate(stream.get("avg_frame_rate"))
    if fps <= 0:
        raise MediaDurationError("영상 FPS를 확인할 수 없습니다.")

    duration = _parse_float(stream.get("duration")) or _parse_float((data.get("format") or {}).get("duration"))
    if duration > 0:
        frame_count = round(duration * fps)
    else:
        frame_count = _parse_int(stream.get("nb_frames"))
        if frame_count > 0:
            duration = frame_count / fps
    if frame_count <= 0:
        raise MediaDurationError("영상 프레임 수를 확인할 수 없습니다.")

    return MediaInfo(
        path=path,
        media_type="video",
        extension=Path(path).suffix.lower(),
        fps=fps,
        frame_count=frame_count,
        duration_seconds=duration,
        codec_name=str(stream.get("codec_name") or ""),
        codec_profile=str(stream.get("profile") or ""),
        **_stream_fields(stream),
    )


def probe_image_stream(path: str, ffprobe_bin: str | None = None) -> dict:
    """이미지 한 장의 크기·픽셀 포맷·컬러 정보를 ffprobe 로 읽습니다.

    Returns:
        dict: ffprobe 스트림 정보(width, height, pix_fmt, color_space, color_range). 읽지 못하면 빈 dict.
    """
    cmd = [
        str(ffprobe_bin or ffprobe_path()),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,pix_fmt,color_space,color_range",
        "-of",
        "json",
        path,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True, **_SUBPROCESS_OPTIONS)
        return (json.loads(result.stdout or "{}").get("streams") or [{}])[0]
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {}


def extract_preview_frame(
    info: MediaInfo,
    which: str,
    temp_dir: str,
    ffmpeg_bin: str | None = None,
) -> str:
    """미리보기용 프레임 이미지 경로를 돌려줍니다.

    시퀀스는 원본 프레임 파일을 그대로 쓰고, 영상은 ffmpeg 로 한 장을 PNG 로 뽑습니다.

    Args:
        info: 입력 정보.
        which: "first"(첫 프레임) 또는 "last"(마지막 프레임).
        temp_dir: 영상 프레임을 저장할 임시 폴더.
        ffmpeg_bin: ffmpeg 실행 파일.

    Raises:
        MediaDurationError: 프레임을 뽑지 못했을 때.
    """
    if info.media_type == "sequence":
        if which == "first" and info.sequence_pattern and info.start_frame is not None:
            first = info.sequence_pattern % info.start_frame
            if os.path.isfile(first):
                return first
        path = info.last_frame_path if which == "last" else info.path
        if path and os.path.isfile(path):
            return path
        raise MediaDurationError("미리보기 프레임을 찾을 수 없습니다.")

    ffmpeg_bin = ffmpeg_bin or ffmpeg_path()
    key = abs(hash((info.path, which)))
    output = str(Path(temp_dir) / f"preview_{key}_{which}.png")
    cmd = [str(ffmpeg_bin), "-v", "error", "-y"]
    if which == "last":
        # 마지막 1초 앞에서부터 디코딩하며 같은 파일을 덮어써 마지막 프레임만 남깁니다.
        cmd += ["-ss", f"{max(0.0, info.duration_seconds - 1.0):.6f}", "-i", info.path, "-update", "1"]
    else:
        cmd += ["-i", info.path, "-frames:v", "1"]
    cmd.append(output)
    try:
        subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True, **_SUBPROCESS_OPTIONS)
    except FileNotFoundError as exc:
        raise MediaDurationError(f"ffmpeg 실행 파일을 찾을 수 없습니다: {ffmpeg_bin}") from exc
    except subprocess.CalledProcessError as exc:
        raise MediaDurationError(f"미리보기 프레임 추출 실패: {exc.stderr}") from exc
    if not os.path.isfile(output):
        raise MediaDurationError("미리보기 프레임을 만들지 못했습니다.")
    return output


def analyze_sequence_file(path: str, fps: float = DEFAULT_SEQUENCE_FPS) -> MediaInfo:
    p = Path(path)
    match = SEQUENCE_RE.match(p.name)
    if not match:
        return _build_single_image_info(path, fps)

    prefix, sep, frame_text, ext = match.groups()
    frames = []
    for candidate in p.parent.iterdir():
        if not candidate.is_file():
            continue
        candidate_match = SEQUENCE_RE.match(candidate.name)
        if not candidate_match:
            continue
        c_prefix, c_sep, c_frame_text, c_ext = candidate_match.groups()
        if (
            c_prefix == prefix
            and c_sep == sep
            and len(c_frame_text) == len(frame_text)
            and c_ext.lower() == ext.lower()
        ):
            frames.append(int(c_frame_text))

    if not frames:
        frames = [int(frame_text)]
    return _build_sequence_info(str(p.parent), prefix, sep, len(frame_text), ext.lower(), frames, fps)


def build_video_extend_command(
    info: MediaInfo,
    target_seconds: float,
    output_path: str | None = None,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> list[str]:
    if info.media_type != "video":
        raise MediaDurationError("영상 입력만 ffmpeg 명령을 만들 수 있습니다.")

    validate_target(info, target_seconds)
    output = output_path or default_output_path(info, target_seconds, resize=resize)
    output_ext = normalize_output_extension(Path(output).suffix)
    _validate_output_path(output, output_ext)
    validate_resize(resize, output_ext)
    hold_seconds = max(0.0, target_seconds - info.duration_seconds)
    # 원본 프레임만 리사이즈한 뒤 늘려야 복제 프레임마다 스케일을 다시 하지 않습니다.
    filters = [build_resize_filter(resize)] if resize is not None else []
    filters.append(f"tpad=stop_mode=clone:stop_duration={hold_seconds:.6f}")
    color_filter_list, encode_args = _video_output_plan(info, output_ext, resize)
    filters += color_filter_list
    cmd = [
        str(ffmpeg_bin or ffmpeg_path()),
        "-y",
        "-hide_banner",
        "-i",
        info.path,
        "-an",
        "-vf",
        ",".join(filters),
        "-t",
        f"{target_seconds:.6f}",
    ]
    cmd.extend(encode_args)
    if output_ext in OUTPUT_SEQUENCE_EXTENSIONS:
        cmd.extend(["-start_number", str(OUTPUT_START_FRAME)])
    cmd.append(output)
    return cmd


def extend_video(
    info: MediaInfo,
    target_seconds: float,
    output_path: str | None = None,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> str:
    output = output_path or default_output_path(info, target_seconds, resize=resize)
    cmd = build_video_extend_command(info, target_seconds, output, ffmpeg_bin=ffmpeg_bin, resize=resize)
    _run_ffmpeg(cmd, output)
    return output


def build_sequence_convert_command(
    info: MediaInfo,
    target_seconds: float,
    output_path: str,
    input_pattern: str | None = None,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> list[str]:
    if info.media_type != "sequence":
        raise MediaDurationError("시퀀스 입력만 변환 명령을 만들 수 있습니다.")
    if info.start_frame is None:
        raise MediaDurationError("시퀀스 시작 프레임을 확인할 수 없습니다.")

    validate_target(info, target_seconds)
    output_ext = normalize_output_extension(Path(output_path).suffix)
    _validate_output_path(output_path, output_ext)
    validate_resize(resize, output_ext)
    pattern = input_pattern or info.sequence_pattern
    if not pattern:
        raise MediaDurationError("시퀀스 입력 패턴을 확인할 수 없습니다.")

    # input_pattern 은 extend_sequence 가 만든 임시 시퀀스이며, 출력과 같은 번호로 시작합니다.
    input_start = OUTPUT_START_FRAME if input_pattern else info.start_frame
    framerate = f"{info.fps:.6f}"
    cmd = [
        str(ffmpeg_bin or ffmpeg_path()),
        "-y",
        "-hide_banner",
        "-start_number",
        str(input_start),
        "-framerate",
        framerate,
        "-i",
        pattern,
        "-an",
    ]
    # 이미지(RGB·JPEG YUV) → 다른 포맷은 컬러 관리 모드로 매트릭스·범위를 지정합니다.
    filters = [build_resize_filter(resize)] if resize is not None else []
    color_filter_list, encode_args = _encode_plan(info, output_ext, None, managed=True, even=resize is None)
    filters += color_filter_list
    if filters:
        cmd.extend(["-vf", ",".join(filters)])
    cmd.extend(encode_args)
    cmd.extend(["-r", framerate])
    if output_ext in OUTPUT_SEQUENCE_EXTENSIONS:
        cmd.extend(["-start_number", str(OUTPUT_START_FRAME)])
    cmd.append(output_path)
    return cmd


def extend_media(
    info: MediaInfo,
    target_seconds: float,
    output_path: str | None = None,
    output_extension: str | None = None,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
    org: OrgInfo | None = None,
    fps_mode: str = FPS_MODE_FRAME,
) -> str:
    org_frames = org.frame_count if org is not None else None
    output = output_path or default_output_path(info, target_seconds, output_extension, resize, org_frames)
    if org is not None:
        return fit_to_org(info, org, output, fps_mode, ffmpeg_bin=ffmpeg_bin, resize=resize)
    output_ext = normalize_output_extension(Path(output).suffix)
    if info.media_type == "video":
        return extend_video(info, target_seconds, output, ffmpeg_bin=ffmpeg_bin, resize=resize)

    # 사이즈를 바꾸면 같은 포맷이어도 파일 복사가 아니라 ffmpeg 변환으로 처리합니다.
    if output_ext == normalize_output_extension(info.extension) and resize is None:
        return extend_sequence(info, target_seconds, output)
    return convert_extended_sequence(info, target_seconds, output, ffmpeg_bin=ffmpeg_bin, resize=resize)


def build_org_fit_command(
    info: MediaInfo,
    org: OrgInfo,
    output_path: str,
    fps_mode: str = FPS_MODE_FRAME,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> list[str]:
    """입력을 ORG 길이로 컷 편집해 ORG 프레임 수·FPS 로 출력하는 ffmpeg 명령을 만듭니다.

    입력을 앞에서부터 그대로 쓰고, ORG 보다 길면 뒤를 자르고 짧으면 마지막 프레임을 hold 합니다.
    전체 길이를 ORG 범위로 늘이거나 줄이지 않습니다. 이미지 시퀀스 출력은 ORG 첫 프레임 번호부터 저장합니다.

    Args:
        info: 입력 정보.
        org: ORG 플레이트 정보.
        output_path: 출력 경로.
        fps_mode: FPS 맞춤 방식. FPS_MODE_FRAME(컷 편집, 프레임 1:1) 또는 FPS_MODE_TIME(FPS 변환).
        ffmpeg_bin: ffmpeg 실행 파일.
        resize: 리사이즈 설정. None 이면 원본 크기.

    Raises:
        MediaDurationError: 출력 설정이 잘못됐을 때.
    """
    output_ext = normalize_output_extension(Path(output_path).suffix)
    _validate_output_path(output_path, output_ext)
    validate_resize(resize, output_ext)
    rate = ffmpeg_rate(org_output_fps(info, org))
    frames = org.frame_count

    filters = [build_resize_filter(resize)] if resize is not None else []
    # hold 는 ORG 프레임 수만큼 넉넉히 붙이고 -frames:v 로 정확히 자르므로, 모자란 만큼만 쓰입니다.
    hold = f"tpad=stop_mode=clone:stop={frames}"
    if fps_mode == FPS_MODE_TIME:
        # 시간 기준으로 프레임을 복제·생략해 FPS 를 바꾼 뒤 hold 합니다(입력·ORG FPS 정보가 정확해야 합니다).
        filters += [f"fps={rate}", hold]
    else:
        # 컷 편집: 프레임은 순서 그대로 두고, hold 까지 붙인 뒤 ORG FPS 간격으로 시간만 다시 매깁니다.
        # FPS 정보와 상관없이 입력 N번째 프레임 = 출력 N번째 프레임이 됩니다.
        filters += [hold, f"setpts=N/({rate})/TB"]

    cmd = [str(ffmpeg_bin or ffmpeg_path()), "-y", "-hide_banner"]
    if info.media_type == "sequence":
        if info.start_frame is None:
            raise MediaDurationError("시퀀스 시작 프레임을 확인할 수 없습니다.")
        # 이미지(RGB·JPEG YUV) → 다른 포맷은 컬러 관리 모드로 매트릭스·범위를 지정합니다.
        color_filter_list, encode_args = _encode_plan(info, output_ext, None, managed=True, even=resize is None)
        # 단일 이미지는 프레임 패턴이 아닌 파일 경로라 ffmpeg 가 -start_number 를 받지 않습니다.
        if "%" in info.path:
            cmd += ["-start_number", str(info.start_frame)]
        cmd += ["-framerate", f"{info.fps:.6f}"]
    else:
        # extend_video 와 같은 규칙: 같은 포맷이면 원본 코덱 유지, YUV 영상끼리는 컬러 값을 그대로 옮깁니다.
        color_filter_list, encode_args = _video_output_plan(info, output_ext, resize)
    filters += color_filter_list
    cmd += ["-i", info.path, "-an", "-vf", ",".join(filters)]
    cmd += encode_args
    cmd += ["-frames:v", str(frames), "-r", rate]
    if output_ext in OUTPUT_SEQUENCE_EXTENSIONS:
        cmd += ["-start_number", str(org.first)]
    cmd.append(output_path)
    return cmd


def fit_to_org(
    info: MediaInfo,
    org: OrgInfo,
    output_path: str,
    fps_mode: str = FPS_MODE_FRAME,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> str:
    """입력을 ORG 프레임 수·FPS 로 맞춰 출력합니다. 규칙은 build_org_fit_command 를 참고해 주세요."""
    cmd = build_org_fit_command(info, org, output_path, fps_mode, ffmpeg_bin=ffmpeg_bin, resize=resize)
    _run_ffmpeg(cmd, output_path)
    return output_path


def convert_extended_sequence(
    info: MediaInfo,
    target_seconds: float,
    output_path: str,
    ffmpeg_bin: str | None = None,
    resize: ResizeSpec | None = None,
) -> str:
    output_ext = normalize_output_extension(Path(output_path).suffix)
    _validate_output_path(output_path, output_ext)
    validate_resize(resize, output_ext)

    padding = info.padding or 4
    with tempfile.TemporaryDirectory(prefix="media_duration_hold_") as temp_dir:
        temp_pattern = str(Path(temp_dir) / f"hold.%0{padding}d{info.extension}")
        extend_sequence(info, target_seconds, temp_pattern)
        cmd = build_sequence_convert_command(
            info, target_seconds, output_path, input_pattern=temp_pattern, ffmpeg_bin=ffmpeg_bin, resize=resize
        )
        _run_ffmpeg(cmd, output_path)
    return output_path


def _run_ffmpeg(cmd: list[str], output_path: str) -> None:
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(cmd, capture_output=True, encoding="utf-8", check=True, **_SUBPROCESS_OPTIONS)
    except FileNotFoundError as exc:
        raise MediaDurationError(f"ffmpeg 실행 파일을 찾을 수 없습니다: {cmd[0]}") from exc
    except subprocess.CalledProcessError as exc:
        raise MediaDurationError(f"ffmpeg 처리 실패: {exc.stderr}") from exc


def extend_sequence(info: MediaInfo, target_seconds: float, output_pattern: str | None = None) -> str:
    if info.media_type != "sequence":
        raise MediaDurationError("시퀀스 입력만 이미지 복제를 수행할 수 있습니다.")
    if info.start_frame is None or info.padding is None or not info.sequence_pattern or not info.last_frame_path:
        raise MediaDurationError("시퀀스 정보를 확인할 수 없습니다.")

    target_frames = validate_target(info, target_seconds)
    output = output_pattern or default_output_path(info, target_seconds, info.extension)
    output_ext = normalize_output_extension(Path(output).suffix)
    _validate_output_path(output, output_ext)
    input_pattern = info.sequence_pattern
    # 번호를 1001 부터 새로 매기므로, 쓸 파일이 읽을 원본 프레임과 겹치면 아직 읽지 않은 원본을 덮어씁니다.
    sources = {
        _path_key(input_pattern % min(info.start_frame + offset, info.end_frame or info.start_frame + offset))
        for offset in range(target_frames)
    }
    sources.add(_path_key(info.last_frame_path))
    destinations = {_path_key(output % (OUTPUT_START_FRAME + offset)) for offset in range(target_frames)}
    if sources & destinations:
        raise MediaDurationError("출력 경로가 원본 시퀀스와 같습니다. 다른 경로를 지정하세요.")
    output_dir = Path(output).parent
    output_dir.mkdir(parents=True, exist_ok=True)

    first_output = None
    for offset in range(target_frames):
        frame = info.start_frame + offset
        source_frame = min(frame, info.end_frame or frame)
        source = input_pattern % source_frame
        if not os.path.isfile(source):
            source = info.last_frame_path
        destination = output % (OUTPUT_START_FRAME + offset)
        shutil.copy2(source, destination)
        first_output = first_output or destination

    return first_output or output


def _path_key(path: str) -> str:
    """같은 파일을 가리키는 경로가 같은 값이 되도록 정규화합니다(.., 대소문자, 구분자)."""
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _build_sequence_info(
    folder: str,
    prefix: str,
    sep: str,
    padding: int,
    ext: str,
    frames: Iterable[int],
    fps: float,
) -> MediaInfo:
    sorted_frames = sorted(set(frames))
    start = sorted_frames[0]
    end = sorted_frames[-1]
    pattern = str(Path(folder) / f"{prefix}{sep}%0{padding}d{ext}")
    stream = probe_image_stream(pattern % end)
    return MediaInfo(
        path=pattern,
        media_type="sequence",
        extension=ext,
        fps=float(fps),
        frame_count=len(sorted_frames),
        duration_seconds=len(sorted_frames) / float(fps),
        start_frame=start,
        end_frame=end,
        padding=padding,
        sequence_pattern=pattern,
        last_frame_path=pattern % end,
        **_stream_fields(stream),
    )


def _build_single_image_info(path: str, fps: float) -> MediaInfo:
    p = Path(path)
    pattern = str(p.with_name(f"{p.stem}.%04d{p.suffix.lower()}"))
    stream = probe_image_stream(path)
    return MediaInfo(
        path=path,
        media_type="sequence",
        extension=p.suffix.lower(),
        fps=float(fps),
        frame_count=1,
        duration_seconds=1 / float(fps),
        start_frame=1,
        end_frame=1,
        padding=4,
        sequence_pattern=pattern,
        last_frame_path=path,
        **_stream_fields(stream),
    )


def _stream_fields(stream: dict) -> dict:
    """ffprobe 스트림 정보에서 MediaInfo 의 크기·픽셀 포맷·컬러 필드를 꺼냅니다."""
    return {
        "width": _parse_int(stream.get("width")),
        "height": _parse_int(stream.get("height")),
        "pix_fmt": str(stream.get("pix_fmt") or ""),
        "color_space": str(stream.get("color_space") or ""),
        "color_range": str(stream.get("color_range") or ""),
    }


def _png_pixel_fmt(info: MediaInfo, output_ext: str) -> str | None:
    """PNG 출력의 픽셀 포맷. 원본이 8bit 를 넘으면 16bit PNG 로 저장합니다.

    알파는 컬러 관리 모드가 원본에 있을 때 붙입니다(rgb48be → rgba64be).

    Returns:
        str | None: 16bit PNG 면 "rgb48be"(PNG 인코더는 빅엔디안만 받음), 아니면 None(8bit 기본값).
    """
    if output_ext == ".png" and HIGH_BIT_PIX_FMT_RE.search(info.pix_fmt):
        return "rgb48be"
    return None


def _source_codec_spec(info: MediaInfo) -> dict | None:
    """원본 영상과 같은 코덱으로 인코딩할 코덱 사양을 만듭니다.

    ProRes·DNxHR 은 같은 프로파일, H.264·H.265 는 같은 픽셀 포맷(비트 깊이·크로마)으로 맞춥니다.
    ProRes 4444 계열은 원본에 알파가 있을 때만 알파 채널을 씁니다.

    Returns:
        dict | None: 코덱 사양. 맞출 수 없는 코덱·픽셀 포맷이면 None.
    """
    pix_fmt = info.pix_fmt
    if info.codec_name == "prores" and info.codec_profile in PRORES_SPECS:
        spec = dict(PRORES_SPECS[info.codec_profile])
        if not pix_fmt.startswith("yuva"):
            spec["pix_fmt"] = spec["pix_fmt"].replace("yuva", "yuv")
        return spec
    if info.codec_name == "dnxhd" and info.codec_profile in DNXHR_SPECS:
        return dict(DNXHR_SPECS[info.codec_profile])
    if info.codec_name == "h264":
        if pix_fmt.startswith("gbr"):
            # libx264rgb 무손실 RGB 로 만든 원본
            return dict(H264_LOSSLESS_RGB_SPEC)
        if pix_fmt in X264_PROFILES:
            return {**H264_HIGH_DELIVERY_SPEC, "pix_fmt": pix_fmt, "profile": X264_PROFILES[pix_fmt]}
    if info.codec_name == "hevc" and pix_fmt in X265_PROFILES:
        return {**H265_MAIN10_SPEC, "pix_fmt": pix_fmt, "profile": X265_PROFILES[pix_fmt]}
    return None


def _video_output_plan(info: MediaInfo, output_ext: str, resize: ResizeSpec | None) -> tuple[list[str], list[str]]:
    """영상 입력의 (뒤에 붙일 필터, 인코딩 인자)를 정합니다.

    같은 포맷으로 내보낼 때는 원본 코덱을 유지하고, 알 수 없는 코덱이면 포맷 기본 사양을 씁니다.
    YUV 영상끼리는 원본 값·컬러 태그를 그대로 옮기고(HDR 포함),
    RGB↔YUV 변환이 끼면 컬러 관리 모드로 원본 매트릭스·BT.709 출력을 지정합니다.
    """
    codec_spec = _source_codec_spec(info) if output_ext == info.extension else None
    yuv_to_yuv = output_ext in OUTPUT_VIDEO_EXTENSIONS and info.pix_fmt.startswith(("yuv", "nv"))
    return _encode_plan(info, output_ext, codec_spec, managed=not yuv_to_yuv, even=resize is None)


def _encode_plan(
    info: MediaInfo,
    output_ext: str,
    codec_spec: dict | None,
    managed: bool,
    even: bool,
) -> tuple[list[str], list[str]]:
    """리사이즈·tpad 뒤에 붙일 필터와 인코딩 인자를 만듭니다.

    Args:
        info: 입력 정보.
        output_ext: 정규화된 출력 확장자.
        codec_spec: MOV·MP4 코덱 사양. None 이면 포맷 기본값.
        managed: 컬러 관리 모드 여부.
        even: 4:2:0 출력일 때 짝수 보정을 넣을지 여부. 리사이즈는 validate_resize 에서
            영상 출력의 짝수 크기를 강제하므로 짝수 보정을 겹쳐 쓰지 않습니다.
    """
    even_scale = even and needs_even_scale(output_ext, codec_spec)
    png_fmt = _png_pixel_fmt(info, output_ext)
    if not managed:
        filters = [EVEN_SCALE_FILTER] if even_scale else []
        return filters, output_encode_args(output_ext, codec_spec, pix_fmt=png_fmt)
    target = target_pix_fmt(output_ext, codec_spec, info.pix_fmt, png_fmt)
    source_stream = {"pix_fmt": info.pix_fmt, "color_space": info.color_space, "color_range": info.color_range}
    filters = color_filters(target, source_stream, even_scale=even_scale)
    return filters, output_encode_args(output_ext, codec_spec, pix_fmt=target, color_tags=is_yuv_video_fmt(target))


def _validate_output_path(output: str, output_ext: str) -> None:
    has_frame_pattern = "%" in output
    if output_ext in OUTPUT_SEQUENCE_EXTENSIONS and not has_frame_pattern:
        raise MediaDurationError("이미지 시퀀스 출력 경로에는 %04d 같은 프레임 패턴이 필요합니다.")
    if output_ext in OUTPUT_VIDEO_EXTENSIONS and has_frame_pattern:
        raise MediaDurationError("영상 출력 경로에는 프레임 패턴을 사용할 수 없습니다.")


def _sequence_stem(pattern: Path) -> str:
    match = re.match(r"^(.*?)([._])%0?\d+d$", pattern.stem)
    if match:
        return match.group(1)
    return pattern.stem


def _parse_rate(value: str | None) -> float:
    if not value or value == "0/0":
        return 0.0
    if "/" in value:
        numerator, denominator = value.split("/", 1)
        try:
            return float(numerator) / float(denominator)
        except (TypeError, ValueError, ZeroDivisionError):
            return 0.0
    return _parse_float(value)


def _parse_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _parse_int(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def warmup_ffprobe(ffprobe_bin: str | None = None) -> None:
    ffprobe_bin = ffprobe_bin or ffprobe_path()
    try:
        subprocess.run(
            [str(ffprobe_bin), "-version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            **_SUBPROCESS_OPTIONS,
        )
    except OSError:
        return


def _format_seconds_for_name(seconds: float) -> str:
    text = f"{seconds:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", "p")
