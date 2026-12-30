# This file is part of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Bob Droege (@bedroge)
# author: Kenneth Hoste (@boegel)
# author: Hafsa Naeem (@hafsa-naeem)
# author: Jonas Qvigstad (@jonas-lq)
# author: Thomas Roeblitz (@trz42)
# author: Sam Moors (@smoors)
# author: Sondre Bergsvaag Risanger (@sondrebr)
#
# license: GPLv2
#

# Standard library imports
from abc import abstractmethod, ABC
from collections import namedtuple
from enum import Enum
import sys
from typing import Union

# Third party imports (anything installed into the local Python environment)
from pyghee.utils import log

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import github, github_rest, gitlab, gitlab_rest
from tools import config
from tools.git import get_git_hosting_platform, GITHUB, GITLAB


PRCommentInfo = namedtuple('PRCommentInfo', ('git_host', 'repo_name', 'pr_number', 'pr_comment_id'))


class ChatLevels(Enum):
    "chattiness levels"
    INCOGNITO = 0
    MINIMAL = 1
    BASIC = 2
    CHATTY = 3


def create_comment(repo_name, pr_number, comment, req_chatlevel):
    """
    Create a comment to a pull request

    Args:
        repo_name (string): name of the repository
        pr_number (int): number of the pull request within the repository
        comment (string): comment body
        req_chatlevel (member of ChatLevels Enum): minimum required chattiness level for creating the PR comment

    Returns:
        PRComment instance or None
    """
    fn = sys._getframe().f_code.co_name

    cfg = config.read_config()
    chatlevel = cfg[config.SECTION_BOT_CONTROL].get(
        config.BOT_CONTROL_SETTING_CHATLEVEL, ChatLevels.BASIC.name).upper()

    if ChatLevels[chatlevel].value >= req_chatlevel.value:
        pr_comment = create_pr_comment_instance(repo_name, pr_number, body=comment)
        pr_comment.create()
        # If 'id' is not set, something went wrong
        if not pr_comment.id:
            return None
        return pr_comment

    else:
        log(f"{fn}(): not creating PR comment: "
            f"chatlevel {ChatLevels[chatlevel].value} < required chatlevel {req_chatlevel.value}")

    return None


def comment_url(pr_url, pr_comment):
    """
    Determine the web URL of a PR comment, based on the URL of the PR/MR that
    the event being processed refers to.

    For GitHub, the URL is included in the API response for the comment; for
    GitLab, the API responses for notes do not include a URL, so it is derived
    from the MR URL of the event (following GitLab's own permalink format).

    Args:
        pr_url (string): URL of the pull request / merge request referred to
            by the event being processed
        pr_comment (PRComment): PR comment whose URL is determined; it must
            represent a retrieved or created comment (i.e., its comment data
            must be available)

    Returns:
        Web URL of the PR comment (string) or None (if the configured Git
            hosting platform is not supported)
    """
    git_host = get_git_hosting_platform()
    if git_host == GITHUB:
        return pr_comment.comment_data["html_url"]
    elif git_host == GITLAB:
        return f"{pr_url}#note_{pr_comment.id}"
    return None


class BasePRComment(ABC):
    """
    Base class to use for handling PR comments, which works differently for GitHub vs. GitLab.

    Args:
        repo_name (str): Full name of the repository (e.g. 'user/repo')
        pr_number (int): Pull request number
        body (str, optional): Comment body. Provide when creating a new comment.
        id (int, optional): ID of an existing comment. Provide when referencing an existing comment.
        comment_data (dict, optional): Comment data as returned by the API of the Git hosting
            platform. Provide when the comment has already been retrieved or created.

    Raises:
        ValueError: if not exactly one of 'body', 'id' or 'comment_data' is provided, or if
            'body' or 'id' is a blank value
    """
    def __init__(self, repo_name, pr_number, body=None, id=None, comment_data=None):
        # Exactly one of 'body', 'id' or 'comment_data' must be provided
        provided_sources = [source for source in (body, id, comment_data) if source is not None]
        if len(provided_sources) != 1:
            err_msg = "When creating a PRComment instance, provide exactly one of 'body', 'id' or 'comment_data'."
            raise ValueError(err_msg)

        self.repo_name = repo_name
        self.pr_number = pr_number
        self._comment_data = None
        self.body = body
        self.id = id

        if comment_data is not None:
            self._comment_data = comment_data
            self.body = comment_data["body"]
            self.id = comment_data["id"]

    @property
    def body(self):
        return self._body

    @body.setter
    def body(self, value):
        # Ensure 'body' is not a blank string
        if value is not None and not value.strip():
            raise ValueError("'body' must not be empty")
        self._body = value

    @property
    def id(self):
        return self._id

    @id.setter
    def id(self, value):
        # Ensure 'id' is not a blank string
        if value is not None and not str(value).strip():
            raise ValueError("'id' must not be empty")
        self._id = value

    @property
    def comment_data(self):
        """
        Comment data as returned by the API of the Git hosting platform;
        None if the comment has not been retrieved or created yet.
        """
        return self._comment_data

    def _require_body(self):
        if self.body is None:
            raise ValueError("'body' must be set.")

    def _require_id(self):
        if self.id is None:
            raise ValueError("'id' must be set.")

    @abstractmethod
    def get(self):
        pass

    @abstractmethod
    def create(self):
        pass

    @abstractmethod
    def edit(self, new_body):
        pass

    @abstractmethod
    def append(self, text_to_append):
        pass


class GitHubPRComment(BasePRComment):
    """
    PRComment class for use with GitHub.
    """
    def get(self):
        """
        Retrieve the comment via the GitHub API and adopt its body and
        comment data.
        """
        self._require_id()
        conn = github.get_instance()
        self._comment_data = github_rest.get_issue_comment(conn, self.repo_name, self.id)
        self.body = self._comment_data["body"]

    def create(self):
        """
        Create the comment via the GitHub API and adopt the id and comment
        data of the response.
        """
        if self.id:
            # Safeguard: id should not be set when body is initialized, but guard
            # against accidental duplicate comments if id was set after initialization.
            return
        self._require_body()
        conn = github.get_instance()
        self._comment_data = github_rest.create_issue_comment(conn, self.repo_name, self.pr_number, self.body)
        self.id = self._comment_data["id"]

    def edit(self, new_body):
        """
        Update the comment via the GitHub API (fetching it first if it has
        not been retrieved yet).
        """
        self._require_id()
        # Ensure comment data is present
        if not self._comment_data:
            self.get()
        self.body = new_body
        conn = github.get_instance()
        self._comment_data = github_rest.edit_issue_comment(conn, self.repo_name, self.id, self.body)

    def append(self, text_to_append):
        """
        Append text to the current body of the comment (refetching the
        comment first to extend its up-to-date body).
        """
        self._require_id()
        # Ensure comment data is present and up to date
        self.get()
        self.edit(self.body + text_to_append)


class GitLabPRComment(BasePRComment):
    """
    PRComment class for use with GitLab.
    """
    def get(self):
        """
        Retrieve the note via the GitLab API and adopt its body and comment
        data.
        """
        self._require_id()
        conn = gitlab.get_instance()
        self._comment_data = gitlab_rest.get_mr_note(conn, self.repo_name, self.pr_number, self.id)
        self.body = self._comment_data["body"]

    def create(self):
        """
        Create the note via the GitLab API and adopt the id and comment data
        of the response.
        """
        if self.id:
            # Safeguard: id should not be set when body is initialized, but guard
            # against accidental duplicate comments if id was set after initialization.
            return
        self._require_body()
        conn = gitlab.get_instance()
        self._comment_data = gitlab_rest.create_mr_note(conn, self.repo_name, self.pr_number, self.body)
        self.id = self._comment_data["id"]

    def edit(self, new_body):
        """
        Update the note via the GitLab API (fetching it first if it has not
        been retrieved yet).
        """
        self._require_id()
        # Ensure comment data is present
        if not self._comment_data:
            self.get()
        self.body = new_body
        conn = gitlab.get_instance()
        self._comment_data = gitlab_rest.edit_mr_note(conn, self.repo_name, self.pr_number, self.id, self.body)

    def append(self, text_to_append):
        """
        Append text to the current body of the note (refetching the note
        first to extend its up-to-date body).
        """
        self._require_id()
        # Ensure comment data is present and up to date
        self.get()
        self.edit(self.body + text_to_append)


# Type for subclasses of BasePRComment
PRComment = Union[GitHubPRComment, GitLabPRComment]


def create_pr_comment_instance(repo_name, pr_number, body=None, id=None, comment_data=None):
    """
    Creates a PRComment instance for the configured Git hosting platform.

    Args:
        repo_name (string): The name of the repository
        pr_number (int): The number of the pull request in the repository
        body (string): The comment body. Required when creating a new comment.
            Cannot be set at the same time as 'id'.
        id (int): The ID of the comment. Required when getting and/or updating
            an existing comment. Cannot be set at the same time as 'body'.
        comment_data (dict): Comment data as returned by the API of the Git
            hosting platform. Cannot be set at the same time as 'body' or 'id'.

    Returns:
        PRComment instance or None
    """
    git_host = get_git_hosting_platform()
    if git_host == GITHUB:
        return GitHubPRComment(repo_name=repo_name, pr_number=pr_number, body=body, id=id, comment_data=comment_data)
    elif git_host == GITLAB:
        return GitLabPRComment(repo_name=repo_name, pr_number=pr_number, body=body, id=id, comment_data=comment_data)
    return None


class BasePRComments(ABC):
    """
    Base class to use for retrieving all comments on a PR, which works differently for GitHub vs. GitLab.

    Args:
        repo_name (str): Full name of the repository (e.g. 'user/repo')
        pr_number (int): Pull request number
    """
    def __init__(self, repo_name, pr_number):
        self.repo_name = repo_name
        self.pr_number = pr_number
        self._pr_comments = []

    @abstractmethod
    def _get_comments(self):
        pass

    def list(self):
        self._get_comments()
        return self._pr_comments


class GitHubPRComments(BasePRComments):
    """
    PRComments class for use with GitHub.
    """
    def _get_comments(self):
        conn = github.get_instance()
        pr_comments_data = github_rest.list_issue_comments(conn, self.repo_name, self.pr_number)

        self._pr_comments = []
        for comment_data in pr_comments_data:
            pr_comment = GitHubPRComment(self.repo_name, self.pr_number, comment_data=comment_data)
            self._pr_comments.append(pr_comment)
        log(f"Loaded {len(self._pr_comments)} comments from PR {self.pr_number} of repo {self.repo_name}")


class GitLabPRComments(BasePRComments):
    """
    PRComments class for use with GitLab.
    """
    def _get_comments(self):
        conn = gitlab.get_instance()
        pr_comments_data = gitlab_rest.list_mr_notes(conn, self.repo_name, self.pr_number)

        self._pr_comments = []
        for comment_data in pr_comments_data:
            pr_comment = GitLabPRComment(self.repo_name, self.pr_number, comment_data=comment_data)
            self._pr_comments.append(pr_comment)
        log(f"Loaded {len(self._pr_comments)} comments from PR {self.pr_number} of repo {self.repo_name}")


# Type for subclasses of BasePRComments
PRComments = Union[GitHubPRComments, GitLabPRComments]


def create_pr_comments_instance(repo_name, pr_number):
    """
    Creates a PRComments instance for the configured Git hosting platform.

    Args:
        repo_name (string): The name of the repository
        pr_number (int): The number of the pull request in the repository

    Returns:
        PRComments instance or None
    """
    git_host = get_git_hosting_platform()
    if git_host == GITHUB:
        return GitHubPRComments(repo_name=repo_name, pr_number=pr_number)
    elif git_host == GITLAB:
        return GitLabPRComments(repo_name=repo_name, pr_number=pr_number)
    return None
