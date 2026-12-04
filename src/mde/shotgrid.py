"""ShotGrid 에서 샷의 최신 org 플레이트 프레임 범위와 납품 FPS 를 읽습니다.

로그인은 ShotGrid 의 브라우저 승인(App Session Launcher) 방식입니다. 앱이 승인 요청을 만들고
사용자가 기본 브라우저에서 승인하면 session token 을 받아 그 token 으로 접속합니다.
비밀번호는 다루지 않습니다. 운영 인스턴스이므로 읽기(find / find_one)만 호출합니다.
"""

from __future__ import annotations

import json
import platform
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import certifi
import shotgun_api3
from shotgun_api3 import AuthenticationFault

from . import __version__
from .core import MediaDurationError, OrgInfo, _sequence_stem

__all__ = [
    'SHOTGRID_URL',
    'AppSession',
    'AppSessionRequest',
    'AuthenticationFault',
    'ShotGridLoginError',
    'connect_with_token',
    'find_org_info',
    'find_org_info_by_shot_code',
    'poll_app_session',
    'request_app_session',
    'shot_code_candidates',
]

SHOTGRID_URL = 'https://infx.shotgrid.autodesk.com'
# 브라우저 승인 화면에 보이는 앱 이름
APP_SESSION_NAME = 'INFX Movie Duration Extender'
USER_AGENT = f'INFX-Movie-Duration-Extender/{__version__}'
_APP_SESSION_URL = f'{SHOTGRID_URL}/internal_api/app_session_request'
# org 플레이트 Version 이 걸린 Task 이름
ORG_TASK = 'plate'
# 샷 코드 후보를 만들 때 이름을 나누는 구분자(_ . -)
# HTTP 요청 하나가 응답 없이 멈추지 않도록 두는 제한 시간(초)
HTTP_TIMEOUT_SECONDS = 30
_TOKEN_RE = re.compile(r'[^._-]+')
# 파일 이름과 함께 볼 상위 폴더 단계 수
_PARENT_LEVELS = 2


class ShotGridLoginError(MediaDurationError):
    """브라우저 승인 로그인 실패. 메시지는 사용자에게 그대로 보여 줄 문구입니다."""


@dataclass(frozen=True)
class AppSessionRequest:
    """브라우저 승인 요청. url 을 브라우저로 열고 request_id 로 승인 여부를 묻습니다."""

    request_id: str
    url: str


@dataclass(frozen=True)
class AppSession:
    """승인된 로그인. token 은 ShotGrid session token 입니다."""

    login: str
    token: str


def _send(method: str, url: str, data: dict | None = None) -> tuple[int, bytes]:
    """HTTP 요청을 보내고 (상태 코드, 본문) 을 돌려줍니다. 4xx·5xx 도 예외 대신 상태 코드로 돌려줍니다.

    Args:
        method: 'POST' 또는 'PUT'.
        url: 요청 주소.
        data: form-urlencoded 로 보낼 값. None 이면 본문 없이 보냅니다.
    """
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    request = urllib.request.Request(url, data=body, method=method, headers={'User-Agent': USER_AGENT})
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with urllib.request.urlopen(request, context=context, timeout=HTTP_TIMEOUT_SECONDS) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _unexpected(status: int) -> ShotGridLoginError:
    return ShotGridLoginError(
        f'ShotGrid 가 예상하지 못한 응답을 보냈습니다 (HTTP {status}). 잠시 후 다시 시도해 주세요.'
    )


def request_app_session() -> AppSessionRequest:
    """브라우저 승인 요청을 만듭니다.

    Raises:
        ShotGridLoginError: 사이트에서 브라우저 승인 기능이 꺼져 있거나(403) 예상 밖 응답일 때.
    """
    status, body = _send('POST', _APP_SESSION_URL, {'appName': APP_SESSION_NAME, 'machineId': platform.node()})
    if status == 403:
        raise ShotGridLoginError(
            '이 ShotGrid 사이트에서 브라우저 승인 로그인이 꺼져 있습니다. ShotGrid 관리자에게 문의해 주세요.'
        )
    if status != 200:
        raise _unexpected(status)
    result = json.loads(body)
    return AppSessionRequest(result['sessionRequestId'], result['url'])


def poll_app_session(request_id: str) -> AppSession | None:
    """브라우저 승인 여부를 한 번 묻습니다. 아직 승인 전이면 None 을 돌려줍니다.

    Raises:
        ShotGridLoginError: 요청이 거부되었거나 만료되었을 때(404), 예상 밖 응답일 때.
    """
    status, body = _send('PUT', f'{_APP_SESSION_URL}/{request_id}')
    if status == 404:
        raise ShotGridLoginError('로그인 요청이 거부되었거나 만료되었습니다. 다시 시도해 주세요.')
    if status != 200:
        raise _unexpected(status)
    result = json.loads(body)
    if not result['approved']:
        return None
    return AppSession(result['userLogin'], result['sessionToken'])


def connect_with_token(token: str) -> shotgun_api3.Shotgun:
    """session token 으로 ShotGrid 에 접속하고 token 이 유효한지 확인합니다.

    Raises:
        AuthenticationFault: token 이 만료되었거나 유효하지 않을 때.
    """
    sg = shotgun_api3.Shotgun(SHOTGRID_URL, session_token=token, ca_certs=certifi.where())
    # 접속(info)만으로는 인증하지 않으므로 읽기 조회 한 번으로 token 을 확인합니다.
    sg.find_one('HumanUser', [])
    return sg


def input_stem(path: str) -> str:
    """입력 경로의 이름 부분. 시퀀스 패턴은 프레임 번호를 뺀 이름입니다."""
    return _sequence_stem(Path(path))


def shot_code_candidates(path: str) -> list[str]:
    """파일 이름과 상위 폴더 2단계 이름에서 샷 코드 후보를 만듭니다.

    각 이름을 ``_``, ``.``, ``-`` 로 나눈 토큰의 연속 구간을 원래 구분자 그대로 이어 붙입니다.
    """
    source = Path(path)
    names = [input_stem(path)] + [parent.name for parent in source.parents[:_PARENT_LEVELS]]
    candidates: list[str] = []
    for name in names:
        spans = [match.span() for match in _TOKEN_RE.finditer(name)]
        for first in range(len(spans)):
            for last in range(first, len(spans)):
                candidate = name[spans[first][0] : spans[last][1]]
                if candidate not in candidates:
                    candidates.append(candidate)
    return candidates


def find_org_info(sg, path: str) -> OrgInfo:
    """입력 파일 이름으로 ShotGrid 샷을 찾아 최신 org 플레이트 정보를 돌려줍니다.

    1. 파일 이름(시퀀스는 프레임 번호를 뺀 이름)과 code 가 같은 Version 의 샷.
    2. 없으면 파일 이름·상위 폴더 2단계의 토큰 조합 중 Shot code 와 일치하는 가장 긴 것.

    Args:
        sg: 로그인된 ShotGrid 연결.
        path: 입력 파일 또는 시퀀스 패턴 경로.

    Raises:
        MediaDurationError: 샷을 못 찾았거나 여러 개 일치하거나 org 플레이트 정보가 없을 때.
    """
    version = sg.find_one(
        'Version',
        [['code', 'is', input_stem(path)], ['entity', 'type_is', 'Shot']],
        ['entity', 'project'],
    )
    if version:
        return _org_info(sg, version['entity']['name'], version['entity'], version['project'])

    shots = sg.find('Shot', [['code', 'in', shot_code_candidates(path)]], ['code', 'project'])
    if not shots:
        raise MediaDurationError('파일 이름에서 ShotGrid 샷을 찾지 못했습니다.')
    longest = max(len(shot['code']) for shot in shots)
    return _org_info_of_shot([shot for shot in shots if len(shot['code']) == longest], sg)


def find_org_info_by_shot_code(sg, shot_code: str) -> OrgInfo:
    """사용자가 입력한 샷 코드로 최신 org 플레이트 정보를 돌려줍니다.

    Raises:
        MediaDurationError: 샷을 못 찾았거나 여러 개 일치하거나 org 플레이트 정보가 없을 때.
    """
    shots = sg.find('Shot', [['code', 'is', shot_code]], ['code', 'project'])
    if not shots:
        raise MediaDurationError(f'샷을 찾지 못했습니다: {shot_code}')
    return _org_info_of_shot(shots, sg)


def _org_info_of_shot(shots: list[dict], sg) -> OrgInfo:
    """후보 샷이 하나면 그 샷의 org 정보를, 여러 개면 오류를 냅니다."""
    if len(shots) > 1:
        names = ', '.join(f"{shot['code']} ({(shot.get('project') or {}).get('name', '')})" for shot in shots)
        raise MediaDurationError(f'샷이 여러 개 일치합니다: {names}')
    shot = shots[0]
    return _org_info(sg, shot['code'], {'type': 'Shot', 'id': shot['id']}, shot['project'])


def _org_info(sg, shot_code: str, shot: dict, project: dict) -> OrgInfo:
    """샷의 plate Task 에서 번호가 가장 큰 ``<샷>_org_v<번호>`` Version 의 프레임 범위와 프로젝트 납품 FPS."""
    versions = sg.find(
        'Version',
        [
            ['entity', 'is', {'type': 'Shot', 'id': shot['id']}],
            ['sg_task.Task.content', 'is', ORG_TASK],
            ['code', 'contains', 'org'],
        ],
        ['code', 'sg_first_frame', 'sg_last_frame'],
    )
    pattern = re.compile(rf'^{re.escape(shot_code)}_org_v(\d+)$')
    numbered = [(int(match.group(1)), version) for version in versions if (match := pattern.match(version['code']))]
    if not numbered:
        raise MediaDurationError(f'{shot_code}: org 플레이트 버전이 없습니다.')
    latest = max(numbered, key=lambda item: item[0])[1]
    first, last = latest.get('sg_first_frame'), latest.get('sg_last_frame')
    if first is None or last is None:
        raise MediaDurationError(f"{shot_code}: org 버전에 프레임 범위가 없습니다 ({latest['code']})")

    # FPS 는 샷별 값이 아니라 프로젝트 납품 FPS(sg_delivery_fps)를 씁니다.
    sg_project = sg.find_one('Project', [['id', 'is', project['id']]], ['sg_delivery_fps'])
    fps = (sg_project or {}).get('sg_delivery_fps')
    return OrgInfo(
        shot_code=shot_code,
        source=latest['code'],
        first=int(first),
        last=int(last),
        fps=float(fps) if fps else None,
    )
