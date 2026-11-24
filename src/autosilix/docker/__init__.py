"""Docker containerization and physical design execution layer for AutoSilix."""

from autosilix.docker.client import (
    ContainerExecutionResult,
    DaemonStatus,
    DockerClient,
    DockerIdentityInfo,
    classify_exit_code,
)
from autosilix.docker.path import PathTranslator
from autosilix.exceptions import (
    DockerContainerError,
    DockerDaemonUnreachableError,
    DockerError,
    DockerImageMismatchError,
    DockerImageNotFoundError,
    DockerOOMError,
    DockerRepoDigestMismatchError,
    DockerSecurityError,
    DockerTimeoutError,
)

__all__ = [
    "PathTranslator",
    "DockerClient",
    "DaemonStatus",
    "DockerIdentityInfo",
    "ContainerExecutionResult",
    "classify_exit_code",
    "DockerError",
    "DockerSecurityError",
    "DockerDaemonUnreachableError",
    "DockerImageNotFoundError",
    "DockerImageMismatchError",
    "DockerRepoDigestMismatchError",
    "DockerTimeoutError",
    "DockerOOMError",
    "DockerContainerError",
]
