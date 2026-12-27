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
"""

# Standard library imports
import logging
from urllib.parse import quote

# Third party imports (anything installed into the local Python environment)
import requests


class APIError(Exception):
    """Raised when a request to the GitLab API fails."""


class APINotFound(APIError):
    """Raised when a request to the GitLab API returns a 404 response."""


class APIAuthError(APIError):
    """Raised when a request to the GitLab API returns a 401 or 403 response
    (e.g., invalid or missing credentials, insufficient permissions)."""


# Default base URL of the GitLab API (used for gitlab.com)
DEFAULT_API_URL = "https://gitlab.com/api/v4"

# Maximum value supported by the GitLab API for the 'per_page' argument
MAX_PER_PAGE = 100


def _map_http_error(status_code):
    """
    Maps an HTTP status code to the corresponding exception.

    Args:
        status_code (int): HTTP status code of the API response

    Returns:
        Exception class to be raised for the status code
    """
    if status_code == 404:
        return APINotFound
    if status_code in (401, 403):
        return APIAuthError
    return APIError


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


def _get(url, params=None, token=None):
    """
    Performs a GET request and returns the response.

    Args:
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request
        token (string, optional): access token to authenticate the request

    Returns:
        Response (requests.Response)

    Raises:
        APINotFound: if the API returns a 404 response
        APIAuthError: if the API returns a 401 or 403 response
        APIError: if the API returns any other error response (status >= 400)
    """
    resp = requests.get(url, params=params, headers=_auth_headers(token))
    if resp.status_code >= 400:
        exc_class = _map_http_error(resp.status_code)
        raise exc_class(f"GET {url} failed with status {resp.status_code}")
    return resp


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
        resp = _get(url, params=page_params)


def list_mr_notes(api_url, repo_name, mr_number, per_page=MAX_PER_PAGE, token=None):
    """
    Lists the comments (aka notes) of a merge request, ignoring system notes.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes'.

    Args:
        api_url (string): base URL of the GitLab API
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        per_page (int): number of results per page
        token (string, optional): access token to authenticate the request

    Returns:
        List of notes (each note represented by a dictionary)
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes"
    params = {"per_page": per_page, "activity_filter": "only_comments", "sort": "asc"}
    resp = _get(url, params=params, token=token)

    notes = []
    for page in _follow_pagination(url, resp, params):
        notes.extend(page)

    logging.debug(f"list_mr_notes(): retrieved {len(notes)} notes "
                  f"for MR {mr_number} of project {repo_name}")
    return notes


def get_mr_note(api_url, repo_name, mr_number, note_id, token=None):
    """
    Gets a single note of a merge request.

    Uses the GitLab REST API endpoint
    'GET /projects/{id}/merge_requests/{merge_request_iid}/notes/{note_id}'.

    Args:
        api_url (string): base URL of the GitLab API
        repo_name (string): full name of the project (e.g. 'group/project')
        mr_number (int): iid of the merge request
        note_id (int): id of the note
        token (string, optional): access token to authenticate the request

    Returns:
        Note represented by a dictionary
    """
    # project paths need to be URL-encoded (e.g. 'group/project' -> 'group%2Fproject')
    url = f"{api_url}/projects/{quote(repo_name, safe='')}/merge_requests/{mr_number}/notes/{note_id}"
    resp = _get(url, token=token)

    note = resp.json()
    logging.debug(f"get_mr_note(): retrieved note {note_id} "
                  f"of MR {mr_number} of project {repo_name}")
    return note


def get_user(api_url, user_id, token=None):
    """
    Gets a single user.

    Uses the GitLab REST API endpoint 'GET /users/{user_id}'.

    Args:
        api_url (string): base URL of the GitLab API
        user_id (int): id of the user
        token (string, optional): access token to authenticate the request

    Returns:
        User represented by a dictionary
    """
    url = f"{api_url}/users/{user_id}"
    resp = _get(url, token=token)

    user = resp.json()
    logging.debug(f"get_user(): retrieved user {user_id}")
    return user


def get_current_user(api_url, token=None):
    """
    Gets the user corresponding to the given access token.

    Uses the GitLab REST API endpoint 'GET /user'. Since it requires a valid
    token, it can be used to verify a connection to a GitLab instance.

    Args:
        api_url (string): base URL of the GitLab API
        token (string, optional): access token to authenticate the request

    Returns:
        User represented by a dictionary
    """
    url = f"{api_url}/user"
    resp = _get(url, token=token)

    user = resp.json()
    logging.debug(f"get_current_user(): retrieved current user '{user.get('username')}'")
    return user
