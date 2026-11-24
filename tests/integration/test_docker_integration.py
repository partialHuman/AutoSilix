"""Integration tests for real Docker daemon interaction and image verification.

These tests are explicitly gated and SKIPPED by default.
To execute live Docker tests, set AUTOSILIX_RUN_DOCKER_TESTS=1 in your environment:
    PowerShell:
        $env:AUTOSILIX_RUN_DOCKER_TESTS="1"; pytest -v tests/integration/test_docker_integration.py
    Bash / POSIX:
        AUTOSILIX_RUN_DOCKER_TESTS=1 pytest -v tests/integration/test_docker_integration.py

These tests do NOT pull or replace images, preserving all host and container state.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from autosilix.docker import get_docker_test_skip_reason
from autosilix.docker.client import DockerClient
from autosilix.exceptions import DockerImageNotFoundError

skip_reason = get_docker_test_skip_reason()
requires_docker = pytest.mark.skipif(skip_reason is not None, reason=skip_reason or "")


@pytest.mark.docker
@requires_docker
def test_real_docker_daemon_ping() -> None:
    """Verify live connectivity and version discovery against a running Docker daemon."""
    client = DockerClient()
    status = client.check_daemon_available(timeout_seconds=5.0)
    assert status.is_available is True
    assert status.server_version is not None
    assert len(status.server_version.strip()) > 0


@pytest.mark.docker
@requires_docker
def test_real_docker_image_inspect() -> None:
    """Verify live image inspect against the pinned ORFS image if present locally."""
    pinned_id = "sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347"
    client = DockerClient(expected_image_id=pinned_id)
    try:
        info = client.verify_image_identity(image_name_or_id="openroad/orfs:latest")
        assert info.image_id.startswith("sha256:6810dbf0")
    except DockerImageNotFoundError:
        pytest.skip(
            "Pinned ORFS image 'openroad/orfs:latest' is not present in local Docker cache"
        )


@pytest.mark.docker
@requires_docker
def test_real_docker_container_echo(tmp_path: Path) -> None:
    """Verify executing a basic non-destructive command if an image is locally available."""
    client = DockerClient(host_workspace_root=tmp_path)
    # Check if openroad/orfs:latest or alpine exists
    test_image = None
    for candidate in ["openroad/orfs:latest", "alpine:latest", "busybox:latest"]:
        try:
            client.verify_image_identity(image_name_or_id=candidate, expected_image_id=None)
            test_image = candidate
            break
        except Exception:
            continue

    if not test_image:
        pytest.skip("No test image (openroad/orfs:latest, alpine, or busybox) available locally")

    res = client.run_container(
        image=test_image,
        command=["echo", "AUTOSILIX_DOCKER_LIVE_OK"],
        stage_name="live_test",
        host_workspace_root=tmp_path,
        timeout_seconds=30.0,
    )
    assert res.exit_code == 0
    assert res.classification == "SUCCESS"
    assert "AUTOSILIX_DOCKER_LIVE_OK" in res.stdout
