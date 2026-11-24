"""AutoSilix Exception Hierarchy."""


class AutoSilixError(Exception):
    """Base exception for all AutoSilix errors."""

    def __init__(self, message: str, details: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self) -> str:
        if self.details:
            return f"{self.message}\nDetails: {self.details}"
        return self.message


class ConfigurationError(AutoSilixError):
    """Raised when configuration parsing or validation fails."""


class ValidationError(AutoSilixError):
    """Raised when schema validation or input validation fails."""


class ToolNotFoundError(AutoSilixError):
    """Raised when a required EDA tool executable cannot be located."""


class ToolExecutionError(AutoSilixError):
    """Raised when an external EDA tool exits with a non-zero exit code."""

    def __init__(
        self,
        message: str,
        stage: str,
        exit_code: int | None = None,
        log_path: str | None = None,
        details: str | None = None,
    ) -> None:
        super().__init__(message, details)
        self.stage = stage
        self.exit_code = exit_code
        self.log_path = log_path


class StageTimeoutError(AutoSilixError):
    """Raised when a stage exceeds its configured execution timeout."""

    def __init__(self, stage: str, timeout_seconds: float) -> None:
        super().__init__(
            f"Stage '{stage}' timed out after {timeout_seconds:.1f} seconds",
            details=f"Configured timeout: {timeout_seconds}s",
        )
        self.stage = stage
        self.timeout_seconds = timeout_seconds


class DependencyError(AutoSilixError):
    """Raised when stage prerequisites are not satisfied."""


class ArtifactError(AutoSilixError):
    """Raised when artifact management, creation, or verification fails."""


class ManifestError(AutoSilixError):
    """Raised when manifest generation, loading, or validation fails."""


class MetricsExtractionError(AutoSilixError):
    """Raised when metrics cannot be parsed or source reports are missing/malformed."""


class IncompatibleComparisonError(AutoSilixError):
    """Raised when attempting to compare incompatible runs (e.g. mismatched designs/PDKs)."""


# ---------------------------------------------------------------------------
# Docker and Container Execution Exceptions (Phase M1.2)
# ---------------------------------------------------------------------------


class DockerError(AutoSilixError):
    """Base exception for all Docker and container execution errors."""


class DockerSecurityError(DockerError):
    """Raised when a path or volume mount violates container security boundaries."""


class DockerDaemonUnreachableError(DockerError):
    """Raised when the Docker daemon is unreachable or stopped."""


class DockerImageNotFoundError(DockerError):
    """Raised when a required Docker image cannot be found locally or inspected."""


class DockerImageMismatchError(DockerError):
    """Raised when the local Docker Image ID does not match the expected pinned ID."""


class DockerRepoDigestMismatchError(DockerError):
    """Raised when the registry RepoDigest does not match the expected digest."""


class DockerTimeoutError(DockerError):
    """Raised when a container execution exceeds the configured timeout."""


class DockerOOMError(DockerError):
    """Raised when a container is killed due to Out of Memory (OOM, exit code 137)."""


class DockerContainerError(DockerError):
    """Raised when container execution fails or exits with an unexpected exit code."""

