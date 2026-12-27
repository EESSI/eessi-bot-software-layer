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
from connections.github_rest import APIError, APINotFound


# Fictional GitHub Enterprise Server instance, mirroring the use of a
# fictional GitLab instance in tests/test_connections_gitlab_rest.py
GITHUB_API_URL = 'https://github.example.com/api/v3'

# Uppercase constants for the components of the API URLs used in the tests,
# so that fixed parts of the API paths are clearly distinguishable from
# parameters
REPO_NAME = 'owner/repo'
PR_NUMBER = 42
COMMENT_ID = 1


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

    monkeypatch.setattr(github_rest.requests, 'get', mock_get)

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

    monkeypatch.setattr(github_rest.requests, 'get', mock_get)

    comments = github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)

    assert comments == sample_comments + third_comment
    assert len(urls) == 2
    assert urls[1] == next_page_url


def test_list_issue_comments_not_found(monkeypatch):
    """Unknown repository/PR raises APINotFound."""
    monkeypatch.setattr(github_rest.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(APINotFound):
        github_rest.list_issue_comments('owner/nonexistent', PR_NUMBER, api_url=GITHUB_API_URL)


def test_list_issue_comments_other_error(monkeypatch):
    """Other HTTP errors raise APIError."""
    monkeypatch.setattr(github_rest.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Server Error'}, status_code=500))

    with pytest.raises(APIError):
        github_rest.list_issue_comments(REPO_NAME, PR_NUMBER, api_url=GITHUB_API_URL)


# Tests for get_issue_comment

def test_get_issue_comment(monkeypatch, sample_comments):
    """A single comment is returned as a dict."""
    calls = []

    def mock_get(url, **kwargs):
        calls.append((url, kwargs))
        return MockResponse(sample_comments[0])

    monkeypatch.setattr(github_rest.requests, 'get', mock_get)

    comment = github_rest.get_issue_comment(REPO_NAME, COMMENT_ID, api_url=GITHUB_API_URL)

    assert comment == sample_comments[0]
    expected_url = f"{GITHUB_API_URL}/repos/{REPO_NAME}/issues/comments/{COMMENT_ID}"
    assert calls[0][0] == expected_url


def test_get_issue_comment_not_found(monkeypatch):
    """Unknown comment id raises APINotFound."""
    monkeypatch.setattr(github_rest.requests, 'get',
                        lambda url, **kwargs: MockResponse({'message': 'Not Found'}, status_code=404))

    with pytest.raises(APINotFound):
        github_rest.get_issue_comment(REPO_NAME, 12345, api_url=GITHUB_API_URL)
