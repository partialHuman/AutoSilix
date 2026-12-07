"""Unit tests for Docker integration test gating logic (F-03 remediation)."""

import os
from unittest.mock import MagicMock, patch

from autosilix.docker import (
    ENV_DOCKER_TESTS_OPT_IN,
    get_docker_test_skip_reason,
    is_docker_tests_opted_in,
)
from autosilix.docker.client import DaemonStatus


def test_default_execution_is_not_opted_in() -> None:
    """Verifies that without the environment variable, opt-in returns False."""
    with patch.dict(os.environ, {}, clear=True):
        assert not is_docker_tests_opted_in()
        reason = get_docker_test_skip_reason()
        assert reason is not None
        assert "skipped by default" in reason
        assert f"{ENV_DOCKER_TESTS_OPT_IN}=1" in reason


def test_explicit_opt_in_with_online_daemon() -> None:
    """Verifies that opt-in with online daemon returns None (proceed with tests)."""
    with patch.dict(os.environ, {ENV_DOCKER_TESTS_OPT_IN: "1"}):
        assert is_docker_tests_opted_in()
        mock_status = DaemonStatus(is_available=True, server_version="27.0.3")
        with patch("autosilix.docker.client.DockerClient.check_daemon_available", return_value=mock_status):
            reason = get_docker_test_skip_reason()
            assert reason is None


def test_explicit_opt_in_with_offline_daemon() -> None:
    """Verifies that explicit opt-in with offline daemon produces clear diagnostic skip reason."""
    with patch.dict(os.environ, {ENV_DOCKER_TESTS_OPT_IN: "1"}):
        assert is_docker_tests_opted_in()
        mock_status = DaemonStatus(is_available=False, error_message="daemon down")
        with patch("autosilix.docker.client.DockerClient.check_daemon_available", return_value=mock_status):
            reason = get_docker_test_skip_reason()
            assert reason is not None
            assert "Explicit opt-in" in reason
            assert "unreachable or stopped" in reason


def test_daemon_online_alone_does_not_enable_tests() -> None:
    """Verifies requirement 3: daemon availability alone must not enable tests."""
    with patch.dict(os.environ, {ENV_DOCKER_TESTS_OPT_IN: "0"}):
        with patch("autosilix.docker.client.DockerClient.check_daemon_available", return_value=MagicMock(is_available=True)):
            reason = get_docker_test_skip_reason()
            assert reason is not None
            assert "skipped by default" in reason
