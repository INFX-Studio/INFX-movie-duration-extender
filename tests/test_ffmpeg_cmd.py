"""ffmpeg 명령 조립 테스트."""

from __future__ import annotations

from pathlib import Path

import pytest

from mde import core, ffmpeg_cmd
from mde.core import MediaInfo

PRORES_HQ = ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le', '-vendor', 'apl0']
H264_DELIVERY = ['-c:v', 'libx264', '-profile:v', 'high', '-preset', 'veryslow', '-crf', '17', '-pix_fmt', 'yuv420p']
BT709_TAGS = ['-colorspace', 'bt709', '-color_range', 'tv']


def _video_info(pix_fmt: str = 'yuv422p10le', **kwargs) -> MediaInfo:
    defaults = {
        'path': '/data/shot.mov', 'media_type': 'video', 'extension': '.mov', 'fps': 24.0, 'frame_count': 48,
        'duration_seconds': 2.0, 'pix_fmt': pix_fmt,
    }
    return MediaInfo(**{**defaults, **kwargs})


def test_output_encode_args():
    assert ffmpeg_cmd.output_encode_args('.mov') == PRORES_HQ
    assert ffmpeg_cmd.output_encode_args('.mp4') == H264_DELIVERY + ['-movflags', '+faststart']
    assert ffmpeg_cmd.output_encode_args('.png') == [
        '-c:v', 'png', '-pix_fmt', 'rgb24', '-compression_level', '2', '-f', 'image2',
    ]
    assert ffmpeg_cmd.output_encode_args('.jpg') == ['-c:v', 'mjpeg', '-pix_fmt', 'yuvj420p', '-q:v', '1', '-f', 'image2']
    with pytest.raises(ValueError):
        ffmpeg_cmd.output_encode_args('.exr')


def test_output_encode_args_overrides_and_color_tags():
    spec = ffmpeg_cmd.PRORES_SPECS['4444']
    assert ffmpeg_cmd.output_encode_args('.mov', spec, pix_fmt='yuv444p10le', color_tags=True) == (
        ['-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuv444p10le', '-vendor', 'apl0'] + BT709_TAGS
    )
    assert ffmpeg_cmd.output_encode_args('.png', pix_fmt='rgb48be')[:4] == ['-c:v', 'png', '-pix_fmt', 'rgb48be']
    assert ffmpeg_cmd.output_encode_args('.mp4', color_tags=True)[-6:] == BT709_TAGS + ['-movflags', '+faststart']


def test_build_codec_args_handles_flova_keys():
    assert ffmpeg_cmd.build_codec_args(ffmpeg_cmd.H265_MAIN10_SPEC) == [
        '-c:v', 'libx265', '-profile:v', 'main10', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p10le',
        '-x265-params', 'bframes=0:ref=1', '-tag:v', 'hvc1',
    ]
    assert ffmpeg_cmd.build_codec_args({'codec': 'mpeg4', 'qscale': 2, 'bitrate': '36M'}) == [
        '-c:v', 'mpeg4', '-q:v', '2', '-b:v', '36M',
    ]
    assert 'bits_per_mb' not in ffmpeg_cmd.PRORES_HQ_SPEC


def test_codec_spec_tables_match_flova():
    assert {name: spec['profile'] for name, spec in ffmpeg_cmd.PRORES_SPECS.items()} == {
        'Proxy': 0, 'LT': 1, 'Standard': 2, 'HQ': 3, '4444': 4, 'XQ': 5,
    }
    assert ffmpeg_cmd.PRORES_SPECS['XQ']['pix_fmt'] == 'yuva444p10le'
    assert ffmpeg_cmd.DNXHR_SPECS['DNXHR 444'] == {'codec': 'dnxhd', 'profile': 'dnxhr_444', 'pix_fmt': 'yuv444p10le'}
    assert ffmpeg_cmd.DNXHR_SPECS['DNXHR HQX']['pix_fmt'] == 'yuv422p10le'
    assert ffmpeg_cmd.DNXHR_SPECS['DNXHR LB']['pix_fmt'] == 'yuv422p'
    assert ffmpeg_cmd.H264_LOSSLESS_RGB_SPEC == {'codec': 'libx264rgb', 'crf': 0, 'pix_fmt': 'rgb24'}


def test_needs_even_scale_follows_codec_pix_fmt():
    assert ffmpeg_cmd.needs_even_scale('.mp4')
    assert not ffmpeg_cmd.needs_even_scale('.mov')
    assert not ffmpeg_cmd.needs_even_scale('.png')
    assert ffmpeg_cmd.needs_even_scale('.mp4', ffmpeg_cmd.H265_MAIN10_SPEC)
    assert not ffmpeg_cmd.needs_even_scale('.mp4', ffmpeg_cmd.H264_LOSSLESS_RGB_SPEC)


def test_target_pix_fmt_keeps_alpha_only_when_source_has_it():
    xq = ffmpeg_cmd.PRORES_SPECS['XQ']
    assert ffmpeg_cmd.target_pix_fmt('.mov', xq, 'rgb24') == 'yuv444p10le'
    assert ffmpeg_cmd.target_pix_fmt('.mov', xq, 'rgba') == 'yuva444p10le'
    assert ffmpeg_cmd.target_pix_fmt('.png', None, 'rgba') == 'rgba'
    assert ffmpeg_cmd.target_pix_fmt('.png', None, 'rgba64be', 'rgb48be') == 'rgba64be'
    assert ffmpeg_cmd.target_pix_fmt('.png', None, 'rgb48be', 'rgb48be') == 'rgb48be'
    assert ffmpeg_cmd.target_pix_fmt('.jpg', None, 'yuva420p') == 'yuvj420p'


def test_color_filters():
    yuv_source = {'pix_fmt': 'yuv422p10le', 'color_space': 'bt709', 'color_range': 'tv'}
    assert ffmpeg_cmd.color_filters('rgb24', yuv_source) == [
        'scale=in_color_matrix=bt709:in_range=tv', 'format=rgb24',
    ]
    # 매트릭스·범위를 모르면 일반 YUV 는 BT.709 limited, JPEG YUV 는 BT.601 full 로 봅니다.
    assert ffmpeg_cmd.color_filters('rgb24', {'pix_fmt': 'yuvj420p'}) == [
        'scale=in_color_matrix=bt601:in_range=pc', 'format=rgb24',
    ]
    assert ffmpeg_cmd.color_filters('yuv420p', {'pix_fmt': 'rgb24'}, even_scale=True) == [
        'scale=w=trunc(iw/2)*2:h=trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv', 'format=yuv420p',
    ]
    assert ffmpeg_cmd.color_filters('yuv422p10le', {'pix_fmt': 'yuv420p', 'color_space': 'bt470bg'}) == [
        'scale=in_color_matrix=bt470:in_range=tv:out_color_matrix=bt709:out_range=tv', 'format=yuv422p10le',
    ]
    assert ffmpeg_cmd.color_filters('rgb24', {'pix_fmt': 'rgb24'}) == ['format=rgb24']


def test_video_to_mov_command_keeps_yuv_values():
    cmd = core.build_video_extend_command(_video_info(), 10.0, '/data/out.mov', ffmpeg_bin='ffmpeg')
    assert cmd == (
        ['ffmpeg', '-y', '-hide_banner', '-i', '/data/shot.mov', '-an']
        + ['-vf', 'tpad=stop_mode=clone:stop_duration=8.000000', '-t', '10.000000']
        + PRORES_HQ
        + ['/data/out.mov']
    )


def test_video_with_unknown_pix_fmt_uses_color_management():
    cmd = core.build_video_extend_command(_video_info(pix_fmt=''), 10.0, '/data/out.mov', ffmpeg_bin='ffmpeg')
    vf = cmd[cmd.index('-vf') + 1]
    assert vf == (
        'tpad=stop_mode=clone:stop_duration=8.000000,'
        'scale=out_color_matrix=bt709:out_range=tv,format=yuv422p10le'
    )
    assert cmd[-5:-1] == BT709_TAGS


def test_video_to_mp4_command_keeps_even_scale_with_tpad():
    cmd = core.build_video_extend_command(_video_info(), 10.0, '/data/out.mp4', ffmpeg_bin='ffmpeg')
    assert cmd.count('-vf') == 1
    vf = cmd[cmd.index('-vf') + 1]
    assert vf == 'tpad=stop_mode=clone:stop_duration=8.000000,scale=trunc(iw/2)*2:trunc(ih/2)*2'
    assert cmd[-3:] == ['-movflags', '+faststart', '/data/out.mp4']


def test_video_to_png_sequence_starts_at_1001():
    cmd = core.build_video_extend_command(_video_info(), 10.0, '/data/out/shot.%04d.png', ffmpeg_bin='ffmpeg')
    assert cmd[-3:] == ['-start_number', '1001', '/data/out/shot.%04d.png']
    vf = cmd[cmd.index('-vf') + 1]
    assert vf.endswith('scale=in_color_matrix=bt709:in_range=tv,format=rgb48be')
    assert cmd[cmd.index('-pix_fmt') + 1] == 'rgb48be'


@pytest.mark.parametrize(
    'codec_name, profile, pix_fmt, expected',
    [
        ('prores', 'HQ', 'yuv422p10le', ffmpeg_cmd.PRORES_SPECS['HQ']),
        ('prores', 'LT', 'yuv422p10le', ffmpeg_cmd.PRORES_SPECS['LT']),
        ('prores', '4444', 'yuva444p10le', ffmpeg_cmd.PRORES_SPECS['4444']),
        ('prores', 'XQ', 'yuv444p12le', {**ffmpeg_cmd.PRORES_SPECS['XQ'], 'pix_fmt': 'yuv444p10le'}),
        ('dnxhd', 'DNXHR HQX', 'yuv422p10le', ffmpeg_cmd.DNXHR_SPECS['DNXHR HQX']),
        ('h264', 'High', 'gbrp', ffmpeg_cmd.H264_LOSSLESS_RGB_SPEC),
        ('h264', 'High 10', 'yuv420p10le', {**ffmpeg_cmd.H264_HIGH_DELIVERY_SPEC, 'profile': 'high10', 'pix_fmt': 'yuv420p10le'}),
        ('hevc', 'Main', 'yuv420p', {**ffmpeg_cmd.H265_MAIN10_SPEC, 'profile': 'main', 'pix_fmt': 'yuv420p'}),
        ('hevc', 'Main 4:2:2 10', 'yuv422p10le', {**ffmpeg_cmd.H265_MAIN10_SPEC, 'profile': 'main422-10', 'pix_fmt': 'yuv422p10le'}),
        ('h264', 'High', 'nv12', None),
        ('mpeg4', 'Simple', 'yuv420p', None),
    ],
)
def test_source_codec_spec(codec_name, profile, pix_fmt, expected):
    info = _video_info(pix_fmt=pix_fmt, codec_name=codec_name, codec_profile=profile)
    assert core._source_codec_spec(info) == expected


def test_same_format_video_keeps_source_codec():
    info = _video_info(codec_name='prores', codec_profile='LT')
    cmd = core.build_video_extend_command(info, 10.0, '/data/out.mov', ffmpeg_bin='ffmpeg')
    assert cmd[cmd.index('-profile:v') + 1] == '1'
    # 다른 포맷으로 내보낼 때는 원본 코덱을 따르지 않습니다.
    cmd = core.build_video_extend_command(info, 10.0, '/data/out.mp4', ffmpeg_bin='ffmpeg')
    assert cmd[cmd.index('-c:v') + 1] == 'libx264'


def test_sequence_convert_command(tmp_path):
    for frame in range(1001, 1004):
        (tmp_path / f'shot.{frame}.png').write_bytes(b'x')
    info = core.analyze_sequence_file(str(tmp_path / 'shot.1001.png'), fps=24.0)
    out = str(tmp_path / 'out.mp4')
    cmd = core.build_sequence_convert_command(info, 10.0, out, input_pattern='/tmp/hold.%04d.png', ffmpeg_bin='ffmpeg')
    assert cmd == (
        ['ffmpeg', '-y', '-hide_banner', '-start_number', '1001', '-framerate', '24.000000']
        + ['-i', '/tmp/hold.%04d.png', '-an', '-vf']
        + ['scale=w=trunc(iw/2)*2:h=trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv,format=yuv420p']
        + H264_DELIVERY
        + BT709_TAGS
        + ['-movflags', '+faststart', '-r', '24.000000', out]
    )


def test_sequence_convert_to_png_numbers_from_1001(tmp_path):
    # 입력이 1번부터여도 extend_sequence 가 만든 임시 시퀀스와 출력은 1001번부터입니다.
    for frame in range(1, 4):
        (tmp_path / f'shot.{frame:04d}.png').write_bytes(b'x')
    info = core.analyze_sequence_file(str(tmp_path / 'shot.0001.png'), fps=24.0)
    out = str(tmp_path / 'out' / 'shot.%04d.jpg')
    cmd = core.build_sequence_convert_command(info, 1.0, out, input_pattern='/tmp/hold.%04d.png', ffmpeg_bin='ffmpeg')
    assert cmd[3:5] == ['-start_number', '1001']
    assert cmd[-3:] == ['-start_number', '1001', out]


def test_resolve_binaries_frozen(monkeypatch, tmp_path):
    from mde import ffmpeg_bin

    monkeypatch.setattr(ffmpeg_bin.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(ffmpeg_bin.sys, '_MEIPASS', str(tmp_path), raising=False)
    monkeypatch.setattr(ffmpeg_bin, 'EXE_SUFFIX', '')
    assert ffmpeg_bin.ffmpeg_path() == str(Path(tmp_path) / 'ffmpeg' / 'ffmpeg')
    assert ffmpeg_bin.ffprobe_path() == str(Path(tmp_path) / 'ffmpeg' / 'ffprobe')
