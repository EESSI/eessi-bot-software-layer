# Tests for 'connections/gitlab_rest.py' of the EESSI build-and-deploy bot,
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
import requests

from connections import gitlab_rest
from connections import rest_common


# Fictional GitLab instance, mirroring the use of a fictional GitHub
# Enterprise Server instance in tests/test_connections_github_rest.py;
# like the GitHub constant it includes the API path suffix
GITLAB_API_URL = 'https://gitlab.example.com/api/v4'

# Uppercase constants for the components of the API URLs used in the tests,
# so that fixed parts of the API paths are clearly distinguishable from
# parameters
PROJECT_NAME = 'group/project'
PROJECT_PATH = 'group%2Fproject'
MR_NUMBER = 7
NOTE_ID = 101
USER_ID = 55
TOKEN = 'glpat-abcdefghijklmnopqrstuvwxyz0123456789'
TIMEOUT = 10


def make_conn(token=TOKEN, timeout=TIMEOUT):
    """Builds a Connection for the fictional GitLab instance."""
    return rest_common.Connection(api_url=GITLAB_API_URL, token=token, timeout=timeout)


class MockResponse:
    """
    Mimics the parts of requests.Response that connections/gitlab_rest.py uses.
    """
    def __init__(self, json_data, status_code=200, headers=None):
        self._json_data = json_data
        self.status_code = status_code
        self.headers = headers or {}

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error")


@pytest.fixture
def sample_notes():
    return [
        {"id": NOTE_ID, "body": "first note"},
        {"id": 102, "body": "second note"},
    ]


# Tests for list_mr_notes

def test_list_mr_notes_single_page(monkeypatch, sample_notes):
    """Single page of notes is returned as a list of dicts."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_notes)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    notes = gitlab_rest.list_mr_notes(make_conn(), PROJECT_NAME, MR_NUMBER)

    assert notes == sample_notes
    assert len(calls) == 1
    expected_url = f"{GITLAB_API_URL}/projects/{PROJECT_PATH}/merge_requests/{MR_NUMBER}/notes"
    assert calls[0][0] == expected_url
    assert calls[0][1]['params'] == {'per_page': 100, 'activity_filter': 'only_comments', 'sort': 'asc'}
    # token and timeout are taken from the connection
    assert calls[0][1]['headers']['PRIVATE-TOKEN'] == TOKEN
    assert calls[0][1]['timeout'] == TIMEOUT


def test_list_mr_notes_follows_pagination(monkeypatch, sample_notes):
    """All pages are fetched while an X-Next-Page response header is present."""
    third_note = [{"id": 103, "body": "third note"}]
    responses = [
        MockResponse(sample_notes, headers={'X-Next-Page': '2', 'X-Page': '1'}),
        MockResponse(third_note, headers={'X-Page': '2'}),
    ]
    params_seen = []

    def mock_get(url, **kwargs):
        params_seen.append(kwargs.get('params'))
        return responses[len(params_seen) - 1]

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    notes = gitlab_rest.list_mr_notes(make_conn(), PROJECT_NAME, MR_NUMBER)

    assert notes == sample_notes + third_note
    assert len(params_seen) == 2
    # second request must explicitly ask for page 2
    assert params_seen[1].get('page') == '2'


def test_list_mr_notes_not_found(monkeypatch):
    """Unknown project/MR raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '404 Not Found'}, status_code=404))

    with pytest.raises(gitlab_rest.APINotFound):
        gitlab_rest.list_mr_notes(make_conn(), 'group/nonexistent', MR_NUMBER)


def test_list_mr_notes_other_error(monkeypatch):
    """Other HTTP errors raise APIError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '500'}, status_code=500))

    with pytest.raises(gitlab_rest.APIError):
        gitlab_rest.list_mr_notes(make_conn(), PROJECT_NAME, MR_NUMBER)


def test_list_mr_notes_unauthenticated(monkeypatch, sample_notes):
    """A connection without a token results in no PRIVATE-TOKEN header."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_notes)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    gitlab_rest.list_mr_notes(make_conn(token=''), PROJECT_NAME, MR_NUMBER)

    assert len(calls) == 1
    headers = calls[0][1].get('headers') or {}
    assert 'PRIVATE-TOKEN' not in headers
    # timeout is still applied
    assert calls[0][1]['timeout'] == TIMEOUT


def test_list_mr_notes_timeout_from_connection(monkeypatch, sample_notes):
    """The timeout stored in the connection is passed on to every request."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_notes)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    conn = rest_common.Connection(api_url=GITLAB_API_URL, token='', timeout=30)
    gitlab_rest.list_mr_notes(conn, PROJECT_NAME, MR_NUMBER)

    assert calls[0][1]['timeout'] == 30


# Tests for get_mr_note

def test_get_mr_note(monkeypatch, sample_notes):
    """A single note is returned as a dict."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_notes[0])

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    note = gitlab_rest.get_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, NOTE_ID)

    assert note == sample_notes[0]
    expected_url = f"{GITLAB_API_URL}/projects/{PROJECT_PATH}/merge_requests/{MR_NUMBER}/notes/{NOTE_ID}"
    assert calls[0][0] == expected_url


def test_get_mr_note_not_found(monkeypatch):
    """Unknown note id raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '404 Not Found'}, status_code=404))

    with pytest.raises(gitlab_rest.APINotFound):
        gitlab_rest.get_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, 12345)


# Tests for get_user

def test_get_user(monkeypatch):
    """A single user is returned as a dict."""
    user = {"id": USER_ID, "username": "someuser"}
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(user)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    result = gitlab_rest.get_user(make_conn(), USER_ID)

    assert result == user
    expected_url = f"{GITLAB_API_URL}/users/{USER_ID}"
    assert calls[0][0] == expected_url


def test_get_user_not_found(monkeypatch):
    """Unknown user id raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '404 Not Found'}, status_code=404))

    with pytest.raises(gitlab_rest.APINotFound):
        gitlab_rest.get_user(make_conn(), 999999)


# Tests for get_current_user

def test_get_current_user(monkeypatch):
    """The user corresponding to the connection's token is returned as a dict."""
    user = {"id": USER_ID, "username": "botuser"}
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(user)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    result = gitlab_rest.get_current_user(make_conn())

    assert result == user
    expected_url = f"{GITLAB_API_URL}/user"
    assert calls[0][0] == expected_url
    assert calls[0][1]['headers']['PRIVATE-TOKEN'] == TOKEN


def test_get_current_user_invalid_token(monkeypatch):
    """An invalid token (HTTP 401) raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '401 Unauthorized'}, status_code=401))

    with pytest.raises(gitlab_rest.APIAuthError):
        gitlab_rest.get_current_user(make_conn(token='invalid'))


def test_get_current_user_forbidden(monkeypatch):
    """Forbidden access (HTTP 403) also raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': '403 Forbidden'}, status_code=403))

    with pytest.raises(gitlab_rest.APIAuthError):
        gitlab_rest.get_current_user(make_conn())


# Tests for creating and editing MR notes

NOTE_BODY = 'job submitted!'


def test_create_mr_note(monkeypatch):
    """Creates a note and returns the created note as a dict."""
    created = {"id": NOTE_ID, "body": NOTE_BODY}
    calls = []

    def mock_post(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(created)

    monkeypatch.setattr(rest_common.requests, 'post', mock_post)

    note = gitlab_rest.create_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, NOTE_BODY)

    assert note == created
    expected_url = f"{GITLAB_API_URL}/projects/{PROJECT_PATH}/merge_requests/{MR_NUMBER}/notes"
    assert calls[0][0] == expected_url
    # token is sent in the PRIVATE-TOKEN header
    assert calls[0][1]['headers']['PRIVATE-TOKEN'] == TOKEN
    # note body is sent as JSON payload
    assert calls[0][1]['json'] == {'body': NOTE_BODY}


def test_create_mr_note_not_found(monkeypatch):
    """Unknown project/MR raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': '404 Not Found'}, status_code=404))

    with pytest.raises(gitlab_rest.APINotFound):
        gitlab_rest.create_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, NOTE_BODY)


def test_create_mr_note_auth_error(monkeypatch):
    """Invalid token (HTTP 403) raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': '403 Forbidden'}, status_code=403))

    with pytest.raises(gitlab_rest.APIAuthError):
        gitlab_rest.create_mr_note(make_conn(token='invalid'), PROJECT_NAME, MR_NUMBER, NOTE_BODY)


def test_edit_mr_note(monkeypatch):
    """Edits a note and returns the updated note as a dict."""
    edited = {"id": NOTE_ID, "body": NOTE_BODY + ' (updated)'}
    calls = []

    def mock_put(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(edited)

    monkeypatch.setattr(rest_common.requests, 'put', mock_put)

    note = gitlab_rest.edit_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, NOTE_ID,
                                    NOTE_BODY + ' (updated)')

    assert note == edited
    expected_url = f"{GITLAB_API_URL}/projects/{PROJECT_PATH}/merge_requests/{MR_NUMBER}/notes/{NOTE_ID}"
    assert calls[0][0] == expected_url
    assert calls[0][1]['headers']['PRIVATE-TOKEN'] == TOKEN
    assert calls[0][1]['json'] == {'body': NOTE_BODY + ' (updated)'}


def test_edit_mr_note_not_found(monkeypatch):
    """Unknown note id raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'put',
                        lambda url, **kwargs: MockResponse({'message': '404 Not Found'}, status_code=404))

    with pytest.raises(gitlab_rest.APINotFound):
        gitlab_rest.edit_mr_note(make_conn(), PROJECT_NAME, MR_NUMBER, 12345, NOTE_BODY)
