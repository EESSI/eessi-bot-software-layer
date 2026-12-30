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
Thin wrapper around the GitLab REST API, covering the endpoints used by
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
import logging
from urllib.parse import quote

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common
from connections.rest_common import (APIError, APIAuthError, APINotFound,  # noqa: F401 (re-exported)
                                     MAX_PER_PAGE)

# Default base URL of the GitLab API (used for gitlab.com); connection
# layers may use it when assembling a Connection for a GitLab instance
# whose API URL is not explicitly configured
DEFAULT_API_URL = "https://gitlab.com/api/v4"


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
    return {"PRIVATE-TOKEN": token}


def _request(conn, method, url, params=None, json_body=None, headers=None):
    """
    Performs an API request (e.g., GET, POST, PUT) and returns the response.

    Delegates to the generic request function in connections/rest_common.py,
    adding the HTTP headers for authenticating the request with the token
    stored in the given connection, and passing on the connection's timeout;
    explicitly provided headers take precedence.

    Args:
        conn (rest_common.Connection): connection to the GitLab API
        method (string): HTTP method of the request (e.g. 'GET', 'POST')
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request
        json_body (dict, optional): payload to be sent as JSON
        headers (dict, optional): additional HTTP headers to send with the
            request; these take precedence over the headers determined for
            the connection's token

    Returns:
        Response (requests.Response)
    """
    all_headers = {**_auth_headers(conn.token), **(headers or {})}
    return rest_common.request(method, url, params=params, json_body=json_body,
                               headers=all_headers, timeout=conn.timeout)


def _follow_pagination(conn, url, first_resp, params):
    """
    Generator over the pages of a paginated GitLab API response.

    Follows the 'X-Next-Page' response header to fetch all pages. In contrast
    to the GitHub API, the URLs of subsequent pages are not provided by the
    GitLab API; hence the URL of the initial request is re-used, extended
    with a 'page' parameter for subsequent requests. All other query
    parameters (e.g., 'per_page') are re-sent as well.

    Args:
        conn (rest_common.Connection): connection to the GitLab API
        url (string): URL of the initial request; re-used for subsequent
            requests to fetch further pages
        first_resp (requests.Response): response for the first page
        params (dict): query parameters used for the initial request;
            extended with a 'page' parameter for subsequent requests

    Yields:
        Decoded JSON response of each page (usually a list)
    """
    resp = first_resp
    while True:
        yield resp.json()
        next_page = resp.headers.get("X-Next-Page")
        if not next_page:
            break
        page_params = dict(params)
        page_params["page"] = next_page
        resp = _request(conn, "GET", url, params=page_params)


def list_mr_notes(conn, repo_name, mr_number, per_page=MAX_PER_PAGE):
    """
    Lists the comments (aka notes) of a merge request, ignoring system notes.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes'.

    Args:
        conn (rest_common.Connection): connection to the GitLab API
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        per_page (int): number of results per page

    Returns:
        List of notes (each note represented by a dictionary)
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{conn.api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes"
    params = {"per_page": per_page, "activity_filter": "only_comments", "sort": "asc"}
    resp = _request(conn, "GET", url, params=params)

    notes = []
    for page in _follow_pagination(conn, url, resp, params):
        notes.extend(page)

    logging.debug(f"list_mr_notes(): retrieved {len(notes)} notes "
                  f"for MR {mr_number} of project {repo_name}")
    return notes


def get_mr_note(conn, repo_name, mr_number, note_id):
    """
    Gets a single note of a merge request.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes/{note_id}'.

    Args:
        conn (rest_common.Connection): connection to the GitLab API
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        note_id (int): id of the note

    Returns:
        Note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{conn.api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes/{note_id}"
    resp = _request(conn, "GET", url)

    note = resp.json()
    logging.debug(f"get_mr_note(): retrieved note {note_id} "
                  f"of MR {mr_number} of project {repo_name}")
    return note


def get_user(conn, user_id):
    """
    Gets a single user.

    Uses the GitLab REST API endpoint 'GET /users/{user_id}'.

    Args:
        conn (rest_common.Connection): connection to the GitLab API
        user_id (int): id of the user

    Returns:
        User represented by a dictionary
    """
    url = f"{conn.api_url}/users/{user_id}"
    resp = _request(conn, "GET", url)

    user = resp.json()
    logging.debug(f"get_user(): retrieved user {user_id}")
    return user


def get_current_user(conn):
    """
    Gets the user corresponding to the connection's access token.

    Uses the GitLab REST API endpoint 'GET /user'. Since it requires a valid
    token, it can be used to verify a connection to a GitLab instance.

    Args:
        conn (rest_common.Connection): connection to the GitLab API

    Returns:
        User represented by a dictionary
    """
    url = f"{conn.api_url}/user"
    resp = _request(conn, "GET", url)

    user = resp.json()
    logging.debug(f"get_current_user(): retrieved current user '{user.get('username')}'")
    return user


def create_mr_note(conn, repo_name, mr_number, body):
    """
    Creates a note (comment) for a merge request.

    Uses the GitLab REST API endpoint
    'POST /projects/{id}/merge_requests/{merge_request_iid}/notes'.

    Args:
        conn (rest_common.Connection): connection to the GitLab API (requires
            a token with permission to create notes)
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        body (string): body of the note to be created

    Returns:
        Created note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{conn.api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes"
    resp = _request(conn, "POST", url, json_body={"body": body})

    note = resp.json()
    logging.debug(f"create_mr_note(): created note {note.get('id')} "
                  f"for MR {mr_number} of project {repo_name}")
    return note


def edit_mr_note(conn, repo_name, mr_number, note_id, body):
    """
    Edits a note (comment) of a merge request.

    Uses the GitLab REST API endpoint
    'PUT /projects/{id}/merge_requests/{merge_request_iid}/notes/{note_id}'.

    Args:
        conn (rest_common.Connection): connection to the GitLab API (requires
            a token with permission to edit notes)
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        note_id (int): id of the note to be edited
        body (string): new body of the note

    Returns:
        Updated note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{conn.api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes/{note_id}"
    resp = _request(conn, "PUT", url, json_body={"body": body})

    note = resp.json()
    logging.debug(f"edit_mr_note(): edited note {note_id} "
                  f"of MR {mr_number} of project {repo_name}")
    return note
