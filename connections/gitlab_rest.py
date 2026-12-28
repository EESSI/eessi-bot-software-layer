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
Thin wrapper around the GitLab REST API, intended as a replacement for the
parts of python-gitlab that are used by this project.

The functions in this module are stateless: all required information (e.g.,
API URL, authentication token) is passed via arguments, and the decoded JSON
responses (plain dictionaries/lists) are returned rather than library-
specific objects.

Shared functionality (exception hierarchy, response checking, generic
request function) is provided by connections/rest_common.py.
"""

# Standard library imports
import logging
from urllib.parse import quote

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common
from connections.rest_common import (APIError, APIAuthError, APINotFound,  # noqa: F401 (re-exported)
                                     MAX_PER_PAGE)

# Default base URL of the GitLab API (used for gitlab.com)
DEFAULT_API_URL = "https://gitlab.com/api/v4"


def _auth_headers(token):
    """
    Determines the HTTP headers for authenticating a request.

    Args:
        token (string or None): access token to authenticate the request

    Returns:
        Dictionary of HTTP headers (empty if no token is provided)
    """
    if token is None:
        return {}
    return {"PRIVATE-TOKEN": token}


def _request(method, url, params=None, json_body=None, token=None, headers=None):
    """
    Performs an API request (e.g., GET, POST, PUT) and returns the response.

    Delegates to the generic request function in connections/rest_common.py,
    adding the HTTP headers for authenticating the request with the given
    token; explicitly provided headers take precedence.

    Args:
        method (string): HTTP method of the request (e.g. 'GET', 'POST')
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request
        json_body (dict, optional): payload to be sent as JSON
        token (string, optional): access token to authenticate the request
        headers (dict, optional): additional HTTP headers to send with the
            request; these take precedence over the headers determined for
            the given token

    Returns:
        Response (requests.Response)
    """
    all_headers = {**_auth_headers(token), **(headers or {})}
    return rest_common.request(method, url, params=params, json_body=json_body, headers=all_headers)


def _follow_pagination(url, first_resp, params):
    """
    Generator over the pages of a paginated GitLab API response.

    Follows the 'X-Next-Page' response header to fetch all pages. In contrast
    to the GitHub API, the URLs of subsequent pages are not provided by the
    GitLab API; hence the URL of the initial request is re-used, extended
    with a 'page' parameter for subsequent requests. All other query
    parameters (e.g., 'per_page') are re-sent as well.

    Args:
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
        resp = _request("GET", url, params=page_params)


def list_mr_notes(repo_name, mr_number, per_page=MAX_PER_PAGE, token=None, api_url=DEFAULT_API_URL):
    """
    Lists the comments (aka notes) of a merge request, ignoring system notes.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes'.

    Args:
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        per_page (int): number of results per page
        token (string, optional): access token to authenticate the request
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        List of notes (each note represented by a dictionary)
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes"
    params = {"per_page": per_page, "activity_filter": "only_comments", "sort": "asc"}
    resp = _request("GET", url, params=params, token=token)

    notes = []
    for page in _follow_pagination(url, resp, params):
        notes.extend(page)

    logging.debug(f"list_mr_notes(): retrieved {len(notes)} notes "
                  f"for MR {mr_number} of project {repo_name}")
    return notes


def get_mr_note(repo_name, mr_number, note_id, token=None, api_url=DEFAULT_API_URL):
    """
    Gets a single note of a merge request.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes/{note_id}'.

    Args:
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        note_id (int): id of the note
        token (string, optional): access token to authenticate the request
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        Note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes/{note_id}"
    resp = _request("GET", url, token=token)

    note = resp.json()
    logging.debug(f"get_mr_note(): retrieved note {note_id} "
                  f"of MR {mr_number} of project {repo_name}")
    return note


def get_user(user_id, token=None, api_url=DEFAULT_API_URL):
    """
    Gets a single user.

    Uses the GitLab REST API endpoint 'GET /users/{user_id}'.

    Args:
        user_id (int): id of the user
        token (string, optional): access token to authenticate the request
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        User represented by a dictionary
    """
    url = f"{api_url}/users/{user_id}"
    resp = _request("GET", url, token=token)

    user = resp.json()
    logging.debug(f"get_user(): retrieved user {user_id}")
    return user


def get_current_user(token=None, api_url=DEFAULT_API_URL):
    """
    Gets the user corresponding to the given access token.

    Uses the GitLab REST API endpoint 'GET /user'. Since it requires a valid
    token, it can be used to verify a connection to a GitLab instance.

    Args:
        token (string, optional): access token to authenticate the request
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        User represented by a dictionary
    """
    url = f"{api_url}/user"
    resp = _request("GET", url, token=token)

    user = resp.json()
    logging.debug(f"get_current_user(): retrieved current user '{user.get('username')}'")
    return user


def create_mr_note(repo_name, mr_number, body, token, api_url=DEFAULT_API_URL):
    """
    Creates a note (comment) for a merge request.

    Uses the GitLab REST API endpoint
    'POST /projects/{id}/merge_requests/{merge_request_iid}/notes'.

    Args:
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        body (string): body of the note to be created
        token (string): access token to authenticate the request (required,
            since creating notes is only possible for authenticated users)
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        Created note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes"
    resp = _request("POST", url, json_body={"body": body}, token=token)

    note = resp.json()
    logging.debug(f"create_mr_note(): created note {note.get('id')} "
                  f"for MR {mr_number} of project {repo_name}")
    return note


def edit_mr_note(repo_name, mr_number, note_id, body, token, api_url=DEFAULT_API_URL):
    """
    Edits a note (comment) of a merge request.

    Uses the GitLab REST API endpoint
    'PUT /projects/{id}/merge_requests/{merge_request_iid}/notes/{note_id}'.

    Args:
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        note_id (int): id of the note to be edited
        body (string): new body of the note
        token (string): access token to authenticate the request (required,
            since editing notes is only possible for authenticated users)
        api_url (string, optional): base URL of the GitLab API
            (default: DEFAULT_API_URL)

    Returns:
        Updated note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes/{note_id}"
    resp = _request("PUT", url, json_body={"body": body}, token=token)

    note = resp.json()
    logging.debug(f"edit_mr_note(): edited note {note_id} "
                  f"of MR {mr_number} of project {repo_name}")
    return note
