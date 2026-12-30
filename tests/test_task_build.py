# Tests for 'build' task of the EESSI build-and-deploy bot,
# see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Bob Droege (@bedroge)
# author: Kenneth Hoste (@boegel)
# author: Hafsa Naeem (@hafsa-naeem)
# author: Jacob Ziemke (@jacobz137)
# author: Pedro Santos Neves (@Neves-P)
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#

# Standard library imports
import filecmp
import os
import re
from unittest.mock import patch

# Third party imports (anything installed into the local Python environment)
from datetime import datetime
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from tasks.build import Job, create_submitted_job_comment, get_build_jobs_status_table
from tools import run_cmd, run_subprocess
from tools import config
from tools.build_params import EESSIBotBuildParams
from tasks.build import ARG_TYPE_KEY_VALUE, ARG_TYPE_STR_VALUE
from tools.event_info import GitHubEventInfo
from tools.job_metadata import create_metadata_file, read_metadata_file
from tools.pr_comments import PRCommentInfo

# Local tests imports (reusing code from other tests)
from tests.test_tools_event_info import get_event_info_from_file, GITHUB_EVENT_PATHS, COMMENT_CREATED
from tests.test_tools_pr_comments import StubConnections


def test_run_cmd(tmp_path):
    """Tests for run_cmd function."""
    log_file = os.path.join(tmp_path, "log.txt")
    output, err, exit_code = run_cmd("echo hello", 'test', tmp_path, log_file=log_file)

    assert exit_code == 0
    assert output == "hello\n"
    assert err == ""

    # Command fails and raise_on_error=True
    with pytest.raises(Exception):
        output, err, exit_code = run_cmd("ls -l /does_not_exists.txt", 'fail test', tmp_path, log_file=log_file)

        assert exit_code != 0
        assert output == ""
        assert "No such file or directory" in err

    # Command fails and raise_on_error=False
    output, err, exit_code = run_cmd("ls -l /does_not_exists.txt",
                                     'fail test',
                                     tmp_path,
                                     log_file=log_file,
                                     raise_on_error=False)

    assert exit_code != 0
    assert output == ""
    assert "No such file or directory" in err

    # Command does not exists and raise_on_error=True
    with pytest.raises(Exception):
        output, err, exit_code = run_cmd("this_command_does_not_exist", 'fail test', tmp_path, log_file=log_file)

        assert exit_code != 0
        assert output == ""
        assert ("this_command_does_not_exist: command not found" in err or
                "this_command_does_not_exist: not found" in err)

    # Command does not exists and raise_on_error=False
    output, err, exit_code = run_cmd("this_command_does_not_exist",
                                     'fail test',
                                     tmp_path,
                                     log_file=log_file,
                                     raise_on_error=False)

    assert exit_code != 0
    assert output == ""
    assert ("this_command_does_not_exist: command not found" in err or
            "this_command_does_not_exist: not found" in err)

    # Check that log_msg is written to log_file
    output, err, exit_code = run_cmd("echo hello", "test in file", tmp_path, log_file=log_file)
    with open(log_file, "r") as fp:
        assert "test in file" in fp.read()


def test_run_subprocess(tmp_path):
    """Tests for run_subprocess function."""
    log_file = os.path.join(tmp_path, "log.txt")
    output, err, exit_code = run_subprocess("echo hello", 'test', tmp_path, log_file=log_file)

    assert exit_code == 0
    assert output == "hello\n"
    assert err == ""

    # log_msg=""
    output, err, exit_code = run_subprocess("echo hello", "", tmp_path, log_file=log_file)

    assert exit_code == 0
    assert output == "hello\n"
    assert err == ""
    with open(log_file, "r") as fp:
        # TODO: Better way to do this?
        assert "run_subprocess(): Running" in fp.read()

    # working_dir=tmp_path
    output, err, exit_code = run_subprocess("pwd", "test", tmp_path, log_file=log_file)

    assert exit_code == 0
    assert f"{tmp_path}\n" == output
    assert err == ""

    # working_dir=None
    wd = os.getcwd()
    output, err, exit_code = run_subprocess("pwd", "test", None, log_file=log_file)

    assert exit_code == 0
    assert wd in output
    assert err == ""

    # env is not None
    output, err, exit_code = run_subprocess("env", "test", tmp_path, log_file=log_file, env={"DUMMY": "123"})

    assert exit_code == 0
    assert "DUMMY=123" in output
    assert err == ""

    # Command fails
    output, err, exit_code = run_subprocess("ls -l /does_not_exists.txt", 'fail test', tmp_path, log_file=log_file)

    assert exit_code != 0
    assert output == ""
    assert "No such file or directory" in err

    # Command does not exist
    output, err, exit_code = run_subprocess("this_command_does_not_exist", 'fail test', tmp_path, log_file=log_file)

    assert exit_code != 0
    assert output == ""
    assert ("this_command_does_not_exist: command not found" in err or "this_command_does_not_exist: not found" in err)

    # Check that log_msg is written to log_file
    output, err, exit_code = run_subprocess("echo hello", "test in file", tmp_path, log_file=log_file)
    with open(log_file, "r") as fp:
        assert "test in file" in fp.read()


# Helpers for testing create_submitted_job_comment


def install_fake_comment_creation(monkeypatch):
    """Replaces the GitHub connections wrapper and the REST function used to
    create PR comments; returns a list recording the posted comments."""
    stub = StubConnections("https://api.github.com")
    monkeypatch.setattr('tools.pr_comments.github', stub)

    created = []

    def fake_create_issue_comment(conn, repo_name, pr_number, body):
        created.append((repo_name, pr_number, body))
        return {"id": 1, "body": body}

    monkeypatch.setattr('tools.pr_comments.github_rest.create_issue_comment', fake_create_issue_comment)
    return created


def make_git_repo_with_commit(tmp_path):
    """Creates a Git repository with a single commit in the given directory."""
    import subprocess
    for git_cmd in (['git', 'init'],
                    ['git', 'config', 'user.name', 'test'],
                    ['git', 'config', 'user.email', 'test@test.com']):
        subprocess.run(git_cmd, cwd=tmp_path, capture_output=True)
    test_file = os.path.join(tmp_path, 'test.txt')
    with open(test_file, 'w') as file:
        file.write('test content')
    subprocess.run(['git', 'add', '.'], cwd=tmp_path, capture_output=True)
    subprocess.run(['git', 'commit', '-m', 'Initial commit'], cwd=tmp_path, capture_output=True)


@pytest.fixture
def github_pr_comment_event_info():
    comment_created_event_path = GITHUB_EVENT_PATHS[COMMENT_CREATED]
    event_info_dict = get_event_info_from_file(comment_created_event_path)
    yield GitHubEventInfo(event_info_dict)


# Expected header lines of a submitted job comment, rendered from the
# templates in tests/test_app.cfg ([submitted_job_comments] section) with
# app name 'test-app-github', job accelerator 'fpga/magic' and build
# parameters 'arch=amd/zen4,accel=nvidia/cc90'
EXPECTED_HEADER_LINES = (
    "New job on instance `test-app-github` for repository `EESSI`\n"
    "Building on: `architecture`&nbsp;and accelerator `fpga/magic`\n"
    "Building for: `amd/zen4`&nbsp;and accelerator `nvidia/cc90`\n"
    "Job dir: `/symlink`\n"
)


def test_create_submitted_job_comment_composes_full_comment_body(monkeypatch, github_pr_comment_event_info,
                                                                 tmp_path):
    """Tests that create_submitted_job_comment composes the comment for a newly
    submitted job from the configured templates (job handover protocol
    'hold_release') and posts it via the generic PR comment machinery."""
    created = install_fake_comment_creation(monkeypatch)
    make_git_repo_with_commit(tmp_path)

    ym = datetime.today().strftime('%Y.%m')
    job = Job(tmp_path, "test/architecture", "EESSI", "--speed-up", ym, 1, "fpga/magic", "user01", "")
    build_params = EESSIBotBuildParams("arch=amd/zen4,accel=nvidia/cc90")

    comment = create_submitted_job_comment(job, "123", github_pr_comment_event_info, "/symlink", build_params)

    # the comment was created once, for the repository and PR of the event
    assert len(created) == 1
    repo_name, pr_number, body = created[0]
    assert repo_name == github_pr_comment_event_info.repo_name
    assert pr_number == github_pr_comment_event_info.pr_number

    # the composed body starts with the header lines and the commit SHA line;
    # the commit SHA is obtained via the same command the function under test
    # uses ('git rev-parse FETCH_HEAD' in the job's working directory)
    commit_sha, _, _ = run_cmd('git rev-parse FETCH_HEAD', 'Get commit SHA', tmp_path, raise_on_error=False)
    commit_sha = commit_sha.strip() if commit_sha else ''
    expected_prefix = EXPECTED_HEADER_LINES + f"Commit SHA: `{commit_sha}`\n"
    assert body.startswith(expected_prefix)

    # ... and continues with the status table; per the 'hold_release' job
    # handover protocol, the job comment reports that the job awaits release
    # by the job manager
    assert re.search(r"\|date\|job status\|comment\|\n"
                     r"\|-+\|-+\|-+\|\n"
                     r"\|[A-Za-z]{3} \d{2} \d{2}:\d{2}:\d{2} UTC \d{4}\|submitted\|"
                     r"job id `123` awaits release by job manager\|$",
                     body)

    # the created comment is returned, with id and body adopted from the API
    # response
    assert comment.id == 1
    assert comment.body == body


def test_create_submitted_job_comment_delayed_begin_protocol(monkeypatch, github_pr_comment_event_info, tmp_path):
    """With the 'delayed_begin' job handover protocol, the status table reports
    when the job will become eligible to start (derived from the job manager's
    poll interval and the configured delay factor)."""
    created = install_fake_comment_creation(monkeypatch)
    make_git_repo_with_commit(tmp_path)

    original_read_config = config.read_config

    def read_config_delayed_begin(path='app.cfg'):
        cfg = original_read_config(path)
        cfg['buildenv']['job_handover_protocol'] = 'delayed_begin'
        cfg['job_manager']['poll_interval'] = '30'
        cfg['buildenv']['job_delay_begin_factor'] = '2'
        return cfg

    monkeypatch.setattr(config, 'read_config', read_config_delayed_begin)

    ym = datetime.today().strftime('%Y.%m')
    job = Job(tmp_path, "test/architecture", "EESSI", "--speed-up", ym, 1, "fpga/magic", "user01", "")
    build_params = EESSIBotBuildParams("arch=amd/zen4,accel=nvidia/cc90")

    comment = create_submitted_job_comment(job, "123", github_pr_comment_event_info, "/symlink", build_params)

    assert len(created) == 1
    body = created[0][2]

    # same header as with the 'hold_release' protocol
    commit_sha, _, _ = run_cmd('git rev-parse FETCH_HEAD', 'Get commit SHA', tmp_path, raise_on_error=False)
    commit_sha = commit_sha.strip() if commit_sha else ''
    expected_prefix = EXPECTED_HEADER_LINES + f"Commit SHA: `{commit_sha}`\n"
    assert body.startswith(expected_prefix)

    # eligibility is derived from poll interval (30s) and delay factor (2):
    # 30 * 2 = 60 seconds
    assert re.search(r"\|submitted\|job id `123` will be eligible to start in about 60 seconds\|$", body)

    assert comment.id == 1


def test_create_read_metadata_file(tmp_path):
    """Tests for function create_metadata_file."""
    # create some test data
    ym = datetime.today().strftime('%Y.%m')
    pr_number = 999
    job = Job(tmp_path, "test/architecture", "EESSI", "--speed_up_job", ym, pr_number, "fpga/magic", "user01", "")

    job_id = "123"

    git_host = "github"
    repo_name = "test_repo"
    pr_comment = PRCommentInfo(git_host, repo_name, pr_number, 77)
    create_metadata_file(job, job_id, pr_comment)

    expected_file = f"_bot_job{job_id}.metadata"
    expected_file_path = os.path.join(tmp_path, expected_file)
    # assert expected_file exists
    assert os.path.exists(expected_file_path)

    # assert file contents =
    # [PR]
    # git_host = github
    # repo = test_repo
    # pr_number = 999
    # pr_comment_id = 77
    # job_owner = user01
    test_file = "tests/test_bot_job123.metadata"
    assert filecmp.cmp(expected_file_path, test_file, shallow=False)

    # also check reading back of metadata file
    metadata = read_metadata_file(expected_file_path)
    assert "PR" in metadata
    assert metadata["PR"]["git_host"] == "github"
    assert metadata["PR"]["repo"] == "test_repo"
    assert metadata["PR"]["pr_number"] == "999"
    assert metadata["PR"]["pr_comment_id"] == "77"
    assert metadata["PR"]["job_owner"] == "user01"
    assert sorted(metadata["PR"].keys()) == ["git_host", "job_owner", "pr_comment_id", "pr_number", "repo"]

    # use directory that does not exist
    dir_does_not_exist = os.path.join(tmp_path, "dir_does_not_exist")
    job2 = Job(dir_does_not_exist, "test/architecture", "EESSI", "--speed_up_job", ym, pr_number, "fpga/magic",
               "user01", "")
    job_id2 = "222"
    with pytest.raises(FileNotFoundError):
        create_metadata_file(job2, job_id2, pr_comment)

    # use directory without write permission
    dir_without_write_perm = os.path.join("/")
    job3 = Job(dir_without_write_perm, "test/architecture", "EESSI", "--speed_up_job", ym, pr_number, "fpga/magic",
               "user01", "")
    job_id3 = "333"
    with pytest.raises(OSError):
        create_metadata_file(job3, job_id3, pr_comment)

    # disk quota exceeded (difficult to create and unlikely to happen because
    # partition where file is stored is usually very large)

    # use undefined values for parameters
    # job_id = None
    job4 = Job(tmp_path, "test/architecture", "EESSI", "--speed_up_job", ym, pr_number, "fpga/magic", "user01", "")
    job_id4 = None
    create_metadata_file(job4, job_id4, pr_comment)

    expected_file4 = f"_bot_job{job_id}.metadata"
    expected_file_path4 = os.path.join(tmp_path, expected_file4)
    # assert expected_file exists
    assert os.path.exists(expected_file_path4)

    # assert file contents =
    test_file = "tests/test_bot_job123.metadata"
    assert filecmp.cmp(expected_file_path4, test_file, shallow=False)

    # use undefined values for parameters
    # job.working_dir = None
    job5 = Job(None, "test/architecture", "EESSI", "--speed_up_job", ym, pr_number, "fpga/magic", "user01", "")
    job_id5 = "555"
    with pytest.raises(TypeError):
        create_metadata_file(job5, job_id5, pr_comment)


# Classes mocking PRComment and PRComments classes
# For use in test_get_build_jobs_status_table
class MockPRComment:
    def __init__(self, body, comment_data):
        self.body = body
        self.comment_data = comment_data


class MockPRComments:
    def __init__(self, comments):
        self._comments = comments

    def list(self):
        return self._comments


def test_get_build_jobs_status_table(monkeypatch):
    """Tests that get_build_jobs_status_table extracts build job information
    from the comments on a PR."""
    comment_body = "\n".join([
        "New job on instance `pytest` for repository `EESSI/software-layer`",
        "Building on: `x86_64/generic`",
        "Building for: `x86_64/generic`",
        "Job dir: `symlink`",
        "Commit SHA: `abc123`",
        "|date|job status|comment|",
        "|----------|----------|------------------------|",
        "|Jan 01 00:00:00 UTC 2025|finished|SUCCESS|",
    ])
    comments = [MockPRComment(body=comment_body, comment_data={"html_url": "https://example.com"})]
    pr_comments = MockPRComments(comments)
    pr_url = "https://github.com/EESSI/software-layer/pull/1"
    with patch("tasks.build.create_pr_comments_instance", return_value=pr_comments):
        status_table = get_build_jobs_status_table("EESSI/software-layer", 1, pr_url)

    assert status_table['commit sha'] == ['abc123']
    assert status_table['result'] == [':grin: SUCCESS']
    assert status_table['url'] == ["https://example.com"]


class TestValidateArgs:
    """Tests for validate_args function in tasks/build.py"""

    def test_job_env_vars_exact_match(self):
        from tasks.build import validate_args
        patterns = [{"key": "^SKIP_TESTS$", "value": "^yes$"}]
        accepted, rejected = validate_args(["SKIP_TESTS=yes"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == ["SKIP_TESTS=yes"]
        assert rejected == []

    def test_job_env_vars_regex_match(self):
        from tasks.build import validate_args
        patterns = [{"key": "SKIP_.*", "value": "yes|no"}]
        accepted, rejected = validate_args(
            ["SKIP_TESTS=yes", "SKIP_INTEGRATION=no"], patterns, arg_type=ARG_TYPE_KEY_VALUE
        )
        assert accepted == ["SKIP_TESTS=yes", "SKIP_INTEGRATION=no"]
        assert rejected == []

    def test_job_env_vars_rejected_value(self):
        from tasks.build import validate_args
        patterns = [{"key": "^SKIP_TESTS$", "value": "^yes$"}]
        accepted, rejected = validate_args(["SKIP_TESTS=maybe"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == []
        assert rejected == ["SKIP_TESTS=maybe"]

    def test_job_env_vars_rejected_key(self):
        from tasks.build import validate_args
        patterns = [{"key": "^SKIP_TESTS$", "value": "^yes$"}]
        accepted, rejected = validate_args(["OTHER=yes"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == []
        assert rejected == ["OTHER=yes"]

    def test_job_env_vars_missing_equals(self):
        from tasks.build import validate_args
        patterns = [{"key": ".*", "value": ".*"}]
        accepted, rejected = validate_args(["INVALID"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == []
        assert rejected == ["INVALID"]

    def test_submit_args_match(self):
        from tasks.build import validate_args
        patterns = [{"value": "--time=.*"}]
        accepted, rejected = validate_args(["--time=01:00:00"], patterns, arg_type=ARG_TYPE_STR_VALUE)
        assert accepted == ["--time=01:00:00"]
        assert rejected == []

    def test_submit_args_rejected(self):
        from tasks.build import validate_args
        patterns = [{"value": "--time=.*"}]
        accepted, rejected = validate_args(["--partition=gpu"], patterns, arg_type=ARG_TYPE_STR_VALUE)
        assert accepted == []
        assert rejected == ["--partition=gpu"]

    def test_empty_patterns_reject_all(self):
        from tasks.build import validate_args
        accepted, rejected = validate_args(["SKIP_TESTS=yes"], [], arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == []
        assert rejected == ["SKIP_TESTS=yes"]


class TestGetAllowedArgs:
    """Tests for get_allowed_args function in tasks/build.py"""

    def test_auto_migrate_from_exportvars(self):
        from tasks.build import get_allowed_args
        import json
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_exportvars": json.dumps(["SKIP_TESTS=yes", "SKIP_TESTS=no"]),
        }
        result = get_allowed_args(cfg, "allowed_job_env_vars")
        assert len(result) == 2
        assert result[0]["key"] == "^SKIP_TESTS$"
        assert result[0]["value"] == "^yes$"
        assert result[1]["key"] == "^SKIP_TESTS$"
        assert result[1]["value"] == "^no$"

    def test_job_env_vars_takes_precedence_over_exportvars(self):
        from tasks.build import get_allowed_args
        import json
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_exportvars": json.dumps(["SKIP_TESTS=yes"]),
            "allowed_job_env_vars": json.dumps([{"key": "DEBUG_.*", "value": "true|false"}]),
        }
        result = get_allowed_args(cfg, "allowed_job_env_vars")
        assert len(result) == 1
        assert result[0]["key"] == "DEBUG_.*"

    def test_submit_args_no_legacy_fallback(self):
        from tasks.build import get_allowed_args
        import json
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_exportvars": json.dumps(["SKIP_TESTS=yes"]),
        }
        result = get_allowed_args(cfg, "allowed_submit_args")
        assert result == []

    def test_empty_settings(self):
        from tasks.build import get_allowed_args
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {}
        assert get_allowed_args(cfg, "allowed_job_env_vars") == []
        assert get_allowed_args(cfg, "allowed_submit_args") == []

    def test_invalid_json_returns_empty(self, monkeypatch):
        # If the JSON cannot be decoded, get_allowed_args should log and
        # return [] rather than calling error() (which exits the process).
        log_msgs = []
        monkeypatch.setattr("tasks.build.log", lambda msg: log_msgs.append(msg))
        from tasks.build import get_allowed_args
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_job_env_vars": "not valid json",
        }
        assert get_allowed_args(cfg, "allowed_job_env_vars") == []
        assert any("could not be decoded" in msg for msg in log_msgs)

    def test_invalid_json_legacy_returns_empty(self, monkeypatch):
        # Same for the legacy allowed_exportvars auto-migration path.
        log_msgs = []
        monkeypatch.setattr("tasks.build.log", lambda msg: log_msgs.append(msg))
        from tasks.build import get_allowed_args
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_exportvars": "not valid json",
        }
        assert get_allowed_args(cfg, "allowed_job_env_vars") == []
        assert any("could not be decoded" in msg for msg in log_msgs)


class TestCheckAllowedArgsConfig:
    """Tests for check_allowed_args_config function in tasks/build.py"""

    def test_valid_json_passes(self):
        from tasks.build import check_allowed_args_config
        import json
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_job_env_vars": json.dumps([{"key": "SKIP_.*", "value": "yes|no"}]),
            "allowed_submit_args": json.dumps([{"value": "--time=.*"}]),
            "allowed_exportvars": json.dumps(["SKIP_TESTS=yes"]),
        }
        assert check_allowed_args_config(cfg) is True

    def test_invalid_json_fails(self, monkeypatch):
        # Should return False and log an error about the decode failure.
        log_msgs = []
        monkeypatch.setattr("tasks.build.log", lambda msg: log_msgs.append(msg))
        from tasks.build import check_allowed_args_config
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_job_env_vars": "not valid json",
        }
        assert check_allowed_args_config(cfg) is False
        assert any("could not be decoded" in msg for msg in log_msgs)

    def test_empty_settings_pass(self):
        from tasks.build import check_allowed_args_config
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {}
        assert check_allowed_args_config(cfg) is True


class TestSanitizeArg:
    """Tests for check_arg function in tasks/build.py"""

    def test_safe_job_env_vars(self):
        from tasks.build import check_arg
        assert check_arg("SKIP_TESTS=yes", ARG_TYPE_KEY_VALUE)

    def test_safe_job_env_vars_with_dollar(self):
        # '$' is allowed in job_env_vars values (e.g. EB_ARGS=--installpath=/tmp/$USER/pr12345)
        # because job_env_vars are written to export_vars.sh and sourced by the shell.
        from tasks.build import check_arg
        assert check_arg("EB_ARGS=--installpath=/tmp/$USER/pr12345", ARG_TYPE_KEY_VALUE)

    def test_safe_job_env_vars_empty_value(self):
        # An empty value is allowed (e.g. FOO= to unset a variable).
        from tasks.build import check_arg
        assert check_arg("FOO=", ARG_TYPE_KEY_VALUE)

    def test_safe_submit_args(self):
        from tasks.build import check_arg
        assert check_arg("--time=01:00:00", ARG_TYPE_STR_VALUE)
        assert check_arg("--export=ALL,FOO=bar", ARG_TYPE_STR_VALUE)

    def test_rejects_backticks(self):
        from tasks.build import check_arg
        assert not check_arg("VAR=yes`echo dangerous`", ARG_TYPE_KEY_VALUE)

    def test_rejects_dollar_paren(self):
        from tasks.build import check_arg
        assert not check_arg("VAR=$(malicious)", ARG_TYPE_KEY_VALUE)

    def test_rejects_semicolon(self):
        from tasks.build import check_arg
        assert not check_arg("--time=01:00:00;echo dangerous", ARG_TYPE_STR_VALUE)

    def test_rejects_pipe(self):
        from tasks.build import check_arg
        assert not check_arg("VAR=value|cat /etc/passwd", ARG_TYPE_KEY_VALUE)

    def test_rejects_ampersand(self):
        from tasks.build import check_arg
        assert not check_arg("VAR=value&&malicious", ARG_TYPE_KEY_VALUE)

    def test_rejects_spaces_in_job_env_vars_value(self):
        # Spaces in job_env_vars values are still rejected. Note: the upstream parser
        # (tools/commands.py) splits commands on whitespace, so a value with
        # spaces would already be broken before reaching check_arg. Supporting
        # quoted values with spaces would require parser changes.
        from tasks.build import check_arg
        assert not check_arg("VAR=with spaces", ARG_TYPE_KEY_VALUE)

    def test_rejects_spaces_in_submit_args(self):
        from tasks.build import check_arg
        assert not check_arg("--time=01:00:00 echo dangerous", ARG_TYPE_STR_VALUE)

    def test_rejects_dollar_in_submit_args(self):
        # '$' is not allowed in submit_args because they are appended to an
        # sbatch command line executed with shell=True.
        from tasks.build import check_arg
        assert not check_arg("--time=$FOO", ARG_TYPE_STR_VALUE)

    def test_rejects_injection_in_key(self):
        # A key like ${UNDEF:-rm -rf} must be rejected: keys must be valid
        # shell identifiers ([a-zA-Z_][a-zA-Z0-9_]*).
        from tasks.build import check_arg
        assert not check_arg("${UNDEF:-echo dangerous}=yes", ARG_TYPE_KEY_VALUE)

    def test_rejects_newline(self):
        from tasks.build import check_arg
        assert not check_arg("VAR=with\nnewline", ARG_TYPE_KEY_VALUE)


class TestValidateArgsSecurity:
    """Tests that validate_args blocks shell injection even with permissive patterns"""

    def test_permissive_pattern_allows_safe_arg(self):
        from tasks.build import validate_args
        patterns = [{"key": ".*", "value": ".*"}]
        accepted, rejected = validate_args(["SKIP_TESTS=yes"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == ["SKIP_TESTS=yes"]
        assert rejected == []

    def test_permissive_pattern_allows_dollar_in_job_env_vars_value(self):
        # '$' in job_env_vars values is safe (export_vars.sh is sourced by the shell)
        # and should pass even with a permissive '.*' pattern.
        from tasks.build import validate_args
        patterns = [{"key": ".*", "value": ".*"}]
        accepted, rejected = validate_args(
            ["EB_ARGS=--installpath=/tmp/$USER/pr12345"], patterns, arg_type=ARG_TYPE_KEY_VALUE
        )
        assert accepted == ["EB_ARGS=--installpath=/tmp/$USER/pr12345"]
        assert rejected == []

    def test_permissive_pattern_blocks_injection_job_env_vars(self):
        from tasks.build import validate_args
        patterns = [{"key": ".*", "value": ".*"}]
        accepted, rejected = validate_args(["EVIL=yes`echo dangerous`"], patterns, arg_type=ARG_TYPE_KEY_VALUE)
        assert accepted == []
        assert rejected == ["EVIL=yes`echo dangerous`"]

    def test_permissive_pattern_blocks_injection_submit_args(self):
        from tasks.build import validate_args
        patterns = [{"value": ".*"}]
        accepted, rejected = validate_args(["--time=01:00:00;echo dangerous"], patterns, arg_type=ARG_TYPE_STR_VALUE)
        assert accepted == []
        assert rejected == ["--time=01:00:00;echo dangerous"]

    def test_permissive_pattern_blocks_injection_in_key(self):
        # Even with '.*' for both key and value, a key containing shell
        # metacharacters (e.g. ${UNDEF:-echo dangerous}) must be rejected.
        from tasks.build import validate_args
        patterns = [{"key": ".*", "value": ".*"}]
        accepted, rejected = validate_args(
            ["${UNDEF:-echo dangerous}=yes"], patterns, arg_type=ARG_TYPE_KEY_VALUE
        )
        assert accepted == []
        assert rejected == ["${UNDEF:-echo dangerous}=yes"]


class TestCheckPatternsWellformed:
    """Tests for check_patterns_wellformed function in tasks/build.py.

    check_patterns_wellformed checks that pattern entries read from configuration are
    well-formed dicts with string 'key'/'value' fields. The rules differ
    slightly between job_env_vars and submit_args:
    - job_env_vars entries require both 'key' and 'value' to be strings
    - submit_args entries require only 'value' to be a string (no 'key' field)
    Invalid entries are silently dropped. A warning is logged for any entry
    whose 'value' is '.*' (matches anything), but the entry is still kept.
    """

    def test_valid_patterns_pass_through(self):
        from tasks.build import check_patterns_wellformed
        result = check_patterns_wellformed(
            [{"key": "SKIP_.*", "value": "yes|no"}], "allowed_job_env_vars"
        )
        assert len(result) == 1

    def test_non_dict_entry_dropped(self):
        # For submit_args only the 'value' field is validated (no 'key' required).
        from tasks.build import check_patterns_wellformed
        result = check_patterns_wellformed(["notadict", {"value": "ok"}], "allowed_submit_args")
        assert len(result) == 1

    def test_non_string_value_dropped(self):
        # 123 is not a valid value because 'value' must be a string (regex
        # pattern), not an integer.
        from tasks.build import check_patterns_wellformed
        result = check_patterns_wellformed([{"value": 123}], "allowed_submit_args")
        assert len(result) == 0

    def test_non_string_key_dropped(self):
        from tasks.build import check_patterns_wellformed
        result = check_patterns_wellformed([{"key": 123, "value": "ok"}], "allowed_job_env_vars")
        assert len(result) == 0

    def test_non_list_returns_empty(self):
        from tasks.build import check_patterns_wellformed
        assert check_patterns_wellformed("notalist", "allowed_job_env_vars") == []

    def test_get_allowed_args_drops_invalid_config_entries(self):
        # Config contains three entries: a valid dict, a bare string (not a
        # dict), and a dict with a non-string value (123 is an int, not a
        # regex string). Only the first entry should survive validation.
        from tasks.build import get_allowed_args
        import json
        import configparser
        cfg = configparser.ConfigParser()
        cfg["buildenv"] = {
            "allowed_submit_args": json.dumps([{"value": "--time=.*"}, "badentry", {"value": 123}]),
        }
        result = get_allowed_args(cfg, "allowed_submit_args")
        assert len(result) == 1
        assert result[0]["value"] == "--time=.*"
