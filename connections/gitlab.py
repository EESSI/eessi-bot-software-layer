# This file is part of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Sondre Bergsvaag Risanger (@sondrebr)
#
# license: GPLv2
#

# Standard library imports
import os

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import gitlab_rest, rest_common
from tools import config, logging


_conn = None

# Name of the environment variable holding the GitLab project access token
PAT_ENV_VAR_NAME = "GITLAB_PROJECT_ACCESS_TOKEN"


def verify_connection(conn):
    """
    Verifies connection to a GitLab instance by retrieving the user
    corresponding to the connection's access token. Exits if verification
    fails.

    Args:
        conn (rest_common.Connection): connection to the GitLab API

    Returns:
        None (implicit)
    """
    try:
        # retrieving the current user tests the credentials stored in the
        # connection; invalid or missing credentials raise an exception
        # (e.g., APIAuthError for a 401 response)
        gitlab_rest.get_current_user(conn)
    except Exception as err:
        logging.error(f"Failed to verify GitLab connection: {err}")


def connect():
    """
    Creates a connection to a GitLab instance (as a rest_common.Connection),
    then verifies the connection.

    Args:
        No arguments

    Returns:
        None (implicit)
    """
    global _conn
    cfg = config.read_config()
    gitlab_cfg = cfg[config.SECTION_GITLAB]
    timeout = int(gitlab_cfg.get(config.GITLAB_SETTING_API_TIMEOUT, 10))
    api_url = gitlab_cfg.get(config.GITLAB_SETTING_API_URL)
    if not api_url:
        logging.error(f"Setting '{config.GITLAB_SETTING_API_URL}' in section "
                      f"'{config.SECTION_GITLAB}' of the configuration is missing or empty!")

    access_token = os.getenv('GITLAB_PROJECT_ACCESS_TOKEN')
    if access_token is None:
        logging.error(f"GitLab token is not available via ${PAT_ENV_VAR_NAME}!")
    else:
        del os.environ['GITLAB_PROJECT_ACCESS_TOKEN']

    # tolerate a trailing slash in the configured API URL (endpoints are
    # appended as '{api_url}/{endpoint}')
    _conn = rest_common.Connection(api_url=api_url.rstrip('/'), token=access_token, timeout=timeout)
    verify_connection(_conn)


def get_instance():
    """
    Returns a connection to a GitLab instance (as a rest_common.Connection).
    Creates a connection (including verification) if one does not exist yet;
    otherwise returns the cached connection without re-verifying it.

    Args:
        No arguments

    Returns:
        Connection (rest_common.Connection)
    """
    if not _conn:
        connect()
    return _conn
