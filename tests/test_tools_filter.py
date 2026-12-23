# Tests for functions defined in 'tools/filter.py' of the EESSI
# build-and-deploy bot, see https://github.com/EESSI/eessi-bot-software-layer
#
# The bot helps with requests to add software installations to the
# EESSI software layer, see https://github.com/EESSI/software-layer
#
# author: Thomas Roeblitz (@trz42)
#
# license: GPLv2
#

# Standard library imports
import copy

# Third party imports (anything installed into the local Python environment)
from unittest.mock import patch
import pytest

# Local application imports (anything from EESSI/eessi-bot-software-layer)
from tools.filter import (COMPONENT_TOO_SHORT,
                          COMPONENT_UNKNOWN,
                          DUPLICATE_FILTER_COMPONENT,
                          EESSIBotActionFilter,
                          EESSIBotActionFilterError,
                          FILTER_COMPONENT_ACCEL,
                          FILTER_COMPONENT_ARCH,
                          FILTER_COMPONENT_EXPORT,
                          FILTER_COMPONENT_INST,
                          FILTER_COMPONENT_REPO,
                          FILTER_EMPTY_VALUE,
                          FILTER_FORMAT_ERROR,
                          UNKNOWN_COMPONENT_CONST)


def test_empty_action_filter():
    af = EESSIBotActionFilter("")
    expected = ''
    actual = af.to_string()
    assert expected == actual


def test_add_wellformed_filter_from_string():
    af = EESSIBotActionFilter("")
    component = 'acc'
    value = 'nvidia/cc80'
    af.add_filter_from_string(f"{component}:{value}")
    expected = f"accelerator:{value}"
    actual = af.to_string()
    assert expected == actual


def test_add_non_wellformed_filter_from_string():
    af = EESSIBotActionFilter("")
    component1 = 'acc'
    filter_string1 = f"{component1}"
    with pytest.raises(Exception) as err1:
        af.add_filter_from_string(filter_string1)
    assert err1.type == EESSIBotActionFilterError
    expected_msg1 = FILTER_FORMAT_ERROR.format(filter_string=filter_string1)
    assert str(err1.value) == expected_msg1

    component2 = 'a'
    value2 = 'zen4'
    filter_string2 = f"{component2}:{value2}"
    with pytest.raises(Exception) as err2:
        af.add_filter_from_string(filter_string2)
    assert err2.type == EESSIBotActionFilterError
    expected_msg2 = COMPONENT_TOO_SHORT.format(component=component2, value=value2)
    assert str(err2.value) == expected_msg2

    component3 = 'arc'
    value3 = ''
    filter_string3 = f"{component3}:{value3}"
    with pytest.raises(Exception) as err3:
        af.add_filter_from_string(filter_string3)
    assert err3.type == EESSIBotActionFilterError
    expected_msg3 = FILTER_EMPTY_VALUE.format(filter_string=filter_string3)
    assert str(err3.value) == expected_msg3


def test_add_single_action_filter():
    af = EESSIBotActionFilter("")
    component = 'arch'
    value = 'x86_64/intel/cascadelake'
    af.add_filter(component, value)
    expected = f"architecture:{value}"
    actual = af.to_string()
    assert expected == actual


def test_add_non_supported_component():
    af = EESSIBotActionFilter("")
    component = 'machine'
    value = 'x86_64/intel/cascadelake'
    with pytest.raises(Exception) as err:
        af.add_filter(component, value)
    assert err.type == EESSIBotActionFilterError
    expected_msg = COMPONENT_UNKNOWN.format(component=component, value=value)
    assert str(err.value) == expected_msg


def test_add_too_short_supported_component():
    af = EESSIBotActionFilter("")
    component = 'a'
    value = 'x86_64/intel/cascadelake'
    with pytest.raises(Exception) as err:
        af.add_filter(component, value)
    assert err.type == EESSIBotActionFilterError
    expected_msg = COMPONENT_TOO_SHORT.format(component=component, value=value)
    assert str(err.value) == expected_msg


@pytest.fixture
def complex_filter():
    af = EESSIBotActionFilter("")
    component1 = 'arch'
    value1 = 'x86_64/intel/cascadelake'
    af.add_filter(component1, value1)
    component2 = 'repo'
    value2 = 'nessi.no-2022.A'
    af.add_filter(component2, value2)
    component3 = 'inst'
    value3 = 'A'
    af.add_filter(component3, value3)
    yield af


def test_remove_existing_filter(complex_filter):
    component1 = FILTER_COMPONENT_ARCH
    value1 = 'x86_64/intel/cascadelake'
    filter_string1 = f"{component1}:{value1}"
    component2 = FILTER_COMPONENT_REPO
    value2 = 'nessi.no-2022.A'
    filter_string2 = f"{component2}:{value2}"
    component3 = FILTER_COMPONENT_INST
    value3 = 'A'
    filter_string3 = f"{component3}:{value3}"

    # remove last filter
    org_filter = copy.deepcopy(complex_filter)
    org_filter.remove_filter(component3, value3)
    expected = filter_string1
    expected += f" {filter_string2}"
    actual = org_filter.to_string()
    assert expected == actual

    # remove second last filter
    org_filter = copy.deepcopy(complex_filter)
    org_filter.remove_filter(component2, value2)
    expected = filter_string1
    expected += f" {filter_string3}"
    actual = org_filter.to_string()
    assert expected == actual

    # remove first filter
    org_filter = copy.deepcopy(complex_filter)
    org_filter.remove_filter(component1, value1)
    expected = filter_string2
    expected += f" {filter_string3}"
    actual = org_filter.to_string()
    assert expected == actual


def test_remove_non_existing_filter(complex_filter):
    component = 'accel'
    value = 'amd/gfx90a'

    # remove non-existing filter
    org_filter = copy.deepcopy(complex_filter)
    org_filter.remove_filter(component, value)
    org_filter_str = org_filter.to_string()
    complex_filter_str = complex_filter.to_string()
    assert org_filter_str == complex_filter_str


def test_remove_filter_errors(complex_filter):
    component1 = 'ac'
    value1 = 'amd/gfx90a'
    component2 = 'operating_system'
    value2 = 'linux'

    # remove filter using too short component name
    org_filter = copy.deepcopy(complex_filter)
    with pytest.raises(Exception) as err1:
        org_filter.remove_filter(component1, value1)
    assert err1.type == EESSIBotActionFilterError
    expected_msg1 = COMPONENT_TOO_SHORT.format(component=component1, value=value1)
    assert str(err1.value) == expected_msg1

    # remove filter using unknown component name
    org_filter = copy.deepcopy(complex_filter)
    with pytest.raises(Exception) as err2:
        org_filter.remove_filter(component2, value2)
    assert err2.type == EESSIBotActionFilterError
    expected_msg2 = COMPONENT_UNKNOWN.format(component=component2, value=value2)
    assert str(err2.value) == expected_msg2


def test_empty_filter_to_string():
    af = EESSIBotActionFilter("")
    expected = ''
    actual = af.to_string()
    assert expected == actual


@pytest.mark.parametrize("context,components,expected", [
    # no filters defined and nothing required --> match
    ({}, [], True),
    # no filters defined, but context present and nothing required --> match
    ({"architecture": "x86_64"}, [], True),
    # no filters defined, required component cannot be matched by any filter --> no match
    ({"architecture": "x86_64"}, [FILTER_COMPONENT_ARCH], False),
    # no filters defined, required component missing from context --> no match
    ({}, [FILTER_COMPONENT_ARCH], False),
])
def test_empty_filter_check_filters(context, components, expected):
    af = EESSIBotActionFilter("")
    actual = af.check_filters(context, components)
    assert expected == actual


def test_arch_filter_to_string():
    af = EESSIBotActionFilter("")
    component = 'arch'
    value = 'x86_64/intel/cascadelake'
    af.add_filter(component, value)
    expected = f"architecture:{value}"
    actual = af.to_string()
    assert expected == actual


def test_arch_filter_unknown_component_raises():
    af = EESSIBotActionFilter("")
    component = 'arch'
    value = 'x86_64/intel/cascadelake'
    af.add_filter(component, value)
    context = {"architecture": "x86_64/intel/cascadelake"}
    components = ['OTHER']
    with pytest.raises(Exception) as err:
        af.check_filters(context, components)
    assert err.type == EESSIBotActionFilterError
    expected_msg = UNKNOWN_COMPONENT_CONST.format(component=components[0])
    assert str(err.value) == expected_msg


@pytest.mark.parametrize("context,components,expected", [
    # filter matches context for required component
    ({"architecture": "x86_64/intel/cascadelake"}, [FILTER_COMPONENT_ARCH], True),
    # nothing required, filter matches context
    ({"architecture": "x86_64/intel/cascadelake"}, [], True),
    # nothing required, but context lacks the filter's component --> no match
    ({}, [], False),
    # required component missing from both filter and context --> no match
    ({}, [FILTER_COMPONENT_ARCH], False),
    # required component not provided by filter --> no match
    ({"architecture": "x86_64/intel/cascadelake"}, [FILTER_COMPONENT_INST], False),
    # second required component not provided by filter --> no match
    ({"architecture": "x86_64/intel/cascadelake"}, [FILTER_COMPONENT_ARCH, FILTER_COMPONENT_INST], False),
])
def test_arch_filter_check_filters(context, components, expected):
    af = EESSIBotActionFilter("")
    af.add_filter('arch', 'x86_64/intel/cascadelake')
    actual = af.check_filters(context, components)
    assert expected == actual


def test_complex_filter_to_string(complex_filter):
    expected = "architecture:x86_64/intel/cascadelake"
    expected += " repository:nessi.no-2022.A"
    expected += " instance:A"
    actual = complex_filter.to_string()
    assert expected == actual


def test_complex_filter_unknown_component_raises(complex_filter):
    context = {"architecture": "x86_64/intel/cascadelake"}
    components = ['OTHER']
    with pytest.raises(Exception) as err:
        complex_filter.check_filters(context, components)
    assert err.type == EESSIBotActionFilterError
    expected_msg = UNKNOWN_COMPONENT_CONST.format(component=components[0])
    assert str(err.value) == expected_msg


@pytest.mark.parametrize("context,components,expected", [
    # empty context: filters are not present in context --> no match
    ({}, [], False),
    # only architecture provided in context: repository and instance filters
    # are not present in context --> no match
    ({"architecture": "x86_64/intel/cascadelake"}, [FILTER_COMPONENT_ARCH], False),
    # context only provides filter components partially --> no match
    ({"architecture": "x86_64/intel/cascadelake", "repository": "nessi.no-2022.A"},
     [FILTER_COMPONENT_ARCH, FILTER_COMPONENT_REPO], False),
    # all filter components match the context --> match
    ({"architecture": "x86_64/intel/cascadelake", "repository": "nessi.no-2022.A", "instance": "A"},
     [FILTER_COMPONENT_ARCH, FILTER_COMPONENT_REPO], True),
    # additional context keys that have no filter do not prevent a match
    ({"architecture": "x86_64/intel/cascadelake", "repository": "nessi.no-2022.A", "instance": "A",
      "job": 1234},
     [FILTER_COMPONENT_ARCH, FILTER_COMPONENT_INST, FILTER_COMPONENT_REPO], True),
    # mismatching architecture value --> no match
    ({"architecture": "x86_64/amd/zen4", "repository": "EESSI", "instance": "mybot", "job": 1234},
     [FILTER_COMPONENT_ARCH], False),
    # mismatching repository value --> no match
    ({"architecture": "x86_64/intel/cascadelake", "repository": "EESSI", "instance": "A"},
     [FILTER_COMPONENT_REPO], False),
    # mismatching instance value --> no match
    ({"architecture": "x86_64/intel/cascadelake", "repository": "nessi.no-2022.A", "instance": "B"},
     [FILTER_COMPONENT_INST], False),
])
def test_complex_filter_check_filters(complex_filter, context, components, expected):
    actual = complex_filter.check_filters(context, components)
    assert expected == actual


@pytest.fixture
def arch_filter_slash_syntax():
    af = EESSIBotActionFilter("")
    component = 'arch'
    value = 'x86_64/intel/cascadelake'
    af.add_filter(component, value)
    yield af


def test_match_architecture_syntax_slash(arch_filter_slash_syntax):
    components = [FILTER_COMPONENT_ARCH]
    context = {"architecture": "x86_64/intel/cascadelake"}
    expected = True
    actual = arch_filter_slash_syntax.check_filters(context, components)
    assert expected == actual

    context = {"architecture": "x86_64-intel-cascadelake"}
    expected = False
    actual = arch_filter_slash_syntax.check_filters(context, components)
    assert expected == actual

    components = [FILTER_COMPONENT_ARCH]
    context = {"architecture": "x86_64-intel-cascadelake"}
    expected = False
    actual = arch_filter_slash_syntax.check_filters(context, components)
    assert expected == actual

    context = {"architecture": "x86_64/intel-cascadelake"}
    expected = False
    actual = arch_filter_slash_syntax.check_filters(context, components)
    assert expected == actual


@pytest.fixture
def accel_filter_slash_syntax():
    af = EESSIBotActionFilter("")
    component = 'accel'
    value = 'nvidia/cc70'
    af.add_filter(component, value)
    yield af


def test_match_accelerator_syntax_slash(accel_filter_slash_syntax):
    components = [FILTER_COMPONENT_ACCEL]
    context = {"accelerator": "nvidia/cc70"}
    expected = True
    actual = accel_filter_slash_syntax.check_filters(context, components)
    assert expected == actual

    context = {"accelerator": "nvidia=cc70"}
    expected = False
    actual = accel_filter_slash_syntax.check_filters(context, components)
    assert expected == actual


@pytest.fixture
def accel_filter_equal_syntax():
    af = EESSIBotActionFilter("")
    component = 'accel'
    value = 'amd/gfx90a'
    af.add_filter(component, value)
    yield af


def test_match_accelerator_syntax_equal(accel_filter_equal_syntax):
    components = [FILTER_COMPONENT_ACCEL]
    context = {"accelerator": "amd=gfx90a"}
    expected = False
    actual = accel_filter_equal_syntax.check_filters(context, components)
    assert expected == actual

    context = {"accelerator": "amd/gfx90a"}
    expected = True
    actual = accel_filter_equal_syntax.check_filters(context, components)
    assert expected == actual


def test_filter_creation():
    """Test basic filter creation from string"""
    filter_str = "arch:x86_64 inst:AWS repo:eessi-2023.06"
    action_filter = EESSIBotActionFilter(filter_str)

    # Check that filters were parsed correctly
    assert len(action_filter.action_filters) == 3
    assert action_filter.get_filter_by_component(FILTER_COMPONENT_ARCH) == ['x86_64']
    assert action_filter.get_filter_by_component(FILTER_COMPONENT_INST) == ['AWS']
    assert action_filter.get_filter_by_component(FILTER_COMPONENT_REPO) == ['eessi-2023.06']


def test_unexpected_exception_handling():
    """Test that unexpected exceptions in filter creation are logged and re-raised"""
    # Create a mock exception
    mock_exception = ValueError("Test unexpected error")

    # Mock the log function to verify it's called
    with patch('tools.filter.log') as mock_log:
        # Mock the add_filter_from_string method to raise our mock exception
        with patch.object(EESSIBotActionFilter, 'add_filter_from_string', side_effect=mock_exception):
            # Try to create a filter, which should raise our mock exception
            with pytest.raises(ValueError) as exc_info:
                EESSIBotActionFilter("arch:x86_64")

            # Verify the exception was re-raised
            assert exc_info.value == mock_exception

            # Verify the log function was called with the expected message
            mock_log.assert_called_once()
            log_call_args = mock_log.call_args[0][0]
            assert "Unexpected err=" in log_call_args
            assert "Test unexpected error" in log_call_args
            assert "type(err)=<class 'ValueError'>" in log_call_args


def test_filter_creation_invalid_format():
    """Test filter creation with invalid format"""
    with pytest.raises(EESSIBotActionFilterError):
        EESSIBotActionFilter("invalid_format")


def test_filter_creation_empty_value():
    """Test filter creation with empty value"""
    with pytest.raises(EESSIBotActionFilterError):
        EESSIBotActionFilter("arch:")


def test_filter_creation_short_component():
    """Test filter creation with component name too short"""
    with pytest.raises(EESSIBotActionFilterError):
        EESSIBotActionFilter("ar:x86_64")


def test_add_filter():
    """Test adding a filter manually"""
    action_filter = EESSIBotActionFilter("")
    action_filter.add_filter("arch", "x86_64")
    assert action_filter.get_filter_by_component(FILTER_COMPONENT_ARCH) == ['x86_64']


def test_remove_filter():
    """Test removing a filter"""
    action_filter = EESSIBotActionFilter("arch:x86_64 inst:AWS")
    action_filter.remove_filter("arch", "x86_64")
    assert len(action_filter.get_filter_by_component(FILTER_COMPONENT_ARCH)) == 0
    assert len(action_filter.get_filter_by_component(FILTER_COMPONENT_INST)) == 1


def test_check_build_filters():
    """Test checking build filters against a context"""
    action_filter = EESSIBotActionFilter("arch:x86_64 inst:AWS repo:eessi-2023.06")

    # Matching context
    matching_context = {
        FILTER_COMPONENT_ARCH: "x86_64",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2023.06"
    }
    assert action_filter.check_build_filters(matching_context) is True

    # Non-matching context
    non_matching_context = {
        FILTER_COMPONENT_ARCH: "aarch64",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2023.06"
    }
    assert action_filter.check_build_filters(non_matching_context) is False


def test_check_build_filters_multi_cc_accel_with_on():
    """Tests for build commands with 'on:' (without accel) and 'for:' (with accel using
    multiple values) and contexts with and without an accelerator."""
    from tools.commands import EESSIBotCommand

    bot_command = EESSIBotCommand("build inst:AWS repo:eessi-2025.06 on:arch=neoverse_v1 for:accel=cc70+cc90")
    # there should be no accelerator component in the filter because build command has 'on:'
    action_filter = bot_command.action_filters

    # Context with an accelerator should fail because filter has no 'accelerator' component
    non_matching_context = {
        FILTER_COMPONENT_ARCH: "neoverse_v1",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2025.06",
        FILTER_COMPONENT_ACCEL: "cc70"
    }
    assert action_filter.check_build_filters(non_matching_context) is False

    # Context without accelerator should succeed (cross-compilation case)
    matching_context = {
        FILTER_COMPONENT_ARCH: "neoverse_v1",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2025.06"
    }
    assert action_filter.check_build_filters(matching_context) is True


def test_check_build_filters_multi_cc_accel_without_on():
    """Tests for build commands without 'on:' (arch and accel taken from 'for:')
    and 'for:' (with accel part using multiple values) and contexts with and
    without an accelerator."""
    from tools.commands import EESSIBotCommand

    bot_command = EESSIBotCommand("build inst:AWS repo:eessi-2025.06 for:arch=neoverse_v1,accel=cc70+cc90")
    # there should be an accelerator component in the filter because build command has no 'on:'
    action_filter = bot_command.action_filters

    # Context with an accelerator that is only one of the listed values
    non_matching_context = {
        FILTER_COMPONENT_ARCH: "neoverse_v1",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2025.06",
        FILTER_COMPONENT_ACCEL: "cc70"
    }
    assert action_filter.check_build_filters(non_matching_context) is False

    # Context without an accelerator should fail too because build command indirectly specifies it and without 'on:'
    # we don't do cross-compilation
    non_matching_context = {
        FILTER_COMPONENT_ARCH: "neoverse_v1",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2025.06"
    }
    assert action_filter.check_build_filters(non_matching_context) is False


@pytest.mark.parametrize("component,filter_value,context_value", [
    (FILTER_COMPONENT_INST, "aws", "aws-south"),
    (FILTER_COMPONENT_ARCH, "cascade", "x86_64/intel/cascadelake"),
    (FILTER_COMPONENT_ARCH, "x86", "x86_64/intel/cascadelake"),
    (FILTER_COMPONENT_ACCEL, "cc70", "nvidia/cc70"),
    (FILTER_COMPONENT_REPO, "eessi", "eessi-2023.06"),
    (FILTER_COMPONENT_REPO, "2025", "eessi-2025.06"),
])
def test_partial_value_does_not_match(component, filter_value, context_value):
    """Filter values must match the context value exactly for every action
    filter component; a filter value that is only part of the context value
    does not match"""
    af = EESSIBotActionFilter(f"{component}:{filter_value}")
    context = {component: context_value}
    assert af.check_filters(context, [component]) is False

    # sanity check: identical values do match
    af = EESSIBotActionFilter(f"{component}:{filter_value}")
    context = {component: filter_value}
    assert af.check_filters(context, [component]) is True


@pytest.mark.parametrize("component,value1,value2", [
    (FILTER_COMPONENT_ARCH, 'x86_64/intel/cascadelake', 'x86_64/amd/zen4'),
    (FILTER_COMPONENT_INST, 'AWS', 'AZURE'),
    (FILTER_COMPONENT_ACCEL, 'nvidia/cc80', 'amd/gfx90a'),
    (FILTER_COMPONENT_REPO, 'eessi-2023.06', 'eessi-2025.06'),
])
def test_duplicate_action_filter_component_rejected(component, value1, value2):
    """Specifying multiple values for the same action filter component requires
    OR matching, which is not supported and hence rejected"""
    filter_string = f"{component}:{value1} {component}:{value2}"
    with pytest.raises(Exception) as err:
        EESSIBotActionFilter(filter_string)
    assert err.type == EESSIBotActionFilterError
    expected_msg = DUPLICATE_FILTER_COMPONENT.format(component=component, value=value2)
    assert str(err.value) == expected_msg


def test_duplicate_non_action_filter_component_allowed():
    """Non-action filter components are exempt from the duplicate component
    rejection, since multiple values are legitimate for those"""
    af = EESSIBotActionFilter("")
    af.add_filter(FILTER_COMPONENT_EXPORT, 'DEBUG=true')
    af.add_filter(FILTER_COMPONENT_EXPORT, 'VERBOSE=1')
    assert len(af.get_filter_by_component(FILTER_COMPONENT_EXPORT)) == 2


def test_context_accelerator_requires_accel_filter():
    """If the context defines an accelerator, an accelerator filter must be
    provided; this prevents CPU-only builds on GPU nodes unless explicitly
    intended"""
    action_filter = EESSIBotActionFilter("arch:x86_64 inst:AWS repo:eessi-2023.06")
    context = {
        FILTER_COMPONENT_ARCH: "x86_64",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2023.06",
        FILTER_COMPONENT_ACCEL: "nvidia/cc80"
    }
    assert action_filter.check_build_filters(context) is False

    # providing an accelerator filter resolves the problem
    action_filter = EESSIBotActionFilter("arch:x86_64 inst:AWS repo:eessi-2023.06 accel:nvidia/cc80")
    assert action_filter.check_build_filters(context) is True


def test_check_build_filters_multi_cc_accel_no_match():
    """An accelerator filter listing multiple CUDA compute capabilities only
    matches if the accelerator in the context is one of the listed values"""
    action_filter = EESSIBotActionFilter(
        "arch:aarch64/neoverse_v1 inst:AWS repo:eessi-2023.06 accel:nvidia/cc70+nvidia/cc80+nvidia/cc90"
    )
    context = {
        FILTER_COMPONENT_ARCH: "linux/aarch64/neoverse_v1",
        FILTER_COMPONENT_INST: "AWS",
        FILTER_COMPONENT_REPO: "eessi-2023.06",
        FILTER_COMPONENT_ACCEL: "nvidia/cc100"
    }
    assert action_filter.check_build_filters(context) is False


def test_to_string():
    """Test converting filters to string"""
    filter_str = "arch:x86_64 inst:AWS repo:eessi-2023.06"
    action_filter = EESSIBotActionFilter(filter_str)
    # The to_string method returns the expanded component names
    expected_str = "architecture:x86_64 instance:AWS repository:eessi-2023.06"
    assert action_filter.to_string() == expected_str


def test_clear_all():
    """Test clearing all filters"""
    action_filter = EESSIBotActionFilter("arch:x86_64 inst:AWS")
    action_filter.clear_all()
    assert len(action_filter.action_filters) == 0


def test_architecture_filter_normalization():
    """Test that architecture filters are not normalized (e.g, replacing all - with /)"""
    action_filter = EESSIBotActionFilter("arch:x86_64-intel-haswell")
    assert action_filter.get_filter_by_component(FILTER_COMPONENT_ARCH) == ['x86_64-intel-haswell']

    # Test matching with normalized value - only check architecture component
    context = {
        FILTER_COMPONENT_ARCH: "x86_64/intel/haswell"
    }
    assert action_filter.check_filters(context, [FILTER_COMPONENT_ARCH]) is False


def test_job_env_vars_alias_resolves_to_exportvariable():
    af = EESSIBotActionFilter("job_env_vars:SKIP_TESTS=yes")
    expected = "exportvariable:SKIP_TESTS=yes"
    actual = af.to_string()
    assert expected == actual


def test_job_env_vars_alias_retrieved_via_export_component():
    from tools.filter import FILTER_COMPONENT_EXPORT
    af = EESSIBotActionFilter("job_env_vars:SKIP_TESTS=yes")
    actual = af.get_filter_by_component(FILTER_COMPONENT_EXPORT)
    assert actual == ["SKIP_TESTS=yes"]


def test_job_prefix_matches_jobid_not_job_env_vars():
    from tools.filter import FILTER_COMPONENT_JOBID
    from tools.filter import FILTER_COMPONENT_EXPORT
    af = EESSIBotActionFilter("job:123")
    actual = af.get_filter_by_component(FILTER_COMPONENT_JOBID)
    assert actual == ["123"]
    # Ensure 'job:' did not accidentally resolve to the exportvariable component
    actual_export = af.get_filter_by_component(FILTER_COMPONENT_EXPORT)
    assert actual_export == []


def test_submit_args_component():
    from tools.filter import FILTER_COMPONENT_SUBMIT_ARGS
    af = EESSIBotActionFilter("submit_args:--time=01:00:00")
    actual = af.get_filter_by_component(FILTER_COMPONENT_SUBMIT_ARGS)
    assert actual == ["--time=01:00:00"]


def test_exportvariable_with_colon_in_value():
    from tools.filter import FILTER_COMPONENT_EXPORT
    af = EESSIBotActionFilter("exportvariable:PATH=/usr/bin:/bin")
    actual = af.get_filter_by_component(FILTER_COMPONENT_EXPORT)
    assert actual == ["PATH=/usr/bin:/bin"]


def test_check_filters_skips_submit_args():
    af = EESSIBotActionFilter("arch:amd/zen2 submit_args:--time=01:00:00")
    assert af.check_filters({"architecture": "amd/zen2"}, [FILTER_COMPONENT_ARCH])


def test_check_filters_skips_job_env_vars():
    af = EESSIBotActionFilter("arch:amd/zen2 job_env_vars:SKIP_TESTS=yes")
    assert af.check_filters({"architecture": "amd/zen2"}, [FILTER_COMPONENT_ARCH])


def test_multiple_submit_args():
    from tools.filter import FILTER_COMPONENT_SUBMIT_ARGS
    af = EESSIBotActionFilter("submit_args:--time=01:00:00 submit_args:--partition=gpu")
    actual = af.get_filter_by_component(FILTER_COMPONENT_SUBMIT_ARGS)
    assert actual == ["--time=01:00:00", "--partition=gpu"]


def test_multiple_job_env_vars():
    from tools.filter import FILTER_COMPONENT_EXPORT
    af = EESSIBotActionFilter("job_env_vars:SKIP_TESTS=yes job_env_vars:DEBUG=true")
    actual = af.get_filter_by_component(FILTER_COMPONENT_EXPORT)
    assert actual == ["SKIP_TESTS=yes", "DEBUG=true"]


def test_multiple_jobids():
    from tools.filter import FILTER_COMPONENT_JOBID
    af = EESSIBotActionFilter("jobid:123 jobid:456")
    actual = af.get_filter_by_component(FILTER_COMPONENT_JOBID)
    assert actual == ["123", "456"]
