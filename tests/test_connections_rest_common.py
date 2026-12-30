# Tests for 'connections/rest_common.py' of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#
# Third party imports (anything installed into the local Python environment)
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common


class MockResponse:
    """
    Mimics the parts of requests.Response that connections/rest_common.py uses.
    """
    def __init__(self, json_data, status_code=200):
        self._json_data = json_data
        self.status_code = status_code

    def json(self):
        return self._json_data


# Tests for Connection

def test_connection_stores_all_fields():
    """A Connection stores api_url, token and timeout as given."""
    conn = rest_common.Connection(api_url='https://gitlab.example.com/api/v4',
                                  token='some-token',
                                  timeout=10)

    assert conn.api_url == 'https://gitlab.example.com/api/v4'
    assert conn.token == 'some-token'
    assert conn.timeout == 10


def test_connection_defaults():
    """Without optional arguments, token is empty and timeout is None."""
    conn = rest_common.Connection(api_url='https://api.github.com')

    assert conn.api_url == 'https://api.github.com'
    assert conn.token == ''
    assert conn.timeout is None


def test_connection_is_immutable():
    """A Connection cannot be modified after creation (frozen dataclass)."""
    conn = rest_common.Connection(api_url='https://api.github.com', token='tok')

    with pytest.raises(Exception):
        conn.token = 'other-token'


# Tests for request

def test_request_get_passes_timeout(monkeypatch):
    """A provided timeout is passed on to the underlying requests call."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse({'ok': True})

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    rest_common.request('GET', 'https://example.com/api', timeout=10)

    assert len(calls) == 1
    assert calls[0][1]['timeout'] == 10


def test_request_get_without_timeout(monkeypatch):
    """Without an explicit timeout, None is passed to the underlying requests call."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse({'ok': True})

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    rest_common.request('GET', 'https://example.com/api')

    assert len(calls) == 1
    assert calls[0][1]['timeout'] is None


def test_request_post_passes_timeout(monkeypatch):
    """A provided timeout is also passed on for other HTTP methods (POST)."""
    calls = []

    def mock_post(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse({'ok': True})

    monkeypatch.setattr(rest_common.requests, 'post', mock_post)

    rest_common.request('POST', 'https://example.com/api', json_body={'key': 'value'}, timeout=15)

    assert len(calls) == 1
    assert calls[0][1]['timeout'] == 15
    assert calls[0][1]['json'] == {'key': 'value'}
