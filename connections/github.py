# This file is part of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Bob Droege (@bedroge)
# author: Hafsa Naeem (@hafsa-naeem)
# author: Jacob Ziemke (@jacobz137)
# author: Lara Ramona Peeters (@laraPPr)
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#

# Standard library imports
from datetime import datetime, timedelta, timezone

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import github_rest, rest_common
from tools import config, logging

# Information about the current installation access token (dictionary as
# returned by github_rest.create_installation_access_token; includes 'token'
# and 'expires_at'); None if no token has been created yet
_token_info = None

# API URL and timeout read from the configuration when a token is created
_api_url = None
_timeout = None

# Tokens are renewed when less than this amount of time remains before they
# expire (installation access tokens are valid for 1 hour)
TOKEN_REFRESH_MARGIN = timedelta(minutes=30)


def parse_expires_at(expires_at):
    """
    Parses the expiration timestamp of an installation access token.

    Args:
        expires_at (string): expiration timestamp in ISO 8601 format, as
            returned by the GitHub API (e.g. '2027-01-01T00:00:00Z')

    Returns:
        Timezone-aware datetime corresponding to the timestamp
    """
    return datetime.fromisoformat(expires_at.replace('Z', '+00:00'))


def connect():
    """
    Creates an installation access token for the GitHub App installation
    defined via the bot's configuration, and stores it together with the
    connection parameters read from the configuration.

    Creating the token involves an authenticated request to the GitHub API
    (authorized by a JWT signed with the GitHub App's private key); hence,
    a successful call to this function also verifies the app credentials
    and the installation id. Exits if the token cannot be created.

    Args:
        No arguments

    Returns:
        None (implicit)
    """
    global _token_info, _api_url, _timeout
    cfg = config.read_config()
    github_cfg = cfg[config.SECTION_GITHUB]
    app_id = github_cfg.get(config.GITHUB_SETTING_APP_ID)
    installation_id = github_cfg.get(config.GITHUB_SETTING_INSTALLATION_ID)
    private_key_path = github_cfg.get(config.GITHUB_SETTING_PRIVATE_KEY)
    _timeout = int(github_cfg.get(config.GITHUB_SETTING_API_TIMEOUT, 10))
    _api_url = github_cfg.get(config.GITHUB_SETTING_API_URL)
    if not _api_url:
        logging.error(f"Setting '{config.GITHUB_SETTING_API_URL}' in section "
                      f"'{config.SECTION_GITHUB}' of the configuration is missing or empty!")

    try:
        with open(private_key_path, 'r') as private_key_file:
            private_key = private_key_file.read()

        _token_info = github_rest.create_installation_access_token(app_id, private_key,
                                                                   installation_id,
                                                                   api_url=_api_url,
                                                                   timeout=_timeout)
    except Exception as err:
        logging.error(f"Failed to connect to GitHub: {err}")


def get_instance():
    """
    Returns a connection to GitHub (as a rest_common.Connection), based on an
    installation access token for the GitHub App installation defined via the
    bot's configuration.

    Creates a new token if none exists yet or if the existing one expires in
    less than TOKEN_REFRESH_MARGIN; otherwise reuses the cached token.

    Args:
        No arguments

    Returns:
        Connection (rest_common.Connection)
    """
    if _token_info is None:
        connect()
    else:
        expires_at = parse_expires_at(_token_info.get('expires_at'))
        if datetime.now(timezone.utc) > (expires_at - TOKEN_REFRESH_MARGIN):
            connect()

    return rest_common.Connection(api_url=_api_url, token=_token_info['token'],
                                  timeout=_timeout)
