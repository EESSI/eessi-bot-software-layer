# Tests for 'connections/github.py' of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#

# Standard library imports
from datetime import datetime, timedelta, timezone

# Third party imports (anything installed into the local Python environment)
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import github
from connections import rest_common
from tools import config


APP_ID = "12345"
INSTALLATION_ID = "67890"
ACCESS_TOKEN = "ghs_access_token_123"
PRIVATE_KEY_CONTENT = "-----BEGIN RSA PRIVATE KEY-----\n(fake key for testing)\n-----END RSA PRIVATE KEY-----\n"

API_TIMEOUT = 12
EXPIRES_SOON = "2027-01-01T00:00:00Z"

GHES_API_URL = "https://github.example.com/api/v3"


def iso_in_minutes(minutes):
    """Formats a timestamp the given number of minutes from now (UTC) in the
    ISO format used by GitHub's 'expires_at'."""
    stamp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_config(api_url=None):
    """Provides a config with a GitHub section mimicking a bot configuration."""
    github_section = {
        config.GITHUB_SETTING_APP_ID: APP_ID,
        config.GITHUB_SETTING_INSTALLATION_ID: INSTALLATION_ID,
        config.GITHUB_SETTING_PRIVATE_KEY: "unused (overridden per test)",
        config.GITHUB_SETTING_API_TIMEOUT: str(API_TIMEOUT),
        config.GITHUB_SETTING_API_URL: api_url or github.github_rest.DEFAULT_API_URL,
    }
    return {config.SECTION_GITHUB: github_section}


def install_fake_private_key(tmp_path, cfg):
    """Points the config's private key setting at a temporary key file and
    returns the adjusted config."""
    key_file = tmp_path / "app.pem"
    key_file.write_text(PRIVATE_KEY_CONTENT)
    cfg[config.SECTION_GITHUB][config.GITHUB_SETTING_PRIVATE_KEY] = str(key_file)
    return cfg


@pytest.fixture(autouse=True)
def reset_connection():
    """Resets the module-level connection state before and after each test."""
    github._token_info = None
    github._api_url = None
    github._timeout = None
    yield
    github._token_info = None
    github._api_url = None
    github._timeout = None


# Tests for connect()

def test_connect_mints_and_stores_token(monkeypatch, tmp_path):
    """connect() loads the private key, mints an installation access token
    and stores it along with the configured API URL and timeout."""
    cfg = install_fake_private_key(tmp_path, make_config())
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    token_info = {'token': ACCESS_TOKEN, 'expires_at': EXPIRES_SOON}
    recorded = {}

    def mock_mint(*args, **kwargs):
        recorded['args'] = args
        recorded['kwargs'] = kwargs
        return token_info

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token', mock_mint)
    github.connect()

    # token request receives app credentials from the config, the content of
    # the configured key file, and the API URL and timeout
    assert recorded['args'] == (APP_ID, PRIVATE_KEY_CONTENT, INSTALLATION_ID)
    assert recorded['kwargs'] == {'api_url': github.github_rest.DEFAULT_API_URL,
                                  'timeout': API_TIMEOUT}

    # connect() stores the token info and the connection parameters
    assert github._token_info == token_info
    assert github._api_url == github.github_rest.DEFAULT_API_URL
    assert github._timeout == API_TIMEOUT


def test_connect_uses_configured_api_url(monkeypatch, tmp_path):
    """The API URL from the configuration is used verbatim (e.g. for a GitHub
    Enterprise Server instance); no URL is derived."""
    cfg = install_fake_private_key(tmp_path, make_config(api_url=GHES_API_URL))
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    recorded = {}

    def mock_mint(*args, **kwargs):
        recorded['kwargs'] = kwargs
        return {'token': ACCESS_TOKEN, 'expires_at': EXPIRES_SOON}

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token', mock_mint)
    github.connect()

    # the token request and the stored state carry the configured API URL
    assert recorded['kwargs']['api_url'] == GHES_API_URL
    assert github._api_url == GHES_API_URL


def test_connect_missing_api_url_exits(monkeypatch, tmp_path, capfd):
    """A missing API URL setting is fatal (fail early at startup)."""
    cfg = make_config()
    del cfg[config.SECTION_GITHUB][config.GITHUB_SETTING_API_URL]
    cfg = install_fake_private_key(tmp_path, cfg)
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    with pytest.raises(SystemExit):
        github.connect()

    # error message mentions the missing setting
    assert config.GITHUB_SETTING_API_URL in capfd.readouterr().err


def test_connect_mint_failure_exits(monkeypatch, tmp_path, capfd):
    """A failed token creation (e.g. invalid app credentials) is fatal."""
    cfg = install_fake_private_key(tmp_path, make_config())
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    def raise_auth_error(*args, **kwargs):
        raise rest_common.APIAuthError("401 Bad credentials")

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token', raise_auth_error)
    with pytest.raises(SystemExit):
        github.connect()

    assert "Failed to connect to GitHub" in capfd.readouterr().err


def test_connect_missing_key_file_exits(monkeypatch, tmp_path, capfd):
    """A private key file that cannot be read is fatal."""
    cfg = make_config()
    cfg[config.SECTION_GITHUB][config.GITHUB_SETTING_PRIVATE_KEY] = str(tmp_path / "nonexistent.pem")
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    with pytest.raises(SystemExit):
        github.connect()

    assert "Failed to connect to GitHub" in capfd.readouterr().err


# Tests for get_instance()

def test_get_instance_returns_connection(monkeypatch, tmp_path):
    """get_instance() returns a Connection built from the minted token."""
    cfg = install_fake_private_key(tmp_path, make_config())
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token',
                        lambda *args, **kwargs: {'token': ACCESS_TOKEN,
                                                 'expires_at': iso_in_minutes(50)})
    conn = github.get_instance()

    assert isinstance(conn, rest_common.Connection)
    assert conn.api_url == github.github_rest.DEFAULT_API_URL
    assert conn.token == ACCESS_TOKEN
    assert conn.timeout == API_TIMEOUT


def test_get_instance_reuses_valid_token(monkeypatch, tmp_path):
    """While the cached token is valid, get_instance() does not mint a new one."""
    cfg = install_fake_private_key(tmp_path, make_config())
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    mint_calls = []

    def mock_mint(*args, **kwargs):
        mint_calls.append(kwargs)
        return {'token': ACCESS_TOKEN, 'expires_at': iso_in_minutes(50)}

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token', mock_mint)
    conn = github.get_instance()
    conn_again = github.get_instance()

    # the token was minted only once; the second call reused the cached one
    assert len(mint_calls) == 1
    assert conn_again.token == ACCESS_TOKEN
    assert conn_again is not conn  # fresh Connection object, same token


def test_get_instance_remints_near_expiry(monkeypatch, tmp_path):
    """Once less than 30 minutes remain, get_instance() mints a fresh token."""
    cfg = install_fake_private_key(tmp_path, make_config())
    monkeypatch.setattr(config, 'read_config', lambda: cfg)

    tokens = [{'token': 'ghs_old_token', 'expires_at': iso_in_minutes(20)},
              {'token': 'ghs_new_token', 'expires_at': iso_in_minutes(60)}]

    def counting_mint(*args, **kwargs):
        result = tokens[counting_mint.calls] if counting_mint.calls < len(tokens) \
            else tokens[-1]
        counting_mint.calls += 1
        return result
    counting_mint.calls = 0

    monkeypatch.setattr(github.github_rest, 'create_installation_access_token', counting_mint)
    first_conn = github.get_instance()
    assert first_conn.token == 'ghs_old_token'

    # cached token expires soon -> a fresh one must be minted
    second_conn = github.get_instance()
    assert second_conn.token == 'ghs_new_token'
    assert counting_mint.calls == 2
