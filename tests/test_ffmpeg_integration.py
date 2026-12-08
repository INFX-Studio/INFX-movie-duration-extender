"""실제 ffmpeg/ffprobe 를 실행하는 통합 테스트. vendor/ffmpeg 바이너리가 없으면 건너뜁니다."""

from __future__ import annotations

import os
import subprocess

import pytest

from mde import core
from mde.ffmpeg_bin import ffmpeg_path, ffprobe_path

pytestmark = pytest.mark.skipif(
    not (os.path.isfile(ffmpeg_path()) and os.path.isfile(ffprobe_path())),
    reason='vendor/ffmpeg 에 ffmpeg, ffprobe 바이너리가 없습니다.',
)


def _image_size(path: str) -> tuple[int, int]:
    stream = core.probe_image_stream(path)
    return stream['width'], stream['height']


@pytest.fixture
def source_video(tmp_path):
    path = str(tmp_path / 'src.mov')
    subprocess.run(
        [ffmpeg_path(), '-y', '-f', 'lavfi', '-i', 'testsrc=size=321x241:rate=24:duration=1']
        + ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le', path],
        check=True,
        capture_output=True,
    )
    return path


@pytest.mark.parametrize('ext', ['.mov', '.mp4'])
def test_extend_video(source_video, tmp_path, ext):
    info = core.probe_video(source_video)
    assert info.frame_count == 24
    output = core.extend_media(info, 3.0, str(tmp_path / f'out{ext}'))
    result = core.probe_video(output)
    assert result.frame_count == 72


def test_extend_video_to_png_sequence(source_video, tmp_path):
    info = core.probe_video(source_video)
    core.extend_media(info, 2.0, str(tmp_path / 'seq' / 'out.%04d.png'))
    names = sorted(p.name for p in (tmp_path / 'seq').iterdir())
    assert len(names) == 48
    assert names[0] == 'out.1001.png'


@pytest.mark.parametrize('ext', ['.mov', '.mp4'])
def test_extend_video_with_resize(source_video, tmp_path, ext):
    info = core.probe_video(source_video)
    assert (info.width, info.height) == (321, 241)
    output = core.extend_media(info, 2.0, str(tmp_path / f'out{ext}'), resize=core.ResizeSpec(160, 90))
    result = core.probe_video(output)
    assert (result.width, result.height, result.frame_count) == (160, 90, 48)


def test_sequence_resize_same_format(source_video, tmp_path):
    info = core.probe_video(source_video)
    core.extend_media(info, 1.0, str(tmp_path / 'seq' / 'out.%04d.png'))
    seq = core.analyze_sequence_file(str(tmp_path / 'seq' / 'out.1001.png'), fps=24.0)
    assert (seq.width, seq.height) == (321, 241)
    core.extend_media(seq, 1.5, str(tmp_path / 'small' / 'out.%04d.png'), resize=core.ResizeSpec(100, 100, 'crop'))
    names = sorted(p.name for p in (tmp_path / 'small').iterdir())
    assert len(names) == 36
    assert _image_size(str(tmp_path / 'small' / names[-1])) == (100, 100)


def test_sequence_from_frame_1_converts_to_jpg_from_1001(tmp_path):
    seq_dir = tmp_path / 'seq'
    seq_dir.mkdir()
    subprocess.run(
        [ffmpeg_path(), '-y', '-f', 'lavfi', '-i', 'testsrc=size=64x48:rate=24', '-frames:v', '3',
         '-start_number', '1', str(seq_dir / 'in.%04d.png')],
        check=True,
        capture_output=True,
    )
    seq = core.analyze_sequence_file(str(seq_dir / 'in.0001.png'), fps=4.0)
    core.extend_media(seq, 1.0, str(tmp_path / 'out' / 'in.%04d.jpg'))
    names = sorted(p.name for p in (tmp_path / 'out').iterdir())
    assert names == [f'in.{i:04d}.jpg' for i in range(1001, 1005)]


def test_sequence_from_frame_1_resize_same_format_from_1001(tmp_path):
    seq_dir = tmp_path / 'seq'
    seq_dir.mkdir()
    subprocess.run(
        [ffmpeg_path(), '-y', '-f', 'lavfi', '-i', 'testsrc=size=64x48:rate=24', '-frames:v', '3',
         '-start_number', '1', str(seq_dir / 'in.%04d.png')],
        check=True,
        capture_output=True,
    )
    seq = core.analyze_sequence_file(str(seq_dir / 'in.0001.png'), fps=4.0)
    core.extend_media(seq, 1.0, str(tmp_path / 'out' / 'in.%04d.png'), resize=core.ResizeSpec(32, 32, 'crop'))
    names = sorted(p.name for p in (tmp_path / 'out').iterdir())
    assert names == [f'in.{i:04d}.png' for i in range(1001, 1005)]
    assert _image_size(str(tmp_path / 'out' / names[-1])) == (32, 32)


def test_extract_preview_frame_from_video(source_video, tmp_path):
    info = core.probe_video(source_video)
    for which in ('first', 'last'):
        frame = core.extract_preview_frame(info, which, str(tmp_path))
        assert _image_size(frame) == (321, 241)


def test_sequence_to_mov(source_video, tmp_path):
    info = core.probe_video(source_video)
    core.extend_media(info, 1.0, str(tmp_path / 'seq' / 'out.%04d.png'))
    seq = core.analyze_sequence_file(str(tmp_path / 'seq' / 'out.1001.png'), fps=24.0)
    output = core.extend_media(seq, 2.0, str(tmp_path / 'hold.mov'))
    assert core.probe_video(output).frame_count == 48


def _encode(path: str, *args: str) -> str:
    subprocess.run(
        [ffmpeg_path(), '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x240:rate=24:duration=1', *args, path],
        check=True,
        capture_output=True,
    )
    return path


@pytest.mark.parametrize('org_last, expected', [(1012, 12), (1060, 60)])
def test_fit_to_org_video_cuts_or_holds(source_video, tmp_path, org_last, expected):
    info = core.probe_video(source_video)
    org = core.OrgInfo('SH010', 'SH010_org_v001', 1001, org_last, 25.0)
    output = core.extend_media(info, 1.0, str(tmp_path / 'org.mov'), org=org)
    result = core.probe_video(output)
    assert result.frame_count == expected
    assert result.fps == pytest.approx(25.0)


def test_fit_to_org_time_mode_changes_fps(source_video, tmp_path):
    info = core.probe_video(source_video)
    org = core.OrgInfo('SH010', 'SH010_org_v001', 1001, 1030, 30.0)
    output = core.extend_media(info, 1.0, str(tmp_path / 'org.mp4'), org=org, fps_mode=core.FPS_MODE_TIME)
    result = core.probe_video(output)
    assert (result.frame_count, round(result.fps)) == (30, 30)


def test_fit_to_org_sequence_output_starts_at_org_first(source_video, tmp_path):
    info = core.probe_video(source_video)
    core.extend_media(info, 1.0, str(tmp_path / 'seq' / 'out.%04d.png'))
    seq = core.analyze_sequence_file(str(tmp_path / 'seq' / 'out.1001.png'), fps=24.0)
    org = core.OrgInfo('SH010', 'SH010_org_v001', 1001, 1030)
    core.extend_media(seq, 1.0, str(tmp_path / 'org' / 'out.%04d.png'), org=org)
    names = sorted(p.name for p in (tmp_path / 'org').iterdir())
    assert (len(names), names[0], names[-1]) == (30, 'out.1001.png', 'out.1030.png')


def test_fit_to_org_single_image_to_mov(tmp_path):
    still = str(tmp_path / 'still.png')
    subprocess.run(
        [ffmpeg_path(), '-y', '-f', 'lavfi', '-i', 'testsrc=size=320x240', '-frames:v', '1', still],
        check=True,
        capture_output=True,
    )
    info = core.analyze_sequence_file(still)
    org = core.OrgInfo('SH010', 'SH010_org_v001', 1001, 1010, 24.0)
    output = core.extend_media(info, 1.0, str(tmp_path / 'still.mov'), org=org)
    assert core.probe_video(output).frame_count == 10


def test_same_format_keeps_prores_profile_and_alpha(tmp_path):
    source = _encode(
        str(tmp_path / 'alpha.mov'), '-vf', 'format=yuva444p10le', '-c:v', 'prores_ks', '-profile:v', '4',
        '-pix_fmt', 'yuva444p10le',
    )
    info = core.probe_video(source)
    output = core.probe_video(core.extend_media(info, 2.0, str(tmp_path / 'out.mov')))
    # ProRes 디코더는 4444 를 12-bit 로 보고합니다. 알파가 남아 있는지만 확인합니다.
    assert output.codec_profile == '4444' and output.pix_fmt.startswith('yuva444')


def test_same_format_keeps_h264_chroma(tmp_path):
    source = _encode(str(tmp_path / 'src.mp4'), '-c:v', 'libx264', '-pix_fmt', 'yuv422p')
    info = core.probe_video(source)
    output = core.probe_video(core.extend_media(info, 2.0, str(tmp_path / 'out.mp4')))
    assert (output.codec_name, output.pix_fmt, output.frame_count) == ('h264', 'yuv422p', 48)


def test_png_from_10bit_video_is_16bit_and_mp4_from_png_is_tagged_bt709(source_video, tmp_path):
    info = core.probe_video(source_video)
    core.extend_media(info, 1.0, str(tmp_path / 'seq' / 'out.%04d.png'))
    seq = core.analyze_sequence_file(str(tmp_path / 'seq' / 'out.1001.png'), fps=24.0)
    assert seq.pix_fmt == 'rgb48be'
    output = core.probe_video(core.extend_media(seq, 1.0, str(tmp_path / 'out.mp4')))
    assert (output.pix_fmt, output.color_space, output.color_range) == ('yuv420p', 'bt709', 'tv')
