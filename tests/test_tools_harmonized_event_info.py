# Tests for 'tools/harmonized_event_info.py' of the EESSI build-and-deploy bot,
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
import json
from unittest.mock import patch

# Third party imports (anything installed into the local Python environment)
from pyghee.lib import CaseInsensitiveDict, get_event_info
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import rest_common
from tools import event_info, harmonized_event_info


GITHUB_COMMENT_CREATED = "test/events/github/comment-created.json"
GITHUB_PR_OPENED = "test/events/github/pr-opened.json"
GITLAB_COMMENT_CREATED = "test/events/gitlab/comment-created.json"
GITLAB_PR_OPENED = "test/events/gitlab/pr-opened.json"


class MockRequest():
    """Mock of a flask.Request object as expected by PyGHee's get_event_info().
    Only the attributes used by that function are implemented.
    """

    def __init__(self, event):
        self.json = event["json"]
        self.data = json.dumps(self.json).encode()
        self.headers = CaseInsensitiveDict(event["headers"])


def get_event_info_from_file(path, git_host):
    """Reads a sample event file and returns the event info dict from
    PyGHee's get_event_info() for the given Git hosting platform."""
    with open(path, "r") as file:
        event = json.load(file)
    request = MockRequest(event)
    return get_event_info(request, git_host)


def create_harmonized(path, git_host):
    """Loads a sample event and creates a harmonized EventInfo for it."""
    with patch("tools.event_info.get_git_hosting_platform", return_value=git_host):
        event_info_dict = get_event_info_from_file(path, git_host)
        return event_info.create_event_info_instance(event_info_dict, harmonized=True)


# Tests for delegation to the wrapped pure EventInfo

def test_delegates_properties_and_subscripting():
    """Properties and subscripting are forwarded to the wrapped pure EventInfo."""
    event_info_obj = create_harmonized(GITHUB_COMMENT_CREATED, "github")

    assert isinstance(event_info_obj, harmonized_event_info.HarmonizedEventInfo)
    # selected properties are delegated unchanged
    assert event_info_obj.action == "created"
    assert event_info_obj.event_type == "issue_comment"
    assert event_info_obj.is_pr_comment is True
    assert event_info_obj.comment_url == event_info_obj.wrapped.comment_url
    # subscripting is delegated as well
    assert event_info_obj["type"] == event_info_obj.wrapped["type"]


# Tests for pr_base_branch

def test_pr_base_branch_from_payload_no_api_call():
    """For events whose payload includes the base branch, it is returned
    without contacting the Git hosting platform."""
    event_info_obj = create_harmonized(GITHUB_PR_OPENED, "github")
    expected = event_info_obj.wrapped._request_body["pull_request"]["base"]["ref"]

    with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
        assert event_info_obj.pr_base_branch == expected
        mock_get_pull.assert_not_called()


def test_pr_base_branch_resolved_via_github_api():
    """For GitHub issue_comment events, the base branch is fetched from the
    GitHub API when the payload does not include it."""
    event_info_obj = create_harmonized(GITHUB_COMMENT_CREATED, "github")
    wrapped = event_info_obj.wrapped
    assert wrapped.pr_base_branch == ""  # pure EventInfo reports no branch

    conn = rest_common.Connection(api_url="https://api.github.com", token="token")
    with patch("tools.harmonized_event_info.github.get_instance", return_value=conn):
        with patch("tools.harmonized_event_info.github_rest.get_pull",
                   return_value={"base": {"ref": "develop"}}) as mock_get_pull:
            assert event_info_obj.pr_base_branch == "develop"
            # the PR is fetched once, with the connection and the event's identifiers
            mock_get_pull.assert_called_once_with(conn, wrapped.repo_name, wrapped.pr_number)


def test_pr_base_branch_api_call_memoized():
    """Repeated accesses resolve the base branch with a single API call."""
    event_info_obj = create_harmonized(GITHUB_COMMENT_CREATED, "github")

    conn = rest_common.Connection(api_url="https://api.github.com", token="token")
    with patch("tools.harmonized_event_info.github.get_instance", return_value=conn):
        with patch("tools.harmonized_event_info.github_rest.get_pull",
                   return_value={"base": {"ref": "develop"}}) as mock_get_pull:
            assert event_info_obj.pr_base_branch == "develop"
            assert event_info_obj.pr_base_branch == "develop"
            mock_get_pull.assert_called_once()


def test_pr_base_branch_non_pr_comment_reports_empty_string():
    """Non-PR comments report "" without contacting the Git hosting platform."""
    # reuse the GitHub comment-created event, but strip the PR reference so
    # that the comment refers to a plain issue; the 'pull_request' key inside
    # the 'issue' object is exactly what GitHubEventInfo.is_pr_comment checks,
    # hence removing it turns the sample into a non-PR comment
    event_info_dict = get_event_info_from_file(GITHUB_COMMENT_CREATED, "github")
    event_info_dict["raw_request_body"]["issue"].pop("pull_request")

    with patch("tools.event_info.get_git_hosting_platform", return_value="github"):
        with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
            event_info_obj = event_info.create_event_info_instance(event_info_dict, harmonized=True)
            assert event_info_obj.pr_base_branch == ""
            mock_get_pull.assert_not_called()


def test_pr_base_branch_gitlab_uses_payload_only():
    """GitLab events provide the base branch in their payloads; no API call
    is made for either pull_request or note events."""
    # pull_request event
    event_info_obj = create_harmonized(GITLAB_PR_OPENED, "gitlab")
    expected = event_info_obj.wrapped._object_attributes["target_branch"]
    with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
        assert event_info_obj.pr_base_branch == expected
        mock_get_pull.assert_not_called()

    # note (issue_comment) event: payload includes the target branch of the
    # merge request the comment refers to
    event_info_obj = create_harmonized(GITLAB_COMMENT_CREATED, "gitlab")
    expected = event_info_obj.wrapped._request_body["merge_request"]["target_branch"]
    with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
        assert event_info_obj.pr_base_branch == expected
        mock_get_pull.assert_not_called()


# Tests for pr_merged_status

def test_pr_merged_status_delegated_not_resolved():
    """Merged status is only consumed for pull_request events, whose payloads
    include it; the harmonized layer does not resolve it via the API."""
    # pull_request event: value comes from the payload via delegation
    event_info_obj = create_harmonized(GITHUB_PR_OPENED, "github")
    with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
        assert event_info_obj.pr_merged_status is False
        mock_get_pull.assert_not_called()

    # issue_comment event: pure EventInfo reports None; it is NOT resolved
    event_info_obj = create_harmonized(GITHUB_COMMENT_CREATED, "github")
    with patch("tools.harmonized_event_info.github_rest.get_pull") as mock_get_pull:
        assert event_info_obj.pr_merged_status is None
        mock_get_pull.assert_not_called()


# Tests for create_event_info_instance(..., harmonized=True)

@pytest.mark.parametrize("git_host,expected_wrapped_type", [
    ("github", event_info.GitHubEventInfo),
    ("gitlab", event_info.GitLabEventInfo),
])
def test_create_event_info_instance_harmonized(git_host, expected_wrapped_type):
    """With harmonized=True, the factory wraps the platform-specific pure
    EventInfo in a HarmonizedEventInfo."""
    with patch("tools.event_info.get_git_hosting_platform", return_value=git_host):
        event_info_obj = event_info.create_event_info_instance({"raw_request_body": {}}, harmonized=True)
        assert isinstance(event_info_obj, harmonized_event_info.HarmonizedEventInfo)
        assert type(event_info_obj.wrapped) is expected_wrapped_type


def test_create_event_info_instance_default_is_pure():
    """Without the harmonized flag, the factory keeps returning the pure
    platform-specific EventInfo (existing behavior)."""
    with patch("tools.event_info.get_git_hosting_platform", return_value="github"):
        event_info_obj = event_info.create_event_info_instance({"raw_request_body": {}})
        assert type(event_info_obj) is event_info.GitHubEventInfo
