# This file is part of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#
"""
Thin wrapper around the GitHub REST API, covering the endpoints used by
this project.

The functions in this module are stateless: all connection information
(API URL, access token, timeout) is passed via a rest_common.Connection
argument, and the decoded JSON responses (plain dictionaries/lists) are
returned rather than library-specific objects.

Shared functionality (exception hierarchy, response checking, generic
request function, Connection dataclass) is provided by
connections/rest_common.py.
"""

# Standard library imports
import base64
import json
import logging
import time

# Third party imports (anything installed into the local Python environment)
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common
from connections.rest_common import (APIError, APIAuthError, APINotFound,  # noqa: F401 (re-exported)
                                     MAX_PER_PAGE)

# Default base URL of the GitHub API (used for github.com); connection
# layers may use it when assembling a Connection for a GitHub instance
# whose API URL is not explicitly configured
DEFAULT_API_URL = "https://api.github.com"

# Validity period of the JWT used to authorize GitHub App requests (in
# seconds); GitHub requires a maximum of 10 minutes
JWT_LIFETIME = 600


def _auth_headers(token):
    """
    Determines the HTTP headers for authenticating a request.

    Args:
        token (string): access token to authenticate the request; an empty
            string indicates an unauthenticated request

    Returns:
        Dictionary of HTTP headers (empty if no token is provided)
    """
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _request(conn, method, url, params=None, json_body=None, headers=None):
    """
    Performs an API request (e.g., GET, POST, PATCH) and returns the response.

    Delegates to the generic request function in connections/rest_common.py,
    adding the HTTP headers for authenticating the request with the token
    stored in the given connection, and passing on the connection's timeout;
    explicitly provided headers take precedence.

    Args:
        conn (rest_common.Connection): connection to the GitHub API
        method (string): HTTP method of the request (e.g. 'GET', 'POST')
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request
        json_body (dict, optional): payload to be sent as JSON
        headers (dict, optional): additional HTTP headers to send with the
            request (e.g., a custom 'Authorization' header); these take
            precedence over the headers determined for the connection's
            token

    Returns:
        Response (requests.Response)
    """
    all_headers = {**_auth_headers(conn.token), **(headers or {})}
    return rest_common.request(method, url, params=params, json_body=json_body,
                               headers=all_headers, timeout=conn.timeout)


def _follow_pagination(conn, first_resp):
    """
    Generator over the pages of a paginated GitHub API response.

    Follows the 'Link' header (rel="next") of each response to fetch all pages.
    Note that query parameters such as 'per_page' do not need to be passed
    again for subsequent pages: the URLs in the 'Link' header are complete,
    they include all query parameters of the initial request.

    Args:
        conn (rest_common.Connection): connection to the GitHub API
        first_resp (requests.Response): response for the first page

    Yields:
        Decoded JSON response of each page (usually a list)
    """
    resp = first_resp
    while True:
        yield resp.json()
        next_url = resp.links.get("next", {}).get("url")
        if not next_url:
            break
        resp = _request(conn, "GET", next_url)


def _create_app_jwt(app_id, private_key):
    """
    Creates a JWT (JSON Web Token) for authorizing GitHub App requests.

    The JWT is signed with the given private key (RS256 algorithm). Its
    'iss' claim identifies the GitHub App, and it is valid for a limited
    period of time (see JWT_LIFETIME).

    Args:
        app_id (int or string): id of the GitHub App
        private_key (string): PEM-encoded private key of the GitHub App

    Returns:
        Signed JWT (string)
    """
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iat": now,
        "exp": now + JWT_LIFETIME,
        "iss": str(app_id),
    }

    def b64url_encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    signing_input = f"{b64url_encode(json.dumps(header).encode())}." \
                    f"{b64url_encode(json.dumps(claims).encode())}"
    key = serialization.load_pem_private_key(private_key.encode(), password=None)
    signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{b64url_encode(signature)}"


def list_issue_comments(conn, repo_name, pr_number, per_page=MAX_PER_PAGE):
    """
    Lists the comments of a pull request (via its issue comments).

    Uses the GitHub REST API endpoint
    'GET /repos/{owner}/{repo}/issues/{issue_number}/comments'.

    Args:
        conn (rest_common.Connection): connection to the GitHub API
        repo_name (string): full name of the repository (e.g. 'user/repo')
        pr_number (int): number of the pull request
        per_page (int): number of results per page

    Returns:
        List of comments (each comment represented by a dictionary)
    """
    url = f"{conn.api_url}/repos/{repo_name}/issues/{pr_number}/comments"
    resp = _request(conn, "GET", url, params={"per_page": per_page})

    comments = []
    for page in _follow_pagination(conn, resp):
        comments.extend(page)

    logging.debug(f"list_issue_comments(): retrieved {len(comments)} comments "
                  f"for PR {pr_number} of repo {repo_name}")
    return comments


def get_issue_comment(conn, repo_name, comment_id):
    """
    Gets a single comment to a pull request.

    Uses the GitHub REST API endpoint
    'GET /repos/{owner}/{repo}/issues/comments/{comment_id}'.

    Args:
        conn (rest_common.Connection): connection to the GitHub API
        repo_name (string): full name of the repository (e.g. 'user/repo')
        comment_id (int): id of the comment

    Returns:
        Comment represented by a dictionary
    """
    url = f"{conn.api_url}/repos/{repo_name}/issues/comments/{comment_id}"
    resp = _request(conn, "GET", url)

    comment = resp.json()
    logging.debug(f"get_issue_comment(): retrieved comment {comment_id} of repo {repo_name}")
    return comment


def get_pull(conn, repo_name, pr_number):
    """
    Gets a single pull request.

    Uses the GitHub REST API endpoint
    'GET /repos/{owner}/{repo}/pulls/{pull_number}'.

    Needed for information that is not included in all webhook payloads;
    e.g., payloads of issue comment events do not include the base branch
    of the pull request.

    Args:
        conn (rest_common.Connection): connection to the GitHub API
        repo_name (string): full name of the repository (e.g. 'user/repo')
        pr_number (int): number of the pull request

    Returns:
        Pull request represented by a dictionary
    """
    url = f"{conn.api_url}/repos/{repo_name}/pulls/{pr_number}"
    resp = _request(conn, "GET", url)

    pr = resp.json()
    logging.debug(f"get_pull(): retrieved PR {pr_number} of repo {repo_name}")
    return pr


def create_issue_comment(conn, repo_name, pr_number, body):
    """
    Creates a comment to a pull request.

    Uses the GitHub REST API endpoint
    'POST /repos/{owner}/{repo}/issues/{issue_number}/comments'.

    Args:
        conn (rest_common.Connection): connection to the GitHub API (requires
            a token with permission to create comments)
        repo_name (string): full name of the repository (e.g. 'user/repo')
        pr_number (int): number of the pull request
        body (string): body of the comment to be created

    Returns:
        Created comment represented by a dictionary
    """
    url = f"{conn.api_url}/repos/{repo_name}/issues/{pr_number}/comments"
    resp = _request(conn, "POST", url, json_body={"body": body})

    comment = resp.json()
    logging.debug(f"create_issue_comment(): created comment {comment.get('id')} "
                  f"for PR {pr_number} of repo {repo_name}")
    return comment


def edit_issue_comment(conn, repo_name, comment_id, body):
    """
    Edits a comment to a pull request.

    Uses the GitHub REST API endpoint
    'PATCH /repos/{owner}/{repo}/issues/comments/{comment_id}'.

    Args:
        conn (rest_common.Connection): connection to the GitHub API (requires
            a token with permission to edit comments)
        repo_name (string): full name of the repository (e.g. 'user/repo')
        comment_id (int): id of the comment to be edited
        body (string): new body of the comment

    Returns:
        Updated comment represented by a dictionary
    """
    url = f"{conn.api_url}/repos/{repo_name}/issues/comments/{comment_id}"
    resp = _request(conn, "PATCH", url, json_body={"body": body})

    comment = resp.json()
    logging.debug(f"edit_issue_comment(): edited comment {comment_id} of repo {repo_name}")
    return comment


def create_installation_access_token(app_id, private_key, installation_id, api_url=DEFAULT_API_URL,
                                     timeout=None):
    """
    Creates an installation access token for a GitHub App installation.

    Uses the GitHub REST API endpoint
    'POST /app/installations/{installation_id}/access_tokens', authorized by
    a JWT signed with the private key of the GitHub App.

    Note that the created token is only valid for a limited period of time
    (typically 1 hour); the expiration date is included in the response
    ('expires_at'). Caching the token and renewing it before expiration is
    left to the callers of this function.

    Args:
        app_id (int or string): id of the GitHub App
        private_key (string): PEM-encoded private key of the GitHub App
        installation_id (int or string): id of the installation the token is
            created for
        api_url (string, optional): base URL of the GitHub API
            (default: DEFAULT_API_URL)
        timeout (float or tuple, optional): how long to wait for the server
            to send data before giving up (see requests documentation);
            None (the default) waits indefinitely

    Returns:
        Installation access token info represented by a dictionary
        (includes 'token' and 'expires_at')
    """
    url = f"{api_url}/app/installations/{installation_id}/access_tokens"
    jwt = _create_app_jwt(app_id, private_key)
    resp = rest_common.request("POST", url, headers={"Authorization": f"Bearer {jwt}"},
                               timeout=timeout)

    token_info = resp.json()
    logging.debug(f"create_installation_access_token(): created access token "
                  f"for installation {installation_id} (expires at {token_info.get('expires_at')})")
    return token_info
