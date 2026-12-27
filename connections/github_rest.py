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
Thin wrapper around the GitHub REST API, intended as a replacement for the
parts of PyGithub that are used by this project.

The functions in this module are stateless: all required information (e.g.,
API URL, authentication token) is passed via arguments, and the decoded JSON
responses (plain dictionaries/lists) are returned rather than library-
specific objects.
"""

# Standard library imports
import logging

# Third party imports (anything installed into the local Python environment)
import requests


class APIError(Exception):
    """Raised when a request to the GitHub API fails."""


class APINotFound(APIError):
    """Raised when a request to the GitHub API returns a 404 response."""


class APIAuthError(APIError):
    """Raised when a request to the GitHub API returns a 401 or 403 response."""


# Default base URL of the GitHub API (used for github.com)
DEFAULT_API_URL = "https://api.github.com"

# Maximum value supported by the GitHub API for the 'per_page' argument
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


def _get(url, params=None):
    """
    Performs a GET request and returns the response.

    Args:
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request

    Returns:
        Response (requests.Response)

    Raises:
        APINotFound: if the API returns a 404 response
        APIAuthError: if the API returns a 401 or 403 response
        APIError: if the API returns any other error response (status >= 400)
    """
    resp = requests.get(url, params=params)
    if resp.status_code >= 400:
        exc_class = _map_http_error(resp.status_code)
        raise exc_class(f"GET {url} failed with status {resp.status_code}")
    return resp


def _follow_pagination(first_resp):
    """
    Generator over the pages of a paginated GitHub API response.

    Follows the 'Link' header (rel="next") of each response to fetch all pages.
    Note that query parameters such as 'per_page' do not need to be passed
    again for subsequent pages: the URLs in the 'Link' header are complete,
    they include all query parameters of the initial request.

    Args:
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
        resp = _get(next_url)


def list_issue_comments(repo_name, pr_number, api_url=DEFAULT_API_URL, per_page=MAX_PER_PAGE):
    """
    Lists the comments of a pull request (via its issue comments).

    Uses the GitHub REST API endpoint
    'GET /repos/{owner}/{repo}/issues/{issue_number}/comments'.

    Args:
        repo_name (string): full name of the repository (e.g. 'user/repo')
        pr_number (int): number of the pull request
        api_url (string): base URL of the GitHub API
        per_page (int): number of results per page

    Returns:
        List of comments (each comment represented by a dictionary)
    """
    url = f"{api_url}/repos/{repo_name}/issues/{pr_number}/comments"
    resp = _get(url, params={"per_page": per_page})

    comments = []
    for page in _follow_pagination(resp):
        comments.extend(page)

    logging.debug(f"list_issue_comments(): retrieved {len(comments)} comments "
                  f"for PR {pr_number} of repo {repo_name}")
    return comments


def get_issue_comment(repo_name, comment_id, api_url=DEFAULT_API_URL):
    """
    Gets a single comment to a pull request.

    Uses the GitHub REST API endpoint
    'GET /repos/{owner}/{repo}/issues/comments/{comment_id}'.

    Args:
        repo_name (string): full name of the repository (e.g. 'user/repo')
        comment_id (int): id of the comment
        api_url (string): base URL of the GitHub API

    Returns:
        Comment represented by a dictionary
    """
    url = f"{api_url}/repos/{repo_name}/issues/comments/{comment_id}"
    resp = _get(url)

    comment = resp.json()
    logging.debug(f"get_issue_comment(): retrieved comment {comment_id} of repo {repo_name}")
    return comment
