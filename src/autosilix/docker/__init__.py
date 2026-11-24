"""Docker containerization and physical design execution layer for AutoSilix."""

from autosilix.docker.client import (
    ENV_DOCKER_TESTS_OPT_IN,
    ContainerExecutionResult,
    DaemonStatus,
    DockerClient,
    DockerIdentityInfo,
    classify_exit_code,
    get_docker_test_skip_reason,
    is_docker_tests_opted_in,
    sanitize_stage_name,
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
    "sanitize_stage_name",
    "ENV_DOCKER_TESTS_OPT_IN",
    "is_docker_tests_opted_in",
    "get_docker_test_skip_reason",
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
