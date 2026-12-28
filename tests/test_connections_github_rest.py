# Tests for 'connections/github_rest.py' of the EESSI build-and-deploy bot,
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

from connections import github_rest
from connections import rest_common


# Fictional GitHub Enterprise Server instance, mirroring the use of a
# fictional GitLab instance in tests/test_connections_gitlab_rest.py
GITHUB_API_URL = 'https://github.example.com/api/v3'

# Uppercase constants for the components of the API URLs used in the tests,
# so that fixed parts of the API paths are clearly distinguishable from
# parameters
REPO_NAME = 'owner/repo'
PR_NUMBER = 42
COMMENT_ID = 1
APP_ID = 12345
INSTALLATION_ID = 67890
TOKEN = 'ghst_abcdefghijklmnopqrstuvwxyz0123456789'


class MockResponse:
    """
    Mimics the parts of requests.Response that connections/github_rest.py uses.
    """
    def __init__(self, json_data, status_code=200, headers=None):
        self._json_data = json_data
        self.status_code = status_code
        self.headers = headers or {}
        # 'links' property as provided by requests: dict mapping link relation
        # names to dicts holding the target URL and additional parameters
        self.links = {}
        if self.headers.get('Link'):
            for link in parse_header_links(self.headers['Link']):
                self.links[link['rel']] = link

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error")


def parse_header_links(link_header):
    """
    Minimal parser for Link headers, mimicking requests.utils.parse_header_links.

    Parses link headers of the form '<url>; rel="relation"' (comma-separated
    for multiple links), e.g. '<https://host/path?page=2>; rel="next"'.
    """
    links = []
    for field in link_header.split(','):
        url_field, rel_field = field.split(';')
        url = url_field.strip()[1:-1]
        rel = rel_field.strip().split('=')[1].strip('"')
        links.append({'url': url, 'rel': rel})
    return links


@pytest.fixture
def sample_comments():
    html_url = f"https://github.example.com/o/r/issues/{PR_NUMBER}#issuecomment-"
    return [
        {"id": 1, "body": "first comment", "html_url": f"{html_url}1"},
        {"id": 2, "body": "second comment", "html_url": f"{html_url}2"},
    ]


# Tests for list_issue_comments

def test_list_issue_comments_single_page(monkeypatch, sample_comments):
    """Single page of comments is returned as a list of dicts."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_comments)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    comments = github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)

    assert comments == sample_comments
    assert len(calls) == 1
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/{PR_NUMBER}/comments"
    assert calls[0][0] == expected_url
    assert calls[0][1]['params'] == {'per_page': 100}


def test_list_issue_comments_follows_pagination(monkeypatch, sample_comments):
    """All pages are fetched when a Link header with rel='next' is present."""
    third_comment = [{"id": 3, "body": "third comment"}]
    next_page_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/{PR_NUMBER}/comments?page=2"
    responses = [
        MockResponse(sample_comments,
                     headers={'Link': f'<{next_page_url}>; rel="next"'}),
        MockResponse(third_comment),
    ]
    urls = []

    def mock_get(url, **kwargs):
        urls.append(url)
        return responses[len(urls) - 1]

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    comments = github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)

    assert comments == sample_comments + third_comment
    assert len(urls) == 2
    assert urls[1] == next_page_url


def test_list_issue_comments_not_found(monkeypatch):
    """Unknown repository/PR raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(github_rest.APINotFound):
        github_rest.list_issue_comments('owner/nonexistent', PR_NUMBER, api_url=GITHUB_API_URL)


def test_list_issue_comments_other_error(monkeypatch):
    """Other HTTP errors raise APIError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Server Error'}, status_code=500))

    with pytest.raises(github_rest.APIError):
        github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)


# Tests for get_issue_comment

def test_get_issue_comment(monkeypatch, sample_comments):
    """A single comment is returned as a dict."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_comments[0])

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    comment = github_rest.get_issue_comment(REPO_NAME, COMMENT_ID, api_url=GITHUB_API_URL)

    assert comment == sample_comments[0]
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/comments/{COMMENT_ID}"
    assert calls[0][0] == expected_url


def test_get_issue_comment_not_found(monkeypatch):
    """Unknown comment id raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(github_rest.APINotFound):
        github_rest.get_issue_comment(REPO_NAME, 12345, api_url=GITHUB_API_URL)


# Tests for authenticated requests

def test_list_issue_comments_with_token(monkeypatch, sample_comments):
    """A provided token is sent as a Bearer token in the Authorization header."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_comments)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL, token=TOKEN)

    assert len(calls) == 1
    headers = calls[0][1]['headers']
    assert headers['Authorization'] == f'Bearer {TOKEN}'


def test_list_issue_comments_without_token(monkeypatch, sample_comments):
    """Without a token no Authorization header is sent."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_comments)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)

    assert len(calls) == 1
    headers = calls[0][1].get('headers') or {}
    assert 'Authorization' not in headers


# Tests for create_installation_access_token

@pytest.fixture
def rsa_key_pair():
    """
    Generates an RSA key pair for signing/verifying JWTs in the tests.

    Returns a dict with:
        private_key_pem: PEM-encoded private key (passed to the function under test)
        public_key: public key object (used to verify the JWT signature)
    """
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_key_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()).decode()
    return {'private_key_pem': private_key_pem, 'public_key': private_key.public_key()}


def decode_and_verify_jwt(jwt_string, public_key):
    """Decodes and verifies an RS256-signed JWT (as required by the GitHub API)."""
    import base64
    import json

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    def b64url_decode(data):
        padding_needed = '=' * (-len(data) % 4)
        return base64.urlsafe_b64decode(data + padding_needed)

    header_b64, payload_b64, signature_b64 = jwt_string.split('.')
    public_key.verify(b64url_decode(signature_b64),
                      f'{header_b64}.{payload_b64}'.encode(),
                      padding.PKCS1v15(), hashes.SHA256())
    return json.loads(b64url_decode(payload_b64))


def test_create_installation_access_token(monkeypatch, rsa_key_pair):
    """Requests an installation access token via POST, authorized by a signed JWT."""
    response_data = {'token': TOKEN, 'expires_at': '2027-01-01T00:00:00Z'}
    calls = []

    def mock_post(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(response_data)

    monkeypatch.setattr(rest_common.requests, 'post', mock_post)

    result = github_rest.create_installation_access_token(APP_ID, rsa_key_pair['private_key_pem'],
                                                          INSTALLATION_ID, api_url=GITHUB_API_URL)

    # response is returned as dict
    assert result == response_data

    # correct endpoint
    expected_url = f'{GITHUB_API_URL}/app/installations/{INSTALLATION_ID}/access_tokens'
    assert calls[0][0] == expected_url

    # request authorized by a JWT signed with the given private key
    authorization = calls[0][1]['headers']['Authorization']
    assert authorization.startswith('Bearer ')
    claims = decode_and_verify_jwt(authorization[len('Bearer '):], rsa_key_pair['public_key'])
    assert claims['iss'] == str(APP_ID)
    # expiration must be at most 10 minutes after issuance (GitHub requirement)
    assert 0 < claims['exp'] - claims['iat'] <= 600


def test_create_installation_access_token_error(monkeypatch, rsa_key_pair):
    """Invalid app credentials (HTTP 401) raise APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': 'Bad credentials'}, status_code=401))

    with pytest.raises(github_rest.APIAuthError):
        github_rest.create_installation_access_token(APP_ID, rsa_key_pair['private_key_pem'],
                                                     INSTALLATION_ID, api_url=GITHUB_API_URL)


def test_create_installation_access_token_forbidden(monkeypatch, rsa_key_pair):
    """Forbidden access (HTTP 403) also raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': 'Forbidden'}, status_code=403))

    with pytest.raises(github_rest.APIAuthError):
        github_rest.create_installation_access_token(APP_ID, rsa_key_pair['private_key_pem'],
                                                     INSTALLATION_ID, api_url=GITHUB_API_URL)


def test_list_issue_comments_with_token_auth_error(monkeypatch):
    """An invalid token (HTTP 401) raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Bad credentials'}, status_code=401))

    with pytest.raises(github_rest.APIAuthError):
        github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL, token=TOKEN)


# Tests for get_pull

@pytest.fixture
def sample_pr():
    return {
        "number": PR_NUMBER,
        "title": "Add Awesome Software 1.2.3",
        "base": {"ref": "main"},
        "merged": False,
        "state": "open",
    }


def test_get_pull(monkeypatch, sample_pr):
    """A single pull request is returned as a dict."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_pr)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    pr = github_rest.get_pull(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL, token=TOKEN)

    assert pr == sample_pr
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/pulls/{PR_NUMBER}"
    assert calls[0][0] == expected_url
    # a provided token is sent as a Bearer token in the Authorization header
    assert calls[0][1]['headers']['Authorization'] == f'Bearer {TOKEN}'


def test_get_pull_without_token(monkeypatch, sample_pr):
    """Without a token no Authorization header is sent (public repos)."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_pr)

    monkeypatch.setattr(rest_common.requests, 'get', mock_get)

    github_rest.get_pull(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)

    headers = calls[0][1].get('headers') or {}
    assert 'Authorization' not in headers


def test_get_pull_not_found(monkeypatch):
    """Unknown repository/PR raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(github_rest.APINotFound):
        github_rest.get_pull(REPO_NAME, 99999, api_url=GITHUB_API_URL, token=TOKEN)


def test_get_pull_auth_error(monkeypatch):
    """Insufficient permissions for a private repo (HTTP 403) raise APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Forbidden'}, status_code=403))

    with pytest.raises(github_rest.APIAuthError):
        github_rest.get_pull(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL, token=TOKEN)


# Tests for creating and editing issue comments

COMMENT_BODY = 'job submitted!'


def test_create_issue_comment(monkeypatch):
    """Creates a comment and returns the created comment as a dict."""
    created = {"id": COMMENT_ID, "body": COMMENT_BODY}
    calls = []

    def mock_post(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(created)

    monkeypatch.setattr(rest_common.requests, 'post', mock_post)

    comment = github_rest.create_issue_comment(REPO_NAME, PR_NUMBER, COMMENT_BODY,
                                               TOKEN, api_url=GITHUB_API_URL)

    assert comment == created
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/{PR_NUMBER}/comments"
    assert calls[0][0] == expected_url
    # token is sent as a Bearer token in the Authorization header
    assert calls[0][1]['headers']['Authorization'] == f'Bearer {TOKEN}'
    # comment body is sent as JSON payload
    assert calls[0][1]['json'] == {'body': COMMENT_BODY}


def test_create_issue_comment_not_found(monkeypatch):
    """Unknown repository/PR raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(github_rest.APINotFound):
        github_rest.create_issue_comment(REPO_NAME, PR_NUMBER, COMMENT_BODY,
                                         TOKEN, api_url=GITHUB_API_URL)


def test_create_issue_comment_auth_error(monkeypatch):
    """Invalid token (HTTP 401) raises APIAuthError."""
    monkeypatch.setattr(rest_common.requests, 'post',
                        lambda url, **kwargs: MockResponse({'message': 'Bad credentials'}, status_code=401))

    with pytest.raises(github_rest.APIAuthError):
        github_rest.create_issue_comment(REPO_NAME, PR_NUMBER, COMMENT_BODY,
                                         TOKEN, api_url=GITHUB_API_URL)


def test_edit_issue_comment(monkeypatch):
    """Edits a comment and returns the updated comment as a dict."""
    edited = {"id": COMMENT_ID, "body": COMMENT_BODY + ' (updated)'}
    calls = []

    def mock_patch(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(edited)

    monkeypatch.setattr(rest_common.requests, 'patch', mock_patch)

    comment = github_rest.edit_issue_comment(REPO_NAME, COMMENT_ID, COMMENT_BODY + ' (updated)',
                                             TOKEN, api_url=GITHUB_API_URL)

    assert comment == edited
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/comments/{COMMENT_ID}"
    assert calls[0][0] == expected_url
    assert calls[0][1]['headers']['Authorization'] == f'Bearer {TOKEN}'
    assert calls[0][1]['json'] == {'body': COMMENT_BODY + ' (updated)'}


def test_edit_issue_comment_not_found(monkeypatch):
    """Unknown comment id raises APINotFound."""
    monkeypatch.setattr(rest_common.requests, 'patch',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(github_rest.APINotFound):
        github_rest.edit_issue_comment(REPO_NAME, 12345, COMMENT_BODY, TOKEN, api_url=GITHUB_API_URL)
