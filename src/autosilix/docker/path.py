"""Cross-platform path translation and container mount security for AutoSilix."""

from __future__ import annotations

import platform
import re
from pathlib import Path, PureWindowsPath
from typing import Mapping

from autosilix.exceptions import DockerSecurityError

# Sensitive root/system paths forbidden as host mounts on any host OS
FORBIDDEN_UNIX_PREFIXES: tuple[str, ...] = (
    "/etc",
    "/var",
    "/usr",
    "/root",
    "/bin",
    "/sbin",
    "/sys",
    "/proc",
    "/dev",
    "/boot",
)

FORBIDDEN_WINDOWS_DIR_NAMES: frozenset[str] = frozenset({
    "windows",
    "program files",
    "program files (x86)",
    "system32",
    "winnt",
})

FORBIDDEN_CONTAINER_DESTINATIONS: frozenset[str] = frozenset({
    "/",
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
    "/dev",
    "/proc",
    "/sys",
    "/boot",
    "/root",
})


def _is_docker_socket(path_str: str) -> bool:
    """Check if a path string points to a Docker daemon socket or named pipe."""
    normalized = path_str.replace("\\", "/").lower()
    if "docker.sock" in normalized:
        return True
    if normalized.startswith(("//./pipe/", "\\\\.\\pipe\\")):
        return True
    if "dockerdesktoplinuxengine" in normalized or "docker_engine" in normalized:
        return True
    return False


def _check_raw_path_forbidden(path: str | Path) -> None:
    """Check raw path string against forbidden sockets, unix roots, and system directories."""
    path_str = str(path)
    if _is_docker_socket(path_str):
        raise DockerSecurityError(
            f"Mounting Docker socket or pipe is strictly prohibited: {path}"
        )

    norm_str = path_str.replace("\\", "/").rstrip("/")
    if norm_str == "" or norm_str == "/":
        raise DockerSecurityError("Mounting filesystem root '/' is strictly prohibited")

    lower = norm_str.lower()
    for prefix in FORBIDDEN_UNIX_PREFIXES:
        if lower == prefix or lower.startswith(prefix + "/"):
            raise DockerSecurityError(
                f"Mounting sensitive system directory '{path}' is strictly prohibited"
            )

    # Host-independent check for absolute Windows drive roots and protected system directories
    win_path = PureWindowsPath(path_str)
    if (
        len(win_path.drive) == 2
        and win_path.drive[0].isalpha()
        and win_path.drive[1] == ":"
        and win_path.root == "\\"
    ):
        collapsed: list[str] = []
        for seg in win_path.parts[1:]:
            if seg in ("", "."):
                continue
            if seg == "..":
                if collapsed:
                    collapsed.pop()
            else:
                collapsed.append(seg)
        if not collapsed:
            raise DockerSecurityError(
                f"Mounting root directory '{path}' is strictly prohibited"
            )
        if collapsed[0].lower() in FORBIDDEN_WINDOWS_DIR_NAMES:
            raise DockerSecurityError(
                f"Mounting sensitive system directory '{path}' is strictly prohibited"
            )


def _normalize_host_path(path: str | Path, base_root: Path | None = None) -> Path:
    """Normalize string or Path to a canonical absolute Path, handling WSL paths.

    If path is relative and base_root is provided, resolves relative to base_root.
    WSL /mnt/<drive>/... conversion is only performed on Windows host OS.
    """
    _check_raw_path_forbidden(path)

    if isinstance(path, str):
        # Handle WSL /mnt/<drive>/... conversion to <drive>:/... only on Windows!
        if platform.system() == "Windows":
            m = re.match(r"^/mnt/([a-zA-Z])/(.*)$", path)
            if m:
                drive = m.group(1).upper()
                rest = m.group(2)
                return Path(f"{drive}:/{rest}").resolve()
        p = Path(path)
        if not p.is_absolute() and base_root is not None:
            return (base_root / p).resolve()
        return p.resolve()
    elif isinstance(path, Path):
        if not path.is_absolute() and base_root is not None:
            return (base_root / path).resolve()
        return path.resolve()
    else:
        raise TypeError(f"Expected str or Path, got {type(path).__name__}")


class PathTranslator:
    """Translates paths between host OS (Windows/Linux/WSL) and container filesystem.

    Enforces strict mount boundary security to prevent directory traversal,
    sensitive system root mounting, and Docker socket exposure.
    """

    def __init__(
        self,
        host_workspace_root: str | Path,
        container_workspace_root: str = "/workspace",
        extra_mounts: Mapping[str | Path, str] | None = None,
    ) -> None:
        self.host_root: Path = self._validate_not_forbidden(_normalize_host_path(host_workspace_root))
        self.container_root: str = self._validate_container_destination(container_workspace_root)
        self.extra_mounts: dict[Path, str] = {}
        if extra_mounts:
            for h_path, c_path in extra_mounts.items():
                resolved_h = self._validate_not_forbidden(
                    _normalize_host_path(h_path, base_root=self.host_root)
                )
                normalized_c = self._validate_container_destination(c_path)
                self.extra_mounts[resolved_h] = normalized_c

    @staticmethod
    def _normalize_container_path(container_path: str) -> str:
        """Ensure container path is a clean POSIX absolute path without trailing slash."""
        if not container_path:
            return "/workspace"
        normalized = container_path.replace("\\", "/")
        if not normalized.startswith("/"):
            normalized = "/" + normalized
        # Strip trailing slashes, preserving root "/"
        normalized = normalized.rstrip("/")
        return normalized if normalized else "/"

    @classmethod
    def _validate_container_destination(cls, container_path: str) -> str:
        """Validate and normalize a container-side mount destination.

        Rejects prohibited container system roots and directory traversal.
        """
        normalized = cls._normalize_container_path(container_path)
        lower = normalized.lower().rstrip("/")
        if not lower or lower == "":
            raise DockerSecurityError("Mounting to container root '/' is strictly prohibited")
        if lower in FORBIDDEN_CONTAINER_DESTINATIONS:
            raise DockerSecurityError(
                f"Mounting to container system directory '{normalized}' is strictly prohibited"
            )
        segments = [s for s in normalized.split("/") if s]
        if ".." in segments:
            raise DockerSecurityError(
                f"Container destination path '{container_path}' contains forbidden directory traversal"
            )
        return normalized

    @classmethod
    def _validate_not_forbidden(cls, path: Path) -> Path:
        """Verify that a path is not a sensitive system directory or filesystem root."""
        _check_raw_path_forbidden(path)

        # Check drive root / anchor (e.g. C:\ or /)
        if path == path.parent or len(path.parts) <= 1:
            raise DockerSecurityError(
                f"Mounting root directory '{path}' is strictly prohibited"
            )

        # Check Windows sensitive directories (e.g. C:\Windows, C:\Program Files)
        if len(path.parts) >= 2 and path.parts[1].lower() in FORBIDDEN_WINDOWS_DIR_NAMES:
            raise DockerSecurityError(
                f"Mounting sensitive system directory '{path}' is strictly prohibited"
            )

        return path

    def validate_mount_safety(self, host_path: str | Path) -> Path:
        """Validate that host_path is safe to mount and falls within approved boundaries.

        Returns the resolved canonical host Path.
        Raises DockerSecurityError if the path is forbidden or outside boundaries.
        """
        # 1. Raw string checks (socket, unix roots, empty)
        _check_raw_path_forbidden(host_path)

        # 2. Canonical resolution (resolves relative paths against self.host_root)
        resolved = _normalize_host_path(host_path, base_root=self.host_root)

        # 3. Check forbidden system paths
        self._validate_not_forbidden(resolved)

        # 4. Check containment within host_root or approved extra_mounts
        try:
            resolved.relative_to(self.host_root)
            return resolved
        except ValueError:
            pass

        for extra_host in self.extra_mounts:
            try:
                resolved.relative_to(extra_host)
                return resolved
            except ValueError:
                pass

        raise DockerSecurityError(
            f"Path '{host_path}' (resolved: '{resolved}') is outside host workspace root "
            f"'{self.host_root}' and approved extra mounts."
        )

    def to_container_path(self, host_path: str | Path) -> str:
        """Translate a host path to a POSIX path inside the container.

        Validates mount safety and normalizes all separators to '/'.
        """
        resolved = self.validate_mount_safety(host_path)

        # First try relative to host_root
        try:
            rel = resolved.relative_to(self.host_root)
            if rel == Path("."):
                return self.container_root
            posix_rel = rel.as_posix()
            if self.container_root == "/":
                return f"/{posix_rel}"
            return f"{self.container_root}/{posix_rel}"
        except ValueError:
            pass

        # Try matching extra mounts (longest matching host path first)
        matching = []
        for extra_host, extra_cont in self.extra_mounts.items():
            try:
                rel = resolved.relative_to(extra_host)
                matching.append((extra_host, extra_cont, rel))
            except ValueError:
                continue

        if matching:
            matching.sort(key=lambda item: len(item[0].parts), reverse=True)
            _, container_mount, rel = matching[0]
            if rel == Path("."):
                return container_mount
            posix_rel = rel.as_posix()
            if container_mount == "/":
                return f"/{posix_rel}"
            return f"{container_mount}/{posix_rel}"

        raise DockerSecurityError(
            f"Path '{host_path}' cannot be mapped to any container mount"
        )

    def to_host_path(self, container_path: str) -> Path:
        """Translate a container-relative POSIX path back to a host Path.

        Guards against directory traversal inside container paths.
        """
        if not isinstance(container_path, str):
            raise TypeError(f"Expected str for container_path, got {type(container_path).__name__}")

        c_norm = container_path.replace("\\", "/")

        # Match workspace container root
        is_workspace = False
        rel_str = ""
        if c_norm == self.container_root:
            return self.host_root
        elif c_norm.startswith(self.container_root + "/"):
            is_workspace = True
            rel_str = c_norm[len(self.container_root) + 1:]
        elif not c_norm.startswith("/"):
            # Relative path interpreted relative to workspace
            is_workspace = True
            rel_str = c_norm

        if is_workspace:
            target = (self.host_root / rel_str).resolve()
            try:
                target.relative_to(self.host_root)
            except ValueError:
                raise DockerSecurityError(
                    f"Container path '{container_path}' escapes host workspace root '{self.host_root}'"
                )
            return target

        # Check extra mounts (longest container mount path first)
        sorted_extra = sorted(self.extra_mounts.items(), key=lambda item: len(item[1]), reverse=True)
        for extra_host, extra_cont in sorted_extra:
            if c_norm == extra_cont:
                return extra_host
            elif c_norm.startswith(extra_cont + "/"):
                rel_extra = c_norm[len(extra_cont) + 1:]
                target = (extra_host / rel_extra).resolve()
                try:
                    target.relative_to(extra_host)
                except ValueError:
                    raise DockerSecurityError(
                        f"Container path '{container_path}' escapes extra mount '{extra_host}'"
                    )
                return target

        raise DockerSecurityError(
            f"Container path '{container_path}' is not mapped to any host volume mount"
        )
