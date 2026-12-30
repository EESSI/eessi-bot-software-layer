# Tests for 'tools/pr_comments.py' of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Kenneth Hoste (@boegel)
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#

# Standard library imports
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common
from tools import pr_comments


REPO_NAME = "user/repo"
PR_NUMBER = 400

GH_COMMENT_ID = 1234567890
GH_PR_URL = f"https://github.com/{REPO_NAME}/pull/{PR_NUMBER}"
GH_HTML_URL = f"https://github.com/{REPO_NAME}/issues/{PR_NUMBER}#issuecomment-{GH_COMMENT_ID}"

GL_NOTE_ID = 9876543210
GL_MR_URL = f"https://gitlab.com/{REPO_NAME}/-/merge_requests/{PR_NUMBER}"


class StubConnections():
    """Stands in for a connections wrapper module (connections.github /
    connections.gitlab); provides fresh Connections with fixed attributes."""

    def __init__(self, api_url):
        self.api_url = api_url
        # trips when an unexpected API interaction happens (used to prove
        # that certain code paths do not contact the Git hosting platform)
        self.instance_requested = False

    def get_instance(self):
        self.instance_requested = True
        return rest_common.Connection(api_url=self.api_url, token="token")


@pytest.fixture
def stub_github(monkeypatch):
    """Replaces the GitHub connections wrapper used by pr_comments."""
    stub = StubConnections("https://api.github.com")
    monkeypatch.setattr(pr_comments, "github", stub)
    return stub


@pytest.fixture
def stub_gitlab(monkeypatch):
    """Replaces the GitLab connections wrapper used by pr_comments."""
    stub = StubConnections("https://gitlab.example.com/api/v4")
    monkeypatch.setattr(pr_comments, "gitlab", stub)
    return stub


def stub_git_host(monkeypatch, git_host):
    """Makes the platform factories in pr_comments return the given platform."""
    monkeypatch.setattr(pr_comments, "get_git_hosting_platform", lambda: git_host)


def gh_comment_data(body="some comment"):
    """Provides a comment dictionary as returned by the GitHub API."""
    return {"id": GH_COMMENT_ID, "body": body, "html_url": GH_HTML_URL}


def gl_note_data(body="some note"):
    """Provides a note dictionary as returned by the GitLab API."""
    return {"id": GL_NOTE_ID, "body": body}


# Tests for constructor validation

def test_constructor_requires_exactly_one_source(stub_github, stub_gitlab):
    """Constructing a PRComment requires exactly one of 'body', 'id' or
    'comment_data'."""
    for kwargs in ({},                      # none provided
                   {"body": "b", "id": 1},  # body and id
                   {"body": "b", "comment_data": {}},   # body and comment_data
                   {"id": 1, "comment_data": {}},       # id and comment_data
                   {"body": "b", "id": 1, "comment_data": {}}):  # all three
        with pytest.raises(ValueError):
            pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, **kwargs)


def test_constructor_rejects_blank_body_and_id(stub_github, stub_gitlab):
    """Blank values for 'body' or 'id' are rejected."""
    with pytest.raises(ValueError):
        pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, body="   ")
    with pytest.raises(ValueError):
        pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, id="")


def test_constructor_makes_no_api_calls(stub_github, stub_gitlab):
    """Constructing a PRComment does not contact the Git hosting platform."""
    pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, body="hello")
    pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, id=1)
    pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, comment_data=gh_comment_data())

    pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, body="hello")
    pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, id=1)
    pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, comment_data=gl_note_data())

    assert stub_github.instance_requested is False
    assert stub_gitlab.instance_requested is False


# Tests for GitHubPRComment

def test_github_get_fetches_comment(stub_github, monkeypatch):
    """get() retrieves the comment via the GitHub API and adopts its body."""
    recorded = []

    def fake_get_issue_comment(conn, repo_name, comment_id):
        recorded.append((conn, repo_name, comment_id))
        return gh_comment_data(body="fetched body")

    monkeypatch.setattr(pr_comments.github_rest, "get_issue_comment", fake_get_issue_comment)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, id=GH_COMMENT_ID)
    comment.get()

    # fetched once, with a fresh connection and the comment's identifiers
    assert len(recorded) == 1
    conn, repo_name, comment_id = recorded[0]
    assert isinstance(conn, rest_common.Connection)
    assert repo_name == REPO_NAME
    assert comment_id == GH_COMMENT_ID
    assert comment.body == "fetched body"


def test_github_create_posts_comment(stub_github, monkeypatch):
    """create() posts the comment body and adopts the id of the response."""
    recorded = []

    def fake_create_issue_comment(conn, repo_name, pr_number, body):
        recorded.append((repo_name, pr_number, body))
        return gh_comment_data(body=body)

    monkeypatch.setattr(pr_comments.github_rest, "create_issue_comment", fake_create_issue_comment)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, body="hello world")
    comment.create()

    assert recorded == [(REPO_NAME, PR_NUMBER, "hello world")]
    assert comment.id == GH_COMMENT_ID


def test_github_create_with_existing_id_skips_api(stub_github, monkeypatch):
    """create() is a no-op (without contacting the API) if the comment
    already has an id (guards against duplicate comments)."""
    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, id=GH_COMMENT_ID)
    comment.create()

    # any API contact would have to go through the connections wrapper
    assert stub_github.instance_requested is False


def test_github_edit_updates_comment(stub_github, monkeypatch):
    """edit() updates the comment via the GitHub API (comment already
    retrieved, no additional fetch)."""
    recorded = []

    def fake_edit_issue_comment(conn, repo_name, comment_id, body):
        recorded.append((repo_name, comment_id, body))
        return gh_comment_data(body=body)

    # the test performs a legitimate API call (the edit), so the broader
    # 'no API contact' check cannot be used; instead, refetching is guarded
    # by a mock that fails loudly if the comment is fetched despite the
    # comment data already being present
    def fail_get(*args, **kwargs):
        raise AssertionError("comment must not be fetched again")

    monkeypatch.setattr(pr_comments.github_rest, "edit_issue_comment", fake_edit_issue_comment)
    monkeypatch.setattr(pr_comments.github_rest, "get_issue_comment", fail_get)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, comment_data=gh_comment_data(body="old"))
    comment.edit("new body")

    assert recorded == [(REPO_NAME, GH_COMMENT_ID, "new body")]
    assert comment.body == "new body"


def test_github_edit_without_comment_data_fetches_first(stub_github, monkeypatch):
    """edit() fetches the comment first when it was constructed from an id
    only."""
    gets = []
    edits = []

    def fake_get_issue_comment(conn, repo_name, comment_id):
        gets.append(comment_id)
        return gh_comment_data(body="old")

    def fake_edit_issue_comment(conn, repo_name, comment_id, body):
        edits.append((comment_id, body))
        return gh_comment_data(body=body)

    monkeypatch.setattr(pr_comments.github_rest, "get_issue_comment", fake_get_issue_comment)
    monkeypatch.setattr(pr_comments.github_rest, "edit_issue_comment", fake_edit_issue_comment)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, id=GH_COMMENT_ID)
    comment.edit("new body")

    assert gets == [GH_COMMENT_ID]
    assert edits == [(GH_COMMENT_ID, "new body")]


def test_github_append_extends_body(stub_github, monkeypatch):
    """append() refetches the comment and edits it with body + text."""
    edits = []

    def fake_get_issue_comment(conn, repo_name, comment_id):
        return gh_comment_data(body="old")

    def fake_edit_issue_comment(conn, repo_name, comment_id, body):
        edits.append(body)
        return gh_comment_data(body=body)

    monkeypatch.setattr(pr_comments.github_rest, "get_issue_comment", fake_get_issue_comment)
    monkeypatch.setattr(pr_comments.github_rest, "edit_issue_comment", fake_edit_issue_comment)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, comment_data=gh_comment_data(body="stale"))
    comment.append(" more")

    # append refetches, so the appended text extends the fetched body
    assert edits == ["old more"]


# Tests for GitLabPRComment

def test_gitlab_get_fetches_note(stub_gitlab, monkeypatch):
    """get() retrieves the note via the GitLab API and adopts its body."""
    recorded = []

    def fake_get_mr_note(conn, repo_name, mr_number, note_id):
        recorded.append((conn, repo_name, mr_number, note_id))
        return gl_note_data(body="fetched note")

    monkeypatch.setattr(pr_comments.gitlab_rest, "get_mr_note", fake_get_mr_note)

    comment = pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, id=GL_NOTE_ID)
    comment.get()

    assert len(recorded) == 1
    conn, repo_name, mr_number, note_id = recorded[0]
    assert isinstance(conn, rest_common.Connection)
    assert repo_name == REPO_NAME
    assert mr_number == PR_NUMBER
    assert note_id == GL_NOTE_ID
    assert comment.body == "fetched note"


def test_gitlab_create_posts_note(stub_gitlab, monkeypatch):
    """create() posts the note body and adopts the id of the response."""
    recorded = []

    def fake_create_mr_note(conn, repo_name, mr_number, body):
        recorded.append((repo_name, mr_number, body))
        return gl_note_data(body=body)

    monkeypatch.setattr(pr_comments.gitlab_rest, "create_mr_note", fake_create_mr_note)

    comment = pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, body="hello world")
    comment.create()

    assert recorded == [(REPO_NAME, PR_NUMBER, "hello world")]
    assert comment.id == GL_NOTE_ID


def test_gitlab_edit_updates_note(stub_gitlab, monkeypatch):
    """edit() updates the note via the GitLab API (comment already
    retrieved, no additional fetch)."""
    recorded = []

    def fake_edit_mr_note(conn, repo_name, mr_number, note_id, body):
        recorded.append((repo_name, mr_number, note_id, body))
        return gl_note_data(body=body)

    # the test performs a legitimate API call (the edit), so the broader
    # 'no API contact' check cannot be used; instead, refetching is guarded
    # by a mock that fails loudly if the note is fetched despite the
    # comment data already being present
    def fail_get(*args, **kwargs):
        raise AssertionError("note must not be fetched again")

    monkeypatch.setattr(pr_comments.gitlab_rest, "edit_mr_note", fake_edit_mr_note)
    monkeypatch.setattr(pr_comments.gitlab_rest, "get_mr_note", fail_get)

    comment = pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, comment_data=gl_note_data(body="old"))
    comment.edit("new body")

    assert recorded == [(REPO_NAME, PR_NUMBER, GL_NOTE_ID, "new body")]
    assert comment.body == "new body"


def test_gitlab_append_extends_body(stub_gitlab, monkeypatch):
    """append() refetches the note and edits it with body + text."""
    edits = []

    def fake_get_mr_note(conn, repo_name, mr_number, note_id):
        return gl_note_data(body="old")

    def fake_edit_mr_note(conn, repo_name, mr_number, note_id, body):
        edits.append(body)
        return gl_note_data(body=body)

    monkeypatch.setattr(pr_comments.gitlab_rest, "get_mr_note", fake_get_mr_note)
    monkeypatch.setattr(pr_comments.gitlab_rest, "edit_mr_note", fake_edit_mr_note)

    comment = pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, comment_data=gl_note_data(body="stale"))
    comment.append(" more")

    assert edits == ["old more"]


# Tests for comment_url()

def test_comment_url_github_uses_native_html_url(stub_github, monkeypatch):
    """For GitHub, the URL is taken from the comment data (the API response
    includes 'html_url'); the PR URL of the event is not used."""
    stub_git_host(monkeypatch, pr_comments.GITHUB)

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, comment_data=gh_comment_data())
    assert pr_comments.comment_url(GH_PR_URL, comment) == GH_HTML_URL


def test_comment_url_gitlab_derives_from_event_pr_url(stub_gitlab, monkeypatch):
    """For GitLab, the URL is derived from the MR URL of the event being
    processed (the API responses for notes do not include a URL)."""
    stub_git_host(monkeypatch, pr_comments.GITLAB)

    comment = pr_comments.GitLabPRComment(REPO_NAME, PR_NUMBER, comment_data=gl_note_data())
    expected = f"{GL_MR_URL}#note_{GL_NOTE_ID}"
    assert pr_comments.comment_url(GL_MR_URL, comment) == expected


def test_comment_url_unsupported_platform_returns_none(stub_github, monkeypatch):
    """For an unsupported platform, None is reported."""
    stub_git_host(monkeypatch, "unsupported")

    comment = pr_comments.GitHubPRComment(REPO_NAME, PR_NUMBER, comment_data=gh_comment_data())
    assert pr_comments.comment_url(GH_PR_URL, comment) is None


# Tests for listing all comments of a PR/MR

def test_github_pr_comments_list_wraps_comment_data(stub_github, monkeypatch):
    """list() retrieves all comments via the GitHub API and wraps each
    comment dictionary in a GitHubPRComment."""
    recorded = []

    def fake_list_issue_comments(conn, repo_name, pr_number, per_page=None):
        recorded.append((repo_name, pr_number))
        return [gh_comment_data(body="first"), gh_comment_data(body="second")]

    monkeypatch.setattr(pr_comments.github_rest, "list_issue_comments", fake_list_issue_comments)

    comments_instance = pr_comments.GitHubPRComments(REPO_NAME, PR_NUMBER)
    comments = comments_instance.list()

    assert recorded == [(REPO_NAME, PR_NUMBER)]
    assert len(comments) == 2
    assert all(isinstance(comment, pr_comments.GitHubPRComment) for comment in comments)
    assert [comment.body for comment in comments] == ["first", "second"]
    assert [comment.id for comment in comments] == [GH_COMMENT_ID, GH_COMMENT_ID]


def test_gitlab_pr_comments_list_wraps_comment_data(stub_gitlab, monkeypatch):
    """list() retrieves all notes via the GitLab API and wraps each note
    dictionary in a GitLabPRComment."""
    recorded = []

    def fake_list_mr_notes(conn, repo_name, mr_number, per_page=None):
        recorded.append((repo_name, mr_number))
        return [gl_note_data(body="first"), gl_note_data(body="second")]

    monkeypatch.setattr(pr_comments.gitlab_rest, "list_mr_notes", fake_list_mr_notes)

    comments_instance = pr_comments.GitLabPRComments(REPO_NAME, PR_NUMBER)
    comments = comments_instance.list()

    assert recorded == [(REPO_NAME, PR_NUMBER)]
    assert len(comments) == 2
    assert all(isinstance(comment, pr_comments.GitLabPRComment) for comment in comments)
    assert [comment.body for comment in comments] == ["first", "second"]
    assert [comment.id for comment in comments] == [GL_NOTE_ID, GL_NOTE_ID]


# Tests for the factory functions

@pytest.mark.parametrize("git_host,comment_class,comments_class", [
    (pr_comments.GITHUB, pr_comments.GitHubPRComment, pr_comments.GitHubPRComments),
    (pr_comments.GITLAB, pr_comments.GitLabPRComment, pr_comments.GitLabPRComments),
])
def test_factories_dispatch_by_platform(stub_github, stub_gitlab, monkeypatch,
                                        git_host, comment_class, comments_class):
    """The factory functions return instances for the configured platform."""
    stub_git_host(monkeypatch, git_host)

    comment = pr_comments.create_pr_comment_instance(REPO_NAME, PR_NUMBER, body="hello")
    assert type(comment) is comment_class

    comments_instance = pr_comments.create_pr_comments_instance(REPO_NAME, PR_NUMBER)
    assert type(comments_instance) is comments_class


# Tests for create_comment()

def make_config_with_chatlevel(chatlevel):
    """Provides a config with a bot_control section setting the chatlevel."""
    from tools import config
    return {
        config.SECTION_BOT_CONTROL: {
            config.BOT_CONTROL_SETTING_CHATLEVEL: chatlevel,
        }
    }


def test_create_comment_creates_when_chatlevel_sufficient(stub_github, monkeypatch):
    """create_comment() creates the comment when the configured chatlevel is
    at least the required one."""
    from tools import config
    monkeypatch.setattr(config, "read_config", lambda: make_config_with_chatlevel(chatlevel="BASIC"))
    stub_git_host(monkeypatch, pr_comments.GITHUB)

    created = []

    def fake_create_issue_comment(conn, repo_name, pr_number, body):
        created.append(body)
        return gh_comment_data(body=body)

    monkeypatch.setattr(pr_comments.github_rest, "create_issue_comment", fake_create_issue_comment)

    comment = pr_comments.create_comment(REPO_NAME, PR_NUMBER, "hello", pr_comments.ChatLevels.BASIC)

    assert created == ["hello"]
    assert comment is not None
    assert comment.id == GH_COMMENT_ID


def test_create_comment_skipped_below_required_chatlevel(stub_github, monkeypatch):
    """create_comment() does not create a comment (and does not contact the
    API) when the configured chatlevel is below the required one."""
    from tools import config
    monkeypatch.setattr(config, "read_config", lambda: make_config_with_chatlevel(chatlevel="MINIMAL"))

    def fail(*args, **kwargs):
        raise AssertionError("API must not be contacted")

    monkeypatch.setattr(pr_comments.github_rest, "create_issue_comment", fail)

    comment = pr_comments.create_comment(REPO_NAME, PR_NUMBER, "hello", pr_comments.ChatLevels.BASIC)

    assert comment is None
    assert stub_github.instance_requested is False


def test_create_comment_returns_none_without_id(stub_github, monkeypatch):
    """create_comment() returns None if the created comment has no usable id
    (something went wrong on the Git hosting platform side)."""
    from tools import config
    monkeypatch.setattr(config, "read_config", lambda: make_config_with_chatlevel(chatlevel="BASIC"))
    stub_git_host(monkeypatch, pr_comments.GITHUB)

    # API responds, but the response carries no id
    monkeypatch.setattr(pr_comments.github_rest, "create_issue_comment",
                        lambda *args: {"id": None, "body": "hello"})

    comment = pr_comments.create_comment(REPO_NAME, PR_NUMBER, "hello", pr_comments.ChatLevels.BASIC)

    assert comment is None


def test_create_propagates_api_exception(stub_github, monkeypatch):
    """An error response from the Git hosting platform propagates out of
    create() uncaught (no retries at this layer; transport-level retry for
    eligible errors may be added later)."""
    from tools import config
    monkeypatch.setattr(config, "read_config", lambda: make_config_with_chatlevel(chatlevel="BASIC"))
    stub_git_host(monkeypatch, pr_comments.GITHUB)

    def raise_not_found(*args, **kwargs):
        raise rest_common.APINotFound("404 Not Found")

    monkeypatch.setattr(pr_comments.github_rest, "create_issue_comment", raise_not_found)

    with pytest.raises(rest_common.APINotFound):
        pr_comments.create_comment(REPO_NAME, PR_NUMBER, "hello", pr_comments.ChatLevels.BASIC)
