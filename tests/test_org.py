"""ORG 맞춤(프레임 수·FPS)과 ffprobe 컬러 정보 관련 core 테스트."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from mde import core
from mde.core import FPS_MODE_FRAME, FPS_MODE_TIME, MediaInfo, OrgInfo, ResizeSpec

ORG = OrgInfo(shot_code='SH010', source='SH010_org_v002', first=1001, last=1125, fps=24.0)


def _video_info(path: str = '/data/shot.mov', fps: float = 24.0, frames: int = 48, **kwargs) -> MediaInfo:
    defaults = {
        'path': path, 'media_type': 'video', 'extension': Path(path).suffix.lower(), 'fps': fps,
        'frame_count': frames, 'duration_seconds': frames / fps, 'width': 1920, 'height': 1080,
        'pix_fmt': 'yuv422p10le', 'codec_name': 'prores', 'codec_profile': 'HQ',
    }
    return MediaInfo(**{**defaults, **kwargs})


def _make_sequence(folder: Path, count: int = 3) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for frame in range(1, 1 + count):
        (folder / f'plate.{frame:04d}.png').write_bytes(b'x')


def test_org_info_frame_count_and_output_fps():
    assert ORG.frame_count == 125
    info = _video_info(fps=30.0)
    assert core.org_output_fps(info, ORG) == 24.0
    assert core.org_output_fps(info, OrgInfo('SH010', 'v', 1, 10)) == 30.0


@pytest.mark.parametrize(
    'fps, expected', [(23.976, '24000/1001'), (29.97, '30000/1001'), (59.94, '60000/1001'), (24.0, '24'), (25.0, '25')]
)
def test_ffmpeg_rate(fps, expected):
    assert core.ffmpeg_rate(fps) == expected


def test_default_output_path_with_org_tag():
    data = Path('/data')
    info = _video_info(str(data / 'shot.mov'))
    assert core.default_output_path(info, 10.0, org_frames=125) == str(data / 'shot_org125f.mov')
    assert core.default_output_path(info, 10.0, '.mov', ResizeSpec(1280, 720), 125) == str(
        data / 'shot_org125f_1280x720.mov'
    )
    assert core.default_output_path(info, 10.0, '.png', org_frames=125) == str(
        data / 'shot_org125f' / 'shot.%04d.png'
    )


def test_org_fit_command_frame_mode_video():
    cmd = core.build_org_fit_command(_video_info(), ORG, '/data/out.mov', ffmpeg_bin='ffmpeg')
    assert cmd == (
        ['ffmpeg', '-y', '-hide_banner', '-i', '/data/shot.mov', '-an']
        + ['-vf', 'tpad=stop_mode=clone:stop=125,setpts=N/(24)/TB']
        + ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le', '-vendor', 'apl0']
        + ['-frames:v', '125', '-r', '24', '/data/out.mov']
    )


def test_org_fit_command_time_mode_with_resize_and_ntsc_fps():
    org = OrgInfo('SH010', 'SH010_org_v001', 1001, 1100, 23.976)
    cmd = core.build_org_fit_command(
        _video_info(), org, '/data/out.mov', FPS_MODE_TIME, ffmpeg_bin='ffmpeg', resize=ResizeSpec(1280, 720)
    )
    vf = cmd[cmd.index('-vf') + 1]
    assert vf == core.build_resize_filter(ResizeSpec(1280, 720)) + ',fps=24000/1001,tpad=stop_mode=clone:stop=100'
    assert cmd[-5:] == ['-frames:v', '100', '-r', '24000/1001', '/data/out.mov']


def test_org_fit_command_sequence_input_to_png_starts_at_org_first(tmp_path):
    _make_sequence(tmp_path)
    info = core.analyze_sequence_file(str(tmp_path / 'plate.0001.png'), fps=25.0)
    out = str(tmp_path / 'out' / 'plate.%04d.png')
    cmd = core.build_org_fit_command(info, ORG, out, FPS_MODE_FRAME, ffmpeg_bin='ffmpeg')
    assert cmd[:9] == [
        'ffmpeg', '-y', '-hide_banner', '-start_number', '1', '-framerate', '25.000000', '-i', info.sequence_pattern,
    ]
    vf = cmd[cmd.index('-vf') + 1]
    assert vf == 'tpad=stop_mode=clone:stop=125,setpts=N/(24)/TB,format=rgb24'
    assert cmd[-7:] == ['-frames:v', '125', '-r', '24', '-start_number', '1001', out]


def test_org_fit_command_validates_output(tmp_path):
    with pytest.raises(core.MediaDurationError):
        core.build_org_fit_command(_video_info(), ORG, '/data/out.png', ffmpeg_bin='ffmpeg')
    with pytest.raises(core.MediaDurationError):
        core.build_org_fit_command(
            _video_info(), ORG, '/data/out.mp4', ffmpeg_bin='ffmpeg', resize=ResizeSpec(1281, 720)
        )


def test_extend_media_with_org_runs_org_fit(monkeypatch):
    calls = []
    monkeypatch.setattr(core, '_run_ffmpeg', lambda cmd, output: calls.append((cmd, output)))
    info = _video_info('/data/shot.mov', frames=200)
    output = core.extend_media(info, 1.0, org=ORG, fps_mode=FPS_MODE_TIME, ffmpeg_bin='ffmpeg')
    assert output == str(Path('/data') / 'shot_org125f.mov')
    cmd, run_output = calls[0]
    assert run_output == output
    assert 'fps=24' in cmd[cmd.index('-vf') + 1]


def _fake_run(stdout: str):
    def run(cmd, **kwargs):
        return core.subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr='')

    return run


def test_probe_video_reads_codec_and_color(monkeypatch):
    stream = {
        'r_frame_rate': '24/1', 'duration': '2.0', 'width': 1920, 'height': 1080, 'codec_name': 'prores',
        'profile': 'HQ', 'pix_fmt': 'yuv422p10le', 'color_space': 'bt709', 'color_range': 'tv',
    }
    monkeypatch.setattr(core.subprocess, 'run', _fake_run(json.dumps({'streams': [stream]})))
    info = core.probe_video('/data/a.mov', ffprobe_bin='ffprobe')
    assert (info.codec_name, info.codec_profile, info.pix_fmt, info.color_space, info.color_range) == (
        'prores', 'HQ', 'yuv422p10le', 'bt709', 'tv',
    )


def test_probe_image_stream(monkeypatch):
    stream = {'width': 64, 'height': 32, 'pix_fmt': 'rgba64be'}
    monkeypatch.setattr(core.subprocess, 'run', _fake_run(json.dumps({'streams': [stream]})))
    assert core.probe_image_stream('/data/a.png', ffprobe_bin='ffprobe') == stream


def test_probe_image_stream_failure_returns_empty(tmp_path):
    assert core.probe_image_stream(str(tmp_path / 'a.png'), ffprobe_bin=str(tmp_path / 'no_ffprobe')) == {}


def test_sequence_info_reads_pix_fmt(monkeypatch, tmp_path):
    _make_sequence(tmp_path)
    monkeypatch.setattr(core, 'probe_image_stream', lambda path: {'width': 8, 'height': 4, 'pix_fmt': 'rgb48be'})
    info = core.analyze_sequence_file(str(tmp_path / 'plate.0001.png'))
    assert (info.width, info.height, info.pix_fmt) == (8, 4, 'rgb48be')
    still = tmp_path / 'still.png'
    still.write_bytes(b'x')
    single = core.analyze_sequence_file(str(still))
    assert (single.pix_fmt, single.padding) == ('rgb48be', 4)


def test_png_output_of_high_bit_source_is_16bit(tmp_path):
    _make_sequence(tmp_path)
    info = core.analyze_sequence_file(str(tmp_path / 'plate.0001.png'), fps=24.0)
    info = replace(info, pix_fmt='rgba64be')
    cmd = core.build_sequence_convert_command(
        info, 1.0, str(tmp_path / 'o' / 'x.%04d.png'), input_pattern='/tmp/h.%04d.png', ffmpeg_bin='ffmpeg'
    )
    assert cmd[cmd.index('-pix_fmt') + 1] == 'rgba64be'


def test_org_fit_command_single_image_has_no_start_number(monkeypatch, tmp_path):
    monkeypatch.setattr(core, 'probe_image_stream', lambda path: {})
    still = tmp_path / 'still.png'
    still.write_bytes(b'x')
    info = core.analyze_sequence_file(str(still))
    cmd = core.build_org_fit_command(info, ORG, str(tmp_path / 'still.mov'), ffmpeg_bin='ffmpeg')
    assert cmd[:7] == ['ffmpeg', '-y', '-hide_banner', '-framerate', '24.000000', '-i', str(still)]
