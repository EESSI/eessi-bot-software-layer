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
Shared functionality for the REST API wrapper modules
(connections/github_rest.py and connections/gitlab_rest.py).

Provides the exception hierarchy, HTTP status code mapping, response
checking and a generic request function that are identical for the
supported Git hosting platforms.
"""

# Standard library imports
from dataclasses import dataclass

# Third party imports (anything installed into the local Python environment)
import requests


class APIError(Exception):
    """Raised when an API request fails."""


class APINotFound(APIError):
    """Raised when an API request returns a 404 response."""


class APIAuthError(APIError):
    """Raised when an API request returns a 401 or 403 response
    (e.g., invalid or missing credentials, insufficient permissions)."""


# Maximum value supported by the GitHub and GitLab APIs for the
# 'per_page' argument
MAX_PER_PAGE = 100


@dataclass(frozen=True)
class Connection:
    """
    Bundles all information the stateless functions of the platform-specific
    wrapper modules need to talk to a Git hosting platform API.

    Instances are created by the connection layers (connections/github.py
    and connections/gitlab.py), which own credential handling; the
    platform-specific wrapper modules treat them as read-only data.

    Attributes:
        api_url (string): base URL of the platform's API
            (e.g. 'https://api.github.com')
        token (string): access token sent with every request
            (empty string for unauthenticated requests)
        timeout (float or tuple, optional): how long to wait for the server
            to send data before giving up (see requests documentation);
            None (the default) waits indefinitely
    """
    api_url: str
    token: str = ''
    timeout: float = None


def map_http_error(status_code):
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


def check_response(method, url, resp):
    """
    Checks an API response and raises an exception if it reports an error.

    Args:
        method (string): HTTP method of the request
        url (string): URL the request was sent to
        resp (requests.Response): response to be checked

    Raises:
        APINotFound: if the API returns a 404 response
        APIAuthError: if the API returns a 401 or 403 response
        APIError: if the API returns any other error response (status >= 400)
    """
    if resp.status_code >= 400:
        exc_class = map_http_error(resp.status_code)
        raise exc_class(f"{method} {url} failed with status {resp.status_code}")


def request(method, url, params=None, json_body=None, headers=None, timeout=None):
    """
    Performs an API request (e.g., GET, POST, PUT, PATCH) and returns the
    response.

    In contrast to the functions in the platform-specific wrapper modules,
    this function does not handle authentication; the caller needs to
    determine the appropriate HTTP headers (e.g., for a token).

    Args:
        method (string): HTTP method of the request (e.g. 'GET', 'POST')
        url (string): URL to send the request to
        params (dict, optional): query parameters to send with the request
        json_body (dict, optional): payload to be sent as JSON
        headers (dict, optional): HTTP headers to send with the request
        timeout (float or tuple, optional): how long to wait for the server
            to send data before giving up (see requests documentation);
            None (the default) waits indefinitely

    Returns:
        Response (requests.Response)
    """
    # obtain the corresponding requests function (e.g. 'POST' -> requests.post)
    requester = getattr(requests, method.lower())
    resp = requester(url, params=params, json=json_body, headers=headers, timeout=timeout)
    check_response(method, url, resp)
    return resp
