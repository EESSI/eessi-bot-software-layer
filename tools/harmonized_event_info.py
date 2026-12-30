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
Harmonized view of the information provided by an event.

Wraps a pure EventInfo instance (tools/event_info.py), which strictly models
the information contained in an event payload. All properties are delegated
to the wrapped instance, except where the payload of one platform lacks
information that consumers need for their work; such gaps are resolved via
the Git hosting platform's API.

Currently, there is a single gap: payloads of GitHub issue_comment events do
not include the base branch of the pull request a comment refers to. All
other information used by the bot is available in the payloads of both
supported platforms.
"""

# Standard library imports
from functools import cached_property

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from connections import github, github_rest
from tools.event_info import GitHubEventInfo


class HarmonizedEventInfo():
    """
    Wraps a pure EventInfo instance and resolves payload gaps via the Git
    hosting platform's API where needed. Attribute access and subscripting
    are delegated to the wrapped instance; only the properties that need
    resolving are implemented here.
    """
    def __init__(self, event_info):
        self.wrapped = event_info

    # Delegates any attribute that is not defined by this class itself
    def __getattr__(self, name):
        return getattr(self.wrapped, name)

    # Delegates subscripting (implemented for compatibility, like in
    # BaseEventInfo)
    def __getitem__(self, key):
        return self.wrapped[key]

    @cached_property
    def pr_base_branch(self):
        """
        Gets the base branch of the pull request an event refers to.

        Delegates to the wrapped instance, unless it reports no base branch
        for a GitHub PR comment; in that case the base branch is fetched
        from the GitHub API (issue_comment payloads do not include it).
        For events that do not refer to a pull request, "" is reported.

        Returns:
            Name of the base branch (string); "" if the event does not
            refer to a pull request
        """
        pr_base_branch = self.wrapped.pr_base_branch
        if pr_base_branch:
            return pr_base_branch

        if isinstance(self.wrapped, GitHubEventInfo) and self.wrapped.is_pr_comment:
            conn = github.get_instance()
            pr = github_rest.get_pull(conn, self.wrapped.repo_name, self.wrapped.pr_number)
            pr_base_branch = pr["base"]["ref"]

        return pr_base_branch
