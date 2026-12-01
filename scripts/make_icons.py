"""assets/icon.svg 에서 앱 아이콘 파일을 만듭니다.

- assets/icon.png  : 창·배너에 쓰는 512px PNG
- assets/icon.ico  : Windows 실행 파일·설치 파일 아이콘
- assets/icon.icns : macOS 앱 번들 아이콘 (macOS 의 iconutil 이 필요하므로 macOS 에서만 만듭니다)

사용법: .venv/bin/python scripts/make_icons.py
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
ICNS_SIZES = (16, 32, 128, 256, 512)


def render(renderer: QSvgRenderer, size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    return bytes(data)


def write_ico(renderer: QSvgRenderer, path: Path) -> None:
    """PNG 를 그대로 담는 ICO 파일을 씁니다."""
    images = [png_bytes(render(renderer, size)) for size in ICO_SIZES]
    offset = 6 + 16 * len(images)
    header = struct.pack('<HHH', 0, 1, len(images))
    entries = b''
    for size, data in zip(ICO_SIZES, images, strict=True):
        entries += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b''.join(images))


def write_icns(renderer: QSvgRenderer, path: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / 'icon.iconset'
        iconset.mkdir()
        for size in ICNS_SIZES:
            render(renderer, size).save(str(iconset / f'icon_{size}x{size}.png'))
            render(renderer, size * 2).save(str(iconset / f'icon_{size}x{size}@2x.png'))
        subprocess.run(['iconutil', '-c', 'icns', str(iconset), '-o', str(path)], check=True)


def main() -> int:
    app = QGuiApplication([])  # noqa: F841 - Qt 렌더링에 필요합니다.
    renderer = QSvgRenderer(str(ASSETS / 'icon.svg'))
    render(renderer, 512).save(str(ASSETS / 'icon.png'))
    write_ico(renderer, ASSETS / 'icon.ico')
    if sys.platform == 'darwin' and shutil.which('iconutil'):
        write_icns(renderer, ASSETS / 'icon.icns')
    else:
        print('iconutil 이 없어 icon.icns 는 만들지 않았습니다.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
