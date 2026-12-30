# Tests for 'connections/gitlab.py' of the EESSI build-and-deploy bot,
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
from unittest.mock import patch

# Third party imports (anything installed into the local Python environment)
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import gitlab
from connections import rest_common
from tools import config


PAT_ENV_VAR_NAME = "GITLAB_PROJECT_ACCESS_TOKEN"
ACCESS_TOKEN = "gl_access_token_123"

INSTANCE_URL = "https://gitlab.example.com"
API_TIMEOUT = 12
API_URL = f"{INSTANCE_URL}/api/v4"


def mock_read_config():
    """Provides a config with a GitLab section mimicking a bot configuration."""
    return {
        config.SECTION_GITLAB: {
            config.GITLAB_SETTING_API_URL: API_URL,
            config.GITLAB_SETTING_API_TIMEOUT: str(API_TIMEOUT),
        }
    }


@pytest.fixture(autouse=True)
def reset_connection():
    """Resets the module-level connection before and after each test."""
    gitlab._conn = None
    yield
    gitlab._conn = None


# Tests for connect()

def test_connect_builds_connection(monkeypatch):
    """connect() builds a Connection from config values and the access token."""
    monkeypatch.setattr(config, 'read_config', mock_read_config)
    monkeypatch.setenv(PAT_ENV_VAR_NAME, ACCESS_TOKEN)

    with patch("connections.gitlab.gitlab_rest.get_current_user") as mock_get_current_user:
        gitlab.connect()

        # verification is performed via gitlab_rest.get_current_user()
        mock_get_current_user.assert_called_once()
        conn = mock_get_current_user.call_args[0][0]

    # connection carries the API URL as configured (no derivation), the token
    # from the environment variable, and the configured timeout
    assert isinstance(conn, rest_common.Connection)
    assert conn.api_url == API_URL
    assert conn.token == ACCESS_TOKEN
    assert conn.timeout == API_TIMEOUT

    # connect() stores the connection as module-level '_conn'
    assert gitlab._conn == conn

    # connect() unsets the environment variable holding the access token
    assert os.getenv(PAT_ENV_VAR_NAME) is None


def test_connect_tolerates_trailing_slash_in_api_url(monkeypatch):
    """A trailing slash in the configured API URL does not break API calls
    (URLs are joined as '{api_url}/{endpoint}')."""
    cfg = mock_read_config()
    cfg[config.SECTION_GITLAB][config.GITLAB_SETTING_API_URL] = API_URL + '/'
    monkeypatch.setattr(config, 'read_config', lambda: cfg)
    monkeypatch.setenv(PAT_ENV_VAR_NAME, ACCESS_TOKEN)

    with patch("connections.gitlab.gitlab_rest.get_current_user"):
        gitlab.connect()

    assert gitlab._conn.api_url == API_URL


def test_connect_missing_api_url_exits(monkeypatch, capfd):
    """A missing API URL setting is fatal (fail early at startup)."""
    cfg = mock_read_config()
    del cfg[config.SECTION_GITLAB][config.GITLAB_SETTING_API_URL]
    monkeypatch.setattr(config, 'read_config', lambda: cfg)
    monkeypatch.setenv(PAT_ENV_VAR_NAME, ACCESS_TOKEN)

    with patch("connections.gitlab.gitlab_rest.get_current_user") as mock_get_current_user:
        with pytest.raises(SystemExit):
            gitlab.connect()

        # the missing setting is detected before any API call is attempted
        mock_get_current_user.assert_not_called()

    # error message mentions the missing setting
    assert config.GITLAB_SETTING_API_URL in capfd.readouterr().err


def test_connect_missing_token_exits(monkeypatch, capfd):
    """A missing access token is fatal (bot's logging.error exits)."""
    monkeypatch.setattr(config, 'read_config', mock_read_config)
    monkeypatch.delenv(PAT_ENV_VAR_NAME, raising=False)

    with pytest.raises(SystemExit):
        gitlab.connect()

    # error message mentions the environment variable
    assert PAT_ENV_VAR_NAME in capfd.readouterr().err


def test_connect_verification_failure_exits(monkeypatch, capfd):
    """A failed connection verification (e.g. invalid token) is fatal."""
    monkeypatch.setattr(config, 'read_config', mock_read_config)
    monkeypatch.setenv(PAT_ENV_VAR_NAME, ACCESS_TOKEN)

    def raise_auth_error(conn):
        raise rest_common.APIAuthError("401 Unauthorized")

    with patch("connections.gitlab.gitlab_rest.get_current_user", side_effect=raise_auth_error):
        with pytest.raises(SystemExit):
            gitlab.connect()

    assert "Failed to verify GitLab connection" in capfd.readouterr().err


# Tests for get_instance()

def test_get_instance_creates_connection_once(monkeypatch):
    """Repeated get_instance() calls return the cached connection without
    re-connecting or re-verifying."""
    monkeypatch.setattr(config, 'read_config', mock_read_config)
    monkeypatch.setenv(PAT_ENV_VAR_NAME, ACCESS_TOKEN)

    with patch("connections.gitlab.gitlab_rest.get_current_user") as mock_get_current_user:
        conn = gitlab.get_instance()
        assert isinstance(conn, rest_common.Connection)
        assert conn.api_url == API_URL
        assert conn.token == ACCESS_TOKEN

        # further calls return the same connection and do not trigger
        # additional verifications
        assert gitlab.get_instance() is conn
        assert mock_get_current_user.call_count == 1
