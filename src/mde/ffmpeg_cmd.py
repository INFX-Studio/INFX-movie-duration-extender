"""출력 포맷별 ffmpeg 인코딩 인자와 컬러 관리 필터."""

from __future__ import annotations

import re

# Apple ProRes (ffprobe profile 이름 → 코덱 사양). 4:4:4:4 계열은 yuva444p10le, 4:2:2 계열은 yuv422p10le.
# vendor apl0 를 명시해 Apple 호환으로 인코딩합니다. 비트레이트는 프로파일 기본값(Apple 규격 수준)을 씁니다.
PRORES_SPECS = {
    'Proxy': {'codec': 'prores_ks', 'profile': 0, 'pix_fmt': 'yuv422p10le', 'vendor': 'apl0'},
    'LT': {'codec': 'prores_ks', 'profile': 1, 'pix_fmt': 'yuv422p10le', 'vendor': 'apl0'},
    'Standard': {'codec': 'prores_ks', 'profile': 2, 'pix_fmt': 'yuv422p10le', 'vendor': 'apl0'},
    'HQ': {'codec': 'prores_ks', 'profile': 3, 'pix_fmt': 'yuv422p10le', 'vendor': 'apl0'},
    '4444': {'codec': 'prores_ks', 'profile': 4, 'pix_fmt': 'yuva444p10le', 'vendor': 'apl0'},
    'XQ': {'codec': 'prores_ks', 'profile': 5, 'pix_fmt': 'yuva444p10le', 'vendor': 'apl0'},
}

# Apple ProRes 4:2:2 HQ (MOV 출력 기본값)
PRORES_HQ_SPEC = PRORES_SPECS['HQ']

# Avid DNxHR (ffprobe profile 이름 → 코덱 사양). FFmpeg dnxhd 인코더는 12-bit 를 지원하지 않아 444·HQX 도 10-bit 입니다.
DNXHR_SPECS = {
    'DNXHR LB': {'codec': 'dnxhd', 'profile': 'dnxhr_lb', 'pix_fmt': 'yuv422p'},
    'DNXHR SQ': {'codec': 'dnxhd', 'profile': 'dnxhr_sq', 'pix_fmt': 'yuv422p'},
    'DNXHR HQ': {'codec': 'dnxhd', 'profile': 'dnxhr_hq', 'pix_fmt': 'yuv422p'},
    'DNXHR HQX': {'codec': 'dnxhd', 'profile': 'dnxhr_hqx', 'pix_fmt': 'yuv422p10le'},
    'DNXHR 444': {'codec': 'dnxhd', 'profile': 'dnxhr_444', 'pix_fmt': 'yuv444p10le'},
}

# H.264 무손실 RGB (libx264rgb 로 만든 원본을 같은 방식으로 다시 인코딩할 때)
H264_LOSSLESS_RGB_SPEC = {'codec': 'libx264rgb', 'crf': 0, 'pix_fmt': 'rgb24'}

# 배포용 H.264 High (MP4 출력 기본값)
H264_HIGH_DELIVERY_SPEC = {
    'codec': 'libx264',
    'profile': 'high',
    'preset': 'veryslow',
    'crf': 17,
    'pix_fmt': 'yuv420p',
}

# H.265 Main10 4:2:0 10-bit. B프레임을 끄고, QuickTime·macOS 재생 호환을 위해 hvc1 태그를 붙입니다.
H265_MAIN10_SPEC = {
    'codec': 'libx265',
    'profile': 'main10',
    'preset': 'medium',
    'crf': 18,
    'pix_fmt': 'yuv420p10le',
    'extra': ['-x265-params', 'bframes=0:ref=1', '-tag:v', 'hvc1'],
}

# 원본 픽셀 포맷(비트 깊이·크로마) → 인코더 프로파일. 여기 없는 포맷은 포맷 기본 사양을 씁니다.
X264_PROFILES = {
    'yuv420p': 'high',
    'yuvj420p': 'high',
    'yuv420p10le': 'high10',
    'yuv422p': 'high422',
    'yuv422p10le': 'high422',
    'yuv444p': 'high444',
    'yuv444p10le': 'high444',
}
X265_PROFILES = {
    'yuv420p': 'main',
    'yuv420p10le': 'main10',
    'yuv422p10le': 'main422-10',
    'yuv444p': 'main444-8',
    'yuv444p10le': 'main444-10',
}

# 8bit 를 넘는 픽셀 포맷 (yuv422p10le, rgb48be, rgba64be, gray16be 등)
HIGH_BIT_PIX_FMT_RE = re.compile(r'(1[0-6]|32|48|64)(le|be)$')

# yuv420p 는 홀수 해상도를 허용하지 않으므로 가로/세로를 짝수로 맞춥니다.
EVEN_SCALE_FILTER = 'scale=trunc(iw/2)*2:trunc(ih/2)*2'
_EVEN_SCALE_OPTS = 'w=trunc(iw/2)*2:h=trunc(ih/2)*2'
_EVEN_PIX_FMTS = ('yuv420p', 'yuv420p10le')

# 이미지 시퀀스 출력의 기본 픽셀 포맷과 포맷별 인자
_IMAGE_FORMATS = {
    '.png': (['-c:v', 'png'], 'rgb24', ['-compression_level', '2', '-f', 'image2']),
    '.jpg': (['-c:v', 'mjpeg'], 'yuvj420p', ['-q:v', '1', '-f', 'image2']),
}

# ---------------------------------------------------------------------------
# 컬러 관리 모드
#
# ffmpeg 는 YUV↔RGB 매트릭스를 지정하지 않으면 BT.601 로 변환하므로
# 입력은 원본 매트릭스, 출력은 BT.709 매트릭스를 명시합니다.
# ---------------------------------------------------------------------------
# ffprobe color_space → scale 필터 in_color_matrix 값
SCALE_MATRIX = {
    'bt709': 'bt709',
    'smpte170m': 'smpte170m',
    'bt470bg': 'bt470',
    'bt2020nc': 'bt2020',
    'bt2020c': 'bt2020',
    'fcc': 'fcc',
    'smpte240m': 'smpte240m',
}
ALPHA_PIX_FMT = re.compile(r'^(yuva|gbrap|rgba|bgra|argb|abgr|ya)')
# 알파가 있는 입력일 때 쓸 출력 픽셀 포맷
ALPHA_PIX_FMT_VARIANT = {'rgb24': 'rgba', 'rgb48le': 'rgba64le', 'rgb48be': 'rgba64be'}
BT709_COLOR_TAGS = ['-colorspace', 'bt709', '-color_range', 'tv']

_SPEC_OPTIONS = (
    ('codec', '-c:v'),
    ('profile', '-profile:v'),
    ('preset', '-preset'),
    ('crf', '-crf'),
    ('qscale', '-q:v'),
    ('bitrate', '-b:v'),
    ('pix_fmt', '-pix_fmt'),
    ('vendor', '-vendor'),
    ('bits_per_mb', '-bits_per_mb'),
)


def build_codec_args(spec: dict) -> list[str]:
    """코덱 사양 dict 를 ffmpeg 인자 리스트로 바꿉니다. ``extra`` 는 끝에 그대로 덧붙입니다."""
    args: list[str] = []
    for key, option in _SPEC_OPTIONS:
        if key in spec:
            args += [option, str(spec[key])]
    if 'extra' in spec:
        args += list(spec['extra'])
    return args


def default_codec_spec(ext: str) -> dict | None:
    """MOV·MP4 출력의 기본 코덱 사양. 이미지 시퀀스는 None 입니다."""
    if ext == '.mov':
        return PRORES_HQ_SPEC
    if ext == '.mp4':
        return H264_HIGH_DELIVERY_SPEC
    return None


def output_encode_args(
    ext: str,
    codec_spec: dict | None = None,
    pix_fmt: str | None = None,
    color_tags: bool = False,
) -> list[str]:
    """출력 확장자에 맞는 코덱·포맷 인자를 반환합니다.

    Args:
        ext: 정규화된 출력 확장자.
        codec_spec: MOV·MP4 의 코덱 사양. None 이면 포맷 기본값을 씁니다.
        pix_fmt: 픽셀 포맷. None 이면 코덱 사양 또는 포맷 기본값을 씁니다.
        color_tags: BT.709 매트릭스·limited 범위 태그를 기록할지 여부.

    Raises:
        ValueError: 지원하지 않는 출력 확장자일 때.
    """
    tags = BT709_COLOR_TAGS if color_tags else []
    if ext in ('.mov', '.mp4'):
        spec = codec_spec or default_codec_spec(ext)
        if pix_fmt:
            spec = {**spec, 'pix_fmt': pix_fmt}
        args = build_codec_args(spec) + tags
        if ext == '.mp4':
            args += ['-movflags', '+faststart']
        return args
    if ext in _IMAGE_FORMATS:
        video_args, default_pix_fmt, extra_args = _IMAGE_FORMATS[ext]
        return video_args + ['-pix_fmt', pix_fmt or default_pix_fmt] + tags + extra_args
    raise ValueError(f'지원하지 않는 출력 확장자입니다: {ext}')


def needs_even_scale(ext: str, codec_spec: dict | None = None) -> bool:
    """4:2:0(yuv420p / yuv420p10le) 인코딩이라 가로·세로를 짝수로 맞춰야 하는지 돌려줍니다."""
    spec = codec_spec or default_codec_spec(ext)
    return bool(spec) and spec.get('pix_fmt') in _EVEN_PIX_FMTS


def has_alpha(pix_fmt: str) -> bool:
    return bool(ALPHA_PIX_FMT.match(pix_fmt or ''))


def is_yuv_video_fmt(pix_fmt: str) -> bool:
    """BT.709 로 변환·태그할 YUV 영상 포맷인지 돌려줍니다. yuvj(JPEG)는 BT.601 full range 가 표준이라 제외합니다."""
    return pix_fmt.startswith('yuv') and not pix_fmt.startswith('yuvj')


def target_pix_fmt(ext: str, codec_spec: dict | None, source_pix_fmt: str, image_pix_fmt: str | None = None) -> str:
    """컬러 관리 모드에서 인코더에 넘길 픽셀 포맷. 알파는 원본에 있을 때만 유지합니다.

    Args:
        ext: 정규화된 출력 확장자.
        codec_spec: MOV·MP4 의 코덱 사양. None 이면 포맷 기본값.
        source_pix_fmt: 원본 픽셀 포맷.
        image_pix_fmt: 이미지 시퀀스 출력의 픽셀 포맷 오버라이드(예: 16-bit PNG ``rgb48be``).
    """
    alpha = has_alpha(source_pix_fmt)
    if ext in ('.mov', '.mp4'):
        pix_fmt = (codec_spec or default_codec_spec(ext)).get('pix_fmt', '')
        # ProRes 4444 등 알파 포맷이라도 입력에 알파가 없으면 알파 없이 인코딩합니다.
        if pix_fmt.startswith('yuva') and not alpha:
            return 'yuv' + pix_fmt[4:]
        return pix_fmt
    pix_fmt = image_pix_fmt or _IMAGE_FORMATS[ext][1]
    return ALPHA_PIX_FMT_VARIANT.get(pix_fmt, pix_fmt) if alpha else pix_fmt


def color_filters(target: str, source_stream: dict, even_scale: bool = False) -> list[str]:
    """컬러 관리 모드의 필터 체인을 만듭니다.

    YUV 입력은 원본 매트릭스·범위로 읽고, YUV 영상 출력은 BT.709 매트릭스·limited 범위로 변환한 뒤
    출력 픽셀 포맷으로 바꿉니다.

    Args:
        target: 출력 픽셀 포맷(target_pix_fmt 결과).
        source_stream: 원본 스트림 정보(pix_fmt, color_space, color_range). 모르는 값은 빈 문자열.
        even_scale: 4:2:0 출력이라 가로·세로를 짝수로 맞출지 여부.
    """
    source_pix_fmt = source_stream.get('pix_fmt') or ''
    scale_opts = []
    if even_scale:
        scale_opts.append(_EVEN_SCALE_OPTS)
    if source_pix_fmt.startswith(('yuv', 'nv')):
        is_jpeg = source_pix_fmt.startswith('yuvj')
        matrix = SCALE_MATRIX.get(source_stream.get('color_space'), 'bt601' if is_jpeg else 'bt709')
        color_range = source_stream.get('color_range')
        if color_range not in ('tv', 'pc'):
            color_range = 'pc' if is_jpeg else 'tv'
        scale_opts.append(f'in_color_matrix={matrix}:in_range={color_range}')
    if is_yuv_video_fmt(target):
        scale_opts.append('out_color_matrix=bt709:out_range=tv')
    filters = ['scale=' + ':'.join(scale_opts)] if scale_opts else []
    filters.append(f'format={target}')
    return filters
