"""ShotGrid ORG 조회 테스트. 실제 ShotGrid 에 접속하지 않고 find/find_one 만 가진 가짜 연결을 씁니다."""

from __future__ import annotations

from pathlib import Path

import certifi
import pytest
import shotgun_api3

from mde import shotgrid
from mde.core import MediaDurationError, OrgInfo

NAM = {'type': 'Project', 'id': 10, 'name': 'NAM'}
OTH = {'type': 'Project', 'id': 11, 'name': 'OTH'}
SH010 = {'type': 'Shot', 'id': 1, 'name': 'NAM_0010'}
SH010A = {'type': 'Shot', 'id': 2, 'name': 'NAM_0010_A'}
SH020 = {'type': 'Shot', 'id': 3, 'name': 'NAM_0020'}
DUP_NAM = {'type': 'Shot', 'id': 4, 'name': 'DUP_0010'}
DUP_OTH = {'type': 'Shot', 'id': 5, 'name': 'DUP_0010'}


def _version(code, entity, project=NAM, task='plate', first=1001, last=1100):
    return {
        'type': 'Version', 'id': hash(code) % 100000, 'code': code, 'entity': entity, 'project': project,
        'sg_task.Task.content': task, 'sg_first_frame': first, 'sg_last_frame': last,
    }


DATA = {
    'Project': [{**NAM, 'sg_delivery_fps': 23.976}, {**OTH, 'sg_delivery_fps': None}],
    'Shot': [
        {**SH010, 'code': 'NAM_0010', 'project': NAM},
        {**SH010A, 'code': 'NAM_0010_A', 'project': NAM},
        {**SH020, 'code': 'NAM_0020', 'project': NAM},
        {**DUP_NAM, 'code': 'DUP_0010', 'project': NAM},
        {**DUP_OTH, 'code': 'DUP_0010', 'project': OTH},
    ],
    'Version': [
        _version('NAM_0010_org_v9', SH010, last=1090),
        _version('NAM_0010_org_v10', SH010, last=1120),
        _version('NAM_0010_org_v11_proxy', SH010, last=1200),
        _version('NAM_0010_org_v12', SH010, task='comp', last=1300),
        _version('NAM_0010_comp_v003', SH010, task='comp'),
        _version('NAM_0010_A_org_v001', SH010A, first=1, last=50),
        _version('NAM_0020_org_v001', SH020, first=None, last=None),
    ],
}


def _value_matches(value, expected) -> bool:
    if isinstance(expected, dict):
        return isinstance(value, dict) and (value.get('type'), value.get('id')) == (expected['type'], expected['id'])
    return value == expected


class FakeShotgun:
    """find / find_one 만 제공하는 읽기 전용 가짜 ShotGrid 연결."""

    def __init__(self, data):
        self.data = data
        self.calls = []

    def find(self, entity_type, filters, fields=None):
        self.calls.append(('find', entity_type, filters, fields))
        return [dict(record) for record in self.data.get(entity_type, []) if self._matches(record, filters)]

    def find_one(self, entity_type, filters, fields=None):
        self.calls.append(('find_one', entity_type, filters, fields))
        found = [record for record in self.data.get(entity_type, []) if self._matches(record, filters)]
        return dict(found[0]) if found else None

    @staticmethod
    def _matches(record, filters) -> bool:
        for field, op, value in filters:
            actual = record.get(field)
            if op == 'is' and not _value_matches(actual, value):
                return False
            if op == 'in' and actual not in value:
                return False
            if op == 'contains' and value.lower() not in (actual or '').lower():
                return False
            if op == 'type_is' and (actual or {}).get('type') != value:
                return False
        return True


@pytest.fixture
def sg():
    return FakeShotgun(DATA)


def test_find_org_by_version_code_uses_highest_org_number(sg):
    org = shotgrid.find_org_info(sg, str(Path('/any/where/NAM_0010_comp_v003.mov')))
    assert org == OrgInfo('NAM_0010', 'NAM_0010_org_v10', 1001, 1120, 23.976)


def test_find_org_by_sequence_pattern_stem(sg):
    org = shotgrid.find_org_info(sg, str(Path('/x/NAM_0010_comp_v003/NAM_0010_comp_v003.%04d.png')))
    assert org.shot_code == 'NAM_0010'


def test_find_org_by_tokens_in_name_and_parent_folders(sg):
    org = shotgrid.find_org_info(sg, str(Path('/show/NAM_0010/work/render_v001.mov')))
    assert org.shot_code == 'NAM_0010'


def test_find_org_prefers_longest_shot_code(sg):
    org = shotgrid.find_org_info(sg, str(Path('/x/NAM_0010_A-comp.v002.mov')))
    assert org == OrgInfo('NAM_0010_A', 'NAM_0010_A_org_v001', 1, 50, 23.976)


def test_shot_code_candidates_keep_original_separators():
    candidates = shotgrid.shot_code_candidates(str(Path('/top/mid/SEQ-01/NAM_0010.v2.mov')))
    assert 'NAM_0010' in candidates and 'NAM_0010.v2' in candidates and 'SEQ-01' in candidates
    assert 'mid' in candidates and 'top' not in candidates  # 상위 폴더는 2단계까지만 봅니다.


def test_ambiguous_shot_raises(sg):
    with pytest.raises(MediaDurationError, match='샷이 여러 개 일치합니다'):
        shotgrid.find_org_info(sg, str(Path('/x/DUP_0010_comp.mov')))


def test_shot_not_found_raises(sg):
    with pytest.raises(MediaDurationError, match='파일 이름에서 ShotGrid 샷을 찾지 못했습니다.'):
        shotgrid.find_org_info(sg, str(Path('/x/unknown/clip.mov')))


def test_missing_org_version_raises(sg):
    sg.data = {**DATA, 'Version': [v for v in DATA['Version'] if v['entity'] is not SH010 or 'org' not in v['code']]}
    with pytest.raises(MediaDurationError, match='^NAM_0010: org 플레이트 버전이 없습니다.$'):
        shotgrid.find_org_info_by_shot_code(sg, 'NAM_0010')


def test_org_version_without_frame_range_raises(sg):
    with pytest.raises(MediaDurationError) as excinfo:
        shotgrid.find_org_info_by_shot_code(sg, 'NAM_0020')
    assert str(excinfo.value) == 'NAM_0020: org 버전에 프레임 범위가 없습니다 (NAM_0020_org_v001)'


def test_project_without_fps_gives_none(sg):
    sg.data = {
        **DATA,
        'Shot': [{**SH020, 'code': 'OTH_0030', 'project': OTH}],
        'Version': [_version('OTH_0030_org_v001', SH020, project=OTH)],
    }
    assert shotgrid.find_org_info_by_shot_code(sg, 'OTH_0030').fps is None


def test_find_by_shot_code_errors(sg):
    with pytest.raises(MediaDurationError, match='샷을 찾지 못했습니다: NOPE'):
        shotgrid.find_org_info_by_shot_code(sg, 'NOPE')
    with pytest.raises(MediaDurationError, match='샷이 여러 개 일치합니다'):
        shotgrid.find_org_info_by_shot_code(sg, 'DUP_0010')


def test_org_query_uses_plate_task_filter(sg):
    shotgrid.find_org_info_by_shot_code(sg, 'NAM_0010')
    version_calls = [call for call in sg.calls if call[1] == 'Version']
    assert version_calls[-1][2] == [
        ['entity', 'is', {'type': 'Shot', 'id': 1}],
        ['sg_task.Task.content', 'is', 'plate'],
        ['code', 'contains', 'org'],
    ]
    assert {call[0] for call in sg.calls} == {'find', 'find_one'}


class _FakeShotgunClass:
    expired = False

    def __init__(self, url, **kwargs):
        self.url = url
        self.kwargs = kwargs
        self.queries = []

    def find_one(self, entity_type, filters, fields=None):
        self.queries.append((entity_type, filters))
        if _FakeShotgunClass.expired:
            raise shotgun_api3.AuthenticationFault('expired')
        return {'type': 'HumanUser', 'id': 7}


@pytest.fixture
def fake_shotgun(monkeypatch):
    _FakeShotgunClass.expired = False
    monkeypatch.setattr(shotgrid.shotgun_api3, 'Shotgun', _FakeShotgunClass)
    return _FakeShotgunClass


def test_connect_with_token_uses_session_token(fake_shotgun):
    sg = shotgrid.connect_with_token('TOKEN')
    assert sg.url == shotgrid.SHOTGRID_URL == 'https://infx.shotgrid.autodesk.com'
    assert sg.kwargs == {'session_token': 'TOKEN', 'ca_certs': certifi.where()}
    # 연결 확인은 읽기(find_one)로만 합니다.
    assert sg.queries == [('HumanUser', [])]


def test_connect_with_expired_token_raises(fake_shotgun):
    fake_shotgun.expired = True
    with pytest.raises(shotgrid.AuthenticationFault):
        shotgrid.connect_with_token('OLD')


# ----------------------------------------------------------------------
# 브라우저 승인(App Session Launcher) 요청. HTTP 는 가짜 _send 로 바꿉니다.
# ----------------------------------------------------------------------


@pytest.fixture
def http(monkeypatch):
    """shotgrid._send 를 가짜로 바꿉니다. responses 에 (상태 코드, 본문) 을 차례로 넣습니다."""
    env = {'calls': [], 'responses': []}

    def fake_send(method, url, data=None):
        env['calls'].append((method, url, data))
        return env['responses'].pop(0)

    monkeypatch.setattr(shotgrid, '_send', fake_send)
    return env


def test_request_app_session(http, monkeypatch):
    monkeypatch.setattr(shotgrid.platform, 'node', lambda: 'PC-01')
    http['responses'] = [(200, b'{"sessionRequestId": "abc", "url": "https://infx.shotgrid.autodesk.com/approve"}')]
    request = shotgrid.request_app_session()
    assert request == shotgrid.AppSessionRequest('abc', 'https://infx.shotgrid.autodesk.com/approve')
    assert http['calls'] == [(
        'POST',
        'https://infx.shotgrid.autodesk.com/internal_api/app_session_request',
        {'appName': 'INFX Movie Duration Extender', 'machineId': 'PC-01'},
    )]


def test_request_app_session_disabled_site(http):
    http['responses'] = [(403, b'{"message": "disabled"}')]
    with pytest.raises(shotgrid.ShotGridLoginError, match='브라우저 승인 로그인이 꺼져 있습니다'):
        shotgrid.request_app_session()


def test_request_app_session_unexpected_status(http):
    http['responses'] = [(500, b'oops')]
    with pytest.raises(shotgrid.ShotGridLoginError, match='HTTP 500'):
        shotgrid.request_app_session()


def test_poll_app_session_waiting_then_approved(http):
    http['responses'] = [
        (200, b'{"approved": false}'),
        (200, b'{"approved": true, "sessionToken": "TOKEN", "userLogin": "artist"}'),
    ]
    assert shotgrid.poll_app_session('abc') is None
    assert shotgrid.poll_app_session('abc') == shotgrid.AppSession('artist', 'TOKEN')
    url = 'https://infx.shotgrid.autodesk.com/internal_api/app_session_request/abc'
    assert http['calls'] == [('PUT', url, None), ('PUT', url, None)]


def test_poll_app_session_denied_or_expired(http):
    http['responses'] = [(404, b'')]
    with pytest.raises(shotgrid.ShotGridLoginError, match='거부되었거나 만료되었습니다'):
        shotgrid.poll_app_session('abc')


def test_poll_app_session_unexpected_status(http):
    http['responses'] = [(502, b'')]
    with pytest.raises(shotgrid.ShotGridLoginError, match='HTTP 502'):
        shotgrid.poll_app_session('abc')


class _FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_send_posts_form_with_user_agent(monkeypatch):
    sent = []
    seen = {}

    def fake_urlopen(request, context=None, timeout=None):
        seen['timeout'] = timeout
        sent.append((request, context))
        return _FakeResponse(200, b'{}')

    monkeypatch.setattr(shotgrid.urllib.request, 'urlopen', fake_urlopen)
    assert shotgrid._send('POST', 'https://example.test/a', {'appName': 'A B', 'machineId': 'PC'}) == (200, b'{}')
    assert seen['timeout'] == shotgrid.HTTP_TIMEOUT_SECONDS == 30
    request, context = sent[0]
    assert request.get_method() == 'POST'
    assert request.data == b'appName=A+B&machineId=PC'
    assert request.get_header('User-agent') == f'INFX-Movie-Duration-Extender/{shotgrid.__version__}'
    assert context is not None


def test_send_put_without_form_and_http_error_status(monkeypatch):
    import io
    import urllib.error

    sent = []

    def fake_urlopen(request, context=None, timeout=None):
        sent.append(request)
        raise urllib.error.HTTPError(request.full_url, 404, 'Not Found', {}, io.BytesIO(b'gone'))

    monkeypatch.setattr(shotgrid.urllib.request, 'urlopen', fake_urlopen)
    assert shotgrid._send('PUT', 'https://example.test/b') == (404, b'gone')
    assert sent[0].get_method() == 'PUT'
