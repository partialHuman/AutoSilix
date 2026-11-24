"""Unit tests for PathTranslator and Docker mount security boundaries."""

from pathlib import Path

import pytest

from autosilix.docker.path import PathTranslator
from autosilix.exceptions import DockerSecurityError


@pytest.fixture
def workspace_dir(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "build" / "runs" / "run_01").mkdir(parents=True)
    (ws / "rtl").mkdir()
    (ws / "rtl" / "gcd.v").write_text("// gcd RTL module")
    (ws / "build" / "runs" / "run_01" / "config.mk").write_text("# config")
    return ws


def test_windows_to_container_path(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    host_file = workspace_dir / "build" / "runs" / "run_01" / "config.mk"
    container_path = translator.to_container_path(host_file)
    assert container_path == "/workspace/build/runs/run_01/config.mk"


def test_forward_slash_normalization(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    # Even if constructed with backslashes on Windows, output must be forward slashes
    host_file_str = str(workspace_dir / "rtl" / "gcd.v")
    container_path = translator.to_container_path(host_file_str)
    assert "\\" not in container_path
    assert container_path == "/workspace/rtl/gcd.v"


def test_workspace_root_mapping(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    assert translator.to_container_path(workspace_dir) == "/workspace"
    assert translator.to_host_path("/workspace") == workspace_dir


def test_container_to_host_path(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    host_path = translator.to_host_path("/workspace/build/runs/run_01/config.mk")
    expected = (workspace_dir / "build" / "runs" / "run_01" / "config.mk").resolve()
    assert host_path == expected


def test_relative_container_to_host_path(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    host_path = translator.to_host_path("rtl/gcd.v")
    expected = (workspace_dir / "rtl" / "gcd.v").resolve()
    assert host_path == expected


def test_wsl_to_container_path(workspace_dir: Path) -> None:
    # On Windows, drive letter resolution for WSL /mnt/c/...
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    # Convert workspace_dir to WSL-like path if on a drive letter
    drive = workspace_dir.drive.rstrip(":").lower()
    if drive:
        path_without_drive = workspace_dir.as_posix().split(":", 1)[1]
        wsl_path = f"/mnt/{drive}{path_without_drive}/rtl/gcd.v"
        container_path = translator.to_container_path(wsl_path)
        assert container_path == "/workspace/rtl/gcd.v"


def test_path_traversal_rejection_host(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    escape_path = workspace_dir / ".." / "outside.txt"
    with pytest.raises(DockerSecurityError, match="outside host workspace root"):
        translator.to_container_path(escape_path)


def test_path_traversal_rejection_container(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    with pytest.raises(DockerSecurityError, match="escapes host workspace root"):
        translator.to_host_path("/workspace/../../etc/passwd")


def test_forbidden_system_mount_root() -> None:
    with pytest.raises(DockerSecurityError, match="Mounting (root directory|filesystem root)"):
        PathTranslator(host_workspace_root="C:\\")


def test_forbidden_system_mount_windows() -> None:
    with pytest.raises(DockerSecurityError, match="Mounting sensitive system directory"):
        PathTranslator(host_workspace_root="C:\\Windows")

    with pytest.raises(DockerSecurityError, match="Mounting sensitive system directory"):
        PathTranslator(host_workspace_root="C:\\Program Files")


def test_forbidden_system_mount_unix() -> None:
    with pytest.raises(DockerSecurityError, match="Mounting sensitive system directory"):
        PathTranslator(host_workspace_root="/etc")

    with pytest.raises(DockerSecurityError, match="Mounting (filesystem root|sensitive system directory)"):
        PathTranslator(host_workspace_root="/")


def test_docker_socket_rejection(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir)

    with pytest.raises(DockerSecurityError, match="Docker socket or pipe"):
        translator.validate_mount_safety("/var/run/docker.sock")

    with pytest.raises(DockerSecurityError, match="Docker socket or pipe"):
        translator.validate_mount_safety("//./pipe/dockerDesktopLinuxEngine")

    with pytest.raises(DockerSecurityError, match="Docker socket or pipe"):
        translator.validate_mount_safety("//./pipe/docker_engine")


def test_extra_mounts_translation(workspace_dir: Path, tmp_path: Path) -> None:
    pdk_dir = tmp_path / "pdk"
    pdk_dir.mkdir()
    (pdk_dir / "sky130hd.tlef").write_text("LEF")

    translator = PathTranslator(
        host_workspace_root=workspace_dir,
        container_workspace_root="/workspace",
        extra_mounts={pdk_dir: "/pdk"},
    )

    # In extra mount
    c_path = translator.to_container_path(pdk_dir / "sky130hd.tlef")
    assert c_path == "/pdk/sky130hd.tlef"

    # Reverse extra mount
    h_path = translator.to_host_path("/pdk/sky130hd.tlef")
    assert h_path == (pdk_dir / "sky130hd.tlef").resolve()

    # Traversal in extra mount
    with pytest.raises(DockerSecurityError, match="escapes extra mount"):
        translator.to_host_path("/pdk/../../sensitive.txt")


def test_extra_mount_forbidden_rejection(workspace_dir: Path) -> None:
    with pytest.raises(DockerSecurityError, match="Mounting sensitive system directory"):
        PathTranslator(
            host_workspace_root=workspace_dir,
            extra_mounts={"C:\\Windows": "/windows"},
        )


def test_unmapped_container_path_rejection(workspace_dir: Path) -> None:
    translator = PathTranslator(host_workspace_root=workspace_dir, container_workspace_root="/workspace")
    with pytest.raises(DockerSecurityError, match="is not mapped to any host volume mount"):
        translator.to_host_path("/usr/bin/make")
