"""Unit tests for DockerClient, image identity verification, and container lifecycle."""

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from autosilix.config import DockerConfig
from autosilix.docker.client import (
    DockerClient,
    classify_exit_code,
)
from autosilix.exceptions import (
    DockerContainerError,
    DockerDaemonUnreachableError,
    DockerImageMismatchError,
    DockerImageNotFoundError,
    DockerOOMError,
    DockerRepoDigestMismatchError,
    DockerTimeoutError,
)

SAMPLE_PINNED_IMAGE_ID = "sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"
SAMPLE_REPO_DIGEST = "openroad/orfs@sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"


@pytest.fixture
def workspace_dir(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    return ws


# ---------------------------------------------------------------------------
# Daemon Connectivity Tests
# ---------------------------------------------------------------------------


def test_daemon_available_mocked_success() -> None:
    client = DockerClient()
    mock_res = MagicMock(returncode=0, stdout="27.0.3\n", stderr="")
    with patch("subprocess.run", return_value=mock_res):
        status = client.check_daemon_available()
        assert status.is_available is True
        assert status.server_version == "27.0.3"
        assert status.error_message is None


def test_daemon_unreachable_mocked_failure() -> None:
    client = DockerClient()
    mock_res = MagicMock(returncode=1, stdout="", stderr="error during connect")
    with patch("subprocess.run", return_value=mock_res):
        status = client.check_daemon_available()
        assert status.is_available is False
        assert status.server_version is None
        assert "FATAL DOCKER-001" in status.error_message
        assert "Docker Desktop" in status.error_message


def test_daemon_timeout_mocked() -> None:
    client = DockerClient()
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="docker info", timeout=3.0)):
        status = client.check_daemon_available()
        assert status.is_available is False
        assert "timed out after 3.0s" in status.error_message


def test_daemon_cli_not_found() -> None:
    client = DockerClient()
    with patch("subprocess.run", side_effect=FileNotFoundError):
        status = client.check_daemon_available()
        assert status.is_available is False
        assert "was not found on system PATH" in status.error_message


# ---------------------------------------------------------------------------
# Image Identity & Digest Verification Tests
# ---------------------------------------------------------------------------


def test_image_identity_verified_mocked() -> None:
    client = DockerClient(
        image="openroad/orfs:latest",
        expected_image_id=SAMPLE_PINNED_IMAGE_ID,
        expected_repo_digest=SAMPLE_REPO_DIGEST,
    )
    inspect_data = [
        {
            "Id": SAMPLE_PINNED_IMAGE_ID,
            "RepoDigests": [SAMPLE_REPO_DIGEST],
            "RepoTags": ["openroad/orfs:latest"],
            "Created": "2024-05-18T10:00:00Z",
            "Size": 1024000,
        }
    ]
    mock_res = MagicMock(returncode=0, stdout=json.dumps(inspect_data), stderr="")
    with patch("subprocess.run", return_value=mock_res):
        info = client.verify_image_identity()
        assert info.image_id == SAMPLE_PINNED_IMAGE_ID
        assert info.is_repo_digest_verified is True
        assert info.repo_digests == [SAMPLE_REPO_DIGEST]
        assert info.size_bytes == 1024000


def test_image_id_mismatch_raises_error() -> None:
    client = DockerClient(
        image="openroad/orfs:latest",
        expected_image_id=SAMPLE_PINNED_IMAGE_ID,
    )
    wrong_id = "sha256:1111111111111111111111111111111111111111111111111111111111111111"
    inspect_data = [{"Id": wrong_id, "RepoDigests": []}]
    mock_res = MagicMock(returncode=0, stdout=json.dumps(inspect_data), stderr="")
    with patch("subprocess.run", return_value=mock_res):
        with pytest.raises(DockerImageMismatchError, match="Docker Image ID mismatch"):
            client.verify_image_identity()


def test_missing_repo_digest_records_unverified() -> None:
    client = DockerClient(
        image="openroad/orfs:latest",
        expected_image_id=SAMPLE_PINNED_IMAGE_ID,
        expected_repo_digest=None,  # No expected repo digest
    )
    # Inspect returns matching Id but empty RepoDigests (e.g. locally built or cache)
    inspect_data = [{"Id": SAMPLE_PINNED_IMAGE_ID, "RepoDigests": []}]
    mock_res = MagicMock(returncode=0, stdout=json.dumps(inspect_data), stderr="")
    with patch("subprocess.run", return_value=mock_res):
        info = client.verify_image_identity()
        assert info.image_id == SAMPLE_PINNED_IMAGE_ID
        assert info.is_repo_digest_verified is False
        assert info.repo_digest_status == "UNVERIFIED"


def test_repo_digest_present_without_expected_digest_remains_unverified() -> None:
    """Remediation F-01: unverified registry provenance must not be reported as verified."""
    client = DockerClient(
        image="openroad/orfs:latest",
        expected_image_id=SAMPLE_PINNED_IMAGE_ID,
        expected_repo_digest=None,  # Caller did not provide expected pin
    )
    # Inspect returns non-empty RepoDigests from local cache
    inspect_data = [{"Id": SAMPLE_PINNED_IMAGE_ID, "RepoDigests": [SAMPLE_REPO_DIGEST]}]
    mock_res = MagicMock(returncode=0, stdout=json.dumps(inspect_data), stderr="")
    with patch("subprocess.run", return_value=mock_res):
        info = client.verify_image_identity()
        assert info.image_id == SAMPLE_PINNED_IMAGE_ID
        assert info.is_repo_digest_verified is False
        assert info.repo_digest_status == "UNVERIFIED"


def test_repo_digest_mismatch_raises_error() -> None:
    client = DockerClient(
        image="openroad/orfs:latest",
        expected_image_id=SAMPLE_PINNED_IMAGE_ID,
        expected_repo_digest="openroad/orfs@sha256:differentdigest999",
    )
    inspect_data = [{"Id": SAMPLE_PINNED_IMAGE_ID, "RepoDigests": [SAMPLE_REPO_DIGEST]}]
    mock_res = MagicMock(returncode=0, stdout=json.dumps(inspect_data), stderr="")
    with patch("subprocess.run", return_value=mock_res):
        with pytest.raises(DockerRepoDigestMismatchError, match="Docker RepoDigest mismatch"):
            client.verify_image_identity()


def test_image_not_found_raises_error() -> None:
    client = DockerClient(image="nonexistent:tag")
    mock_res = MagicMock(returncode=1, stdout="", stderr="Error: No such image")
    with patch("subprocess.run", return_value=mock_res):
        with pytest.raises(DockerImageNotFoundError, match="could not be inspected"):
            client.verify_image_identity()


def test_verify_image_daemon_unreachable() -> None:
    client = DockerClient()
    with patch("subprocess.run", side_effect=OSError("Pipe broken")):
        with pytest.raises(DockerDaemonUnreachableError, match="Failed to execute docker inspect"):
            client.verify_image_identity()


# ---------------------------------------------------------------------------
# Exit Code Classification & Taxonomy Tests
# ---------------------------------------------------------------------------


def test_exit_code_classifications() -> None:
    assert classify_exit_code(0) == "SUCCESS"
    assert classify_exit_code(125) == "DOCKER_CONTAINER_ERROR"
    assert classify_exit_code(126) == "COMMAND_INVOKE_ERROR"
    assert classify_exit_code(127) == "COMMAND_NOT_FOUND"
    assert classify_exit_code(137, oom_killed=True) == "OUT_OF_MEMORY"
    assert classify_exit_code(137, oom_killed=False, timed_out=False) == "SIGKILL_TERMINATION"
    assert classify_exit_code(137, timed_out=True) == "TIMEOUT"
    assert classify_exit_code(143, timed_out=False) == "SIGTERM_TERMINATION"
    assert classify_exit_code(143, timed_out=True) == "TIMEOUT"
    assert classify_exit_code(1) == "TOOL_ERROR"
    assert classify_exit_code(2) == "TOOL_ERROR"



# ---------------------------------------------------------------------------
# Container Lifecycle & Execution Tests
# ---------------------------------------------------------------------------


def test_container_run_success_mocked(workspace_dir: Path) -> None:
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout.readline.side_effect = ["Synthesis in progress...\n", "Synthesis complete.\n", ""]
    mock_proc.wait.return_value = 0

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 0, "OOMKilled": False}):
            with patch.object(client, "_remove_container"):
                result = client.run_container(
                    command=["make", "synth"],
                    stage_name="synth",
                )
                assert result.exit_code == 0
                assert result.classification == "SUCCESS"
                assert "Synthesis complete." in result.stdout
                assert result.oom_killed is False
                assert result.timed_out is False


def test_container_run_oom_137_classification(workspace_dir: Path) -> None:
    """Remediation F-02: OOM requires affirmative evidence OOMKilled == True."""
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 137
    mock_proc.stdout.readline.side_effect = ["Starting routing...\n", ""]
    mock_proc.wait.return_value = 137

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 137, "OOMKilled": True}):
            with patch.object(client, "_remove_container"):
                with pytest.raises(DockerOOMError, match="killed by Out of Memory"):
                    client.run_container(
                        command=["make", "route"],
                        stage_name="route",
                    )


def test_container_run_exit_137_without_oom_evidence_raises_container_error(workspace_dir: Path) -> None:
    """Remediation F-02: unexplained exit 137 (OOMKilled=False) is treated as ambiguous termination."""
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 137
    mock_proc.stdout.readline.side_effect = ["Starting floorplan...\n", ""]
    mock_proc.wait.return_value = 137

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 137, "OOMKilled": False}):
            with patch.object(client, "_remove_container"):
                with pytest.raises(DockerContainerError, match="terminated unexpectedly with exit code 137 \\(SIGKILL\\)"):
                    client.run_container(
                        command=["make", "floorplan"],
                        stage_name="floorplan",
                    )


def test_container_run_exit_143_external_term_raises_container_error(workspace_dir: Path) -> None:
    """Remediation F-02: exit 143 without AutoSilix timeout is treated as external SIGTERM."""
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 143
    mock_proc.stdout.readline.side_effect = ["Starting placement...\n", ""]
    mock_proc.wait.return_value = 143

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 143, "OOMKilled": False}):
            with patch.object(client, "_remove_container"):
                with pytest.raises(DockerContainerError, match="terminated unexpectedly with exit code 143 \\(SIGTERM\\)"):
                    client.run_container(
                        command=["make", "place"],
                        stage_name="place",
                    )


def test_container_run_preserves_container_state_and_exit_code(workspace_dir: Path) -> None:
    """Remediation F-02: check_exit_code=False preserves original state evidence."""
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 137
    mock_proc.stdout.readline.side_effect = ["Process killed\n", ""]
    mock_proc.wait.return_value = 137

    mock_state = {"ExitCode": 137, "OOMKilled": False, "Status": "exited", "Error": ""}
    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value=mock_state):
            with patch.object(client, "_remove_container"):
                result = client.run_container(
                    command=["make", "place"],
                    stage_name="place",
                    check_exit_code=False,
                )
                assert result.exit_code == 137
                assert result.classification == "SIGKILL_TERMINATION"
                assert result.oom_killed is False
                assert result.container_state == mock_state


def test_container_run_tool_error(workspace_dir: Path) -> None:
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.stdout.readline.side_effect = ["Error: syntax error at line 42\n", ""]
    mock_proc.wait.return_value = 1

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 1, "OOMKilled": False}):
            with patch.object(client, "_remove_container"):
                with pytest.raises(DockerContainerError, match="failed with exit code 1"):
                    client.run_container(
                        command=["make", "synth"],
                        stage_name="synth",
                    )


def test_container_run_timeout_graceful_stop_and_kill(workspace_dir: Path) -> None:
    client = DockerClient(host_workspace_root=workspace_dir)

    mock_proc = MagicMock()
    mock_proc.stdout.readline.side_effect = ["Running long optimization...\n", ""]
    mock_proc.wait.side_effect = subprocess.TimeoutExpired(cmd="docker run", timeout=1.0)

    with patch("subprocess.Popen", return_value=mock_proc):
        with patch.object(client, "stop_container", return_value=True) as mock_stop:
            with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 143, "OOMKilled": False}):
                with patch.object(client, "_remove_container"):
                    with pytest.raises(DockerTimeoutError, match="timed out after 1.0 seconds"):
                        client.run_container(
                            command=["make", "place"],
                            stage_name="place",
                            timeout_seconds=1.0,
                        )
                    assert mock_stop.called


def test_container_name_uniqueness(workspace_dir: Path) -> None:
    client = DockerClient(host_workspace_root=workspace_dir)
    names = []

    def mock_popen(cmd, *args, **kwargs):
        name_idx = cmd.index("--name") + 1
        names.append(cmd[name_idx])
        mock_p = MagicMock()
        mock_p.returncode = 0
        mock_p.stdout.readline.side_effect = [""]
        mock_p.wait.return_value = 0
        return mock_p

    with patch("subprocess.Popen", side_effect=mock_popen):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 0}):
            with patch.object(client, "_remove_container"):
                client.run_container(command=["true"], stage_name="s1")
                client.run_container(command=["true"], stage_name="s2")

    assert len(names) == 2
    assert names[0] != names[1]
    assert names[0].startswith("autosilix_s1_")
    assert names[1].startswith("autosilix_s2_")


def test_from_config(workspace_dir: Path) -> None:
    d_cfg = DockerConfig(
        image="custom/orfs:v1",
        image_digest="sha256:customdigest1234567890abcdef",
        container_workspace="/test_ws",
        extra_volumes={"C:\\extra": "/extra"},
        environment={"VAR": "val"},
    )
    client = DockerClient.from_config(d_cfg, host_workspace_root=workspace_dir)
    assert client.image == "custom/orfs:v1"
    assert client.expected_image_id == "sha256:customdigest1234567890abcdef"
    assert client.container_workspace == "/test_ws"
    assert client.host_workspace_root == workspace_dir.resolve()
    assert client.environment == {"VAR": "val"}


def test_sanitize_stage_name() -> None:
    """Remediation F-07: ensure stage names are sanitized for Docker container names."""
    from autosilix.docker import sanitize_stage_name

    assert sanitize_stage_name("synth") == "synth"
    assert sanitize_stage_name("stage/synth:1.0") == "stage_synth_1.0"
    assert sanitize_stage_name("my stage name") == "my_stage_name"
    assert sanitize_stage_name("--stage..name--") == "stage..name"
    assert sanitize_stage_name("") == "stage"
    assert sanitize_stage_name("---") == "stage"


def test_run_container_sanitizes_container_name(workspace_dir: Path) -> None:
    """Remediation F-07: complex stage names produce valid Docker container names."""
    client = DockerClient(host_workspace_root=workspace_dir)
    recorded_name = []

    def mock_popen(cmd, *args, **kwargs):
        name_idx = cmd.index("--name") + 1
        recorded_name.append(cmd[name_idx])
        mock_p = MagicMock()
        mock_p.returncode = 0
        mock_p.stdout.readline.side_effect = [""]
        mock_p.wait.return_value = 0
        return mock_p

    with patch("subprocess.Popen", side_effect=mock_popen):
        with patch.object(client, "_inspect_container_state", return_value={"ExitCode": 0}):
            with patch.object(client, "_remove_container"):
                client.run_container(command=["true"], stage_name="stage/synth:1.0")

    assert len(recorded_name) == 1
    assert "/" not in recorded_name[0]
    assert ":" not in recorded_name[0]
    assert recorded_name[0].startswith("autosilix_stage_synth_1.0_")

