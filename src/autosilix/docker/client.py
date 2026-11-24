"""Docker CLI client, daemon validation, image identity verification, and container lifecycle management."""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from autosilix.config import DockerConfig
from autosilix.docker.path import PathTranslator
from autosilix.exceptions import (
    DockerContainerError,
    DockerDaemonUnreachableError,
    DockerImageMismatchError,
    DockerImageNotFoundError,
    DockerOOMError,
    DockerRepoDigestMismatchError,
    DockerSecurityError,
    DockerTimeoutError,
)

logger = logging.getLogger(__name__)

ENV_DOCKER_TESTS_OPT_IN: str = "AUTOSILIX_RUN_DOCKER_TESTS"


def is_docker_tests_opted_in() -> bool:
    """Check if the user explicitly opted in to running live Docker integration tests."""
    return os.environ.get(ENV_DOCKER_TESTS_OPT_IN, "").strip() == "1"


def get_docker_test_skip_reason(timeout_seconds: float = 2.0) -> str | None:
    """Determine skip reason for live Docker tests, or None if tests should execute."""
    if not is_docker_tests_opted_in():
        return (
            f"Live Docker integration tests are skipped by default. "
            f"Set {ENV_DOCKER_TESTS_OPT_IN}=1 to opt in."
        )
    status = DockerClient().check_daemon_available(timeout_seconds=timeout_seconds)
    if not status.is_available:
        return (
            f"Explicit opt-in ({ENV_DOCKER_TESTS_OPT_IN}=1) detected, but the live Docker daemon "
            f"is unreachable or stopped."
        )
    return None


@dataclass
class DaemonStatus:
    """Status of the Docker daemon connection."""

    is_available: bool
    server_version: str | None = None
    error_message: str | None = None
    endpoint_type: str = "unknown"  # "named_pipe" | "unix_socket" | "tcp"


@dataclass
class DockerIdentityInfo:
    """Rigorous Docker image identity details, separating local Image ID from RepoDigests."""

    image_id: str
    repo_digests: list[str] = field(default_factory=list)
    repo_tags: list[str] = field(default_factory=list)
    is_repo_digest_verified: bool = False
    repo_digest_status: str = "UNVERIFIED"  # "VERIFIED" | "UNVERIFIED"
    created_at: str | None = None
    size_bytes: int | None = None


@dataclass
class ContainerExecutionResult:
    """Outcome of a containerized stage execution."""

    exit_code: int
    classification: str
    stdout: str
    oom_killed: bool = False
    timed_out: bool = False
    duration_seconds: float = 0.0
    container_name: str = ""
    log_file: str | None = None
    container_state: dict = field(default_factory=dict)


def sanitize_stage_name(stage_name: str) -> str:
    """Sanitize stage name to ensure it forms a valid Docker container name [a-zA-Z0-9_.-]."""
    if not stage_name:
        return "stage"
    sanitized = re.sub(r"[^a-zA-Z0-9_.-]", "_", stage_name)
    sanitized = sanitized.strip("-._")
    return sanitized if sanitized else "stage"


def classify_exit_code(exit_code: int, oom_killed: bool = False, timed_out: bool = False) -> str:
    """Classify container exit code into standard AutoSilix stage status taxonomy.

    Enforces affirmative evidence requirements:
    - OOM classification requires affirmative Docker evidence (oom_killed == True).
    - Timeout classification requires AutoSilix execution context (timed_out == True).
    - Unexplained 137 or 143 exits are classified as ambiguous external terminations.
    """
    if oom_killed:
        return "OUT_OF_MEMORY"
    if timed_out:
        return "TIMEOUT"
    if exit_code == 0:
        return "SUCCESS"
    if exit_code == 125:
        return "DOCKER_CONTAINER_ERROR"
    if exit_code == 126:
        return "COMMAND_INVOKE_ERROR"
    if exit_code == 127:
        return "COMMAND_NOT_FOUND"
    if exit_code == 137:
        return "SIGKILL_TERMINATION"
    if exit_code == 143:
        return "SIGTERM_TERMINATION"
    return "TOOL_ERROR"



class DockerClient:
    """Client for Docker CLI interactions, container lifecycle, and image identity verification."""

    def __init__(
        self,
        image: str = "openroad/orfs:latest",
        expected_image_id: str | None = "sha256:6810dbf0e03dddbc89ed8c0a1e13cad09ce4c98d40c4ac0ab99fdc04b0676347",
        expected_repo_digest: str | None = None,
        container_workspace: str = "/workspace",
        host_workspace_root: Path | str | None = None,
        extra_mounts: Mapping[str | Path, str] | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        self.image = image
        self.expected_image_id = expected_image_id
        self.expected_repo_digest = expected_repo_digest
        self.container_workspace = container_workspace
        self.host_workspace_root = Path(host_workspace_root).resolve() if host_workspace_root else None
        self.extra_mounts = dict(extra_mounts or {})
        self.environment = dict(environment or {})

    @classmethod
    def from_config(cls, docker_config: DockerConfig, host_workspace_root: Path | str) -> DockerClient:
        """Construct a DockerClient instance from a DockerConfig dataclass."""
        return cls(
            image=docker_config.image,
            expected_image_id=docker_config.image_digest,
            container_workspace=docker_config.container_workspace,
            host_workspace_root=host_workspace_root,
            extra_mounts=docker_config.extra_volumes,
            environment=docker_config.environment,
        )

    def _detect_endpoint_type(self) -> str:
        """Detect the expected Docker endpoint type based on host OS and environment."""
        docker_host = os.environ.get("DOCKER_HOST", "")
        if docker_host.startswith("tcp://"):
            return "tcp"
        if platform.system() == "Windows":
            return "named_pipe"
        return "unix_socket"

    def _format_daemon_diagnostic(self, endpoint_type: str, details: str = "") -> str:
        """Build actionable diagnostic guidance when the Docker daemon is unreachable."""
        endpoint = "//./pipe/dockerDesktopLinuxEngine" if endpoint_type == "named_pipe" else "/var/run/docker.sock"
        msg = [
            "[FATAL DOCKER-001] Docker daemon is unreachable or stopped.",
            f"Endpoint: {endpoint}",
            f"Probable Cause: Docker Desktop is not running or backend socket is inaccessible ({details}).",
            "Actionable Steps:",
            "  1. Ensure Docker Desktop is started and running.",
        ]
        if endpoint_type == "named_pipe":
            msg.extend([
                "  2. In Docker Desktop Settings -> General, ensure 'Use the WSL 2 based engine' is enabled.",
                "  3. Verify daemon connectivity in PowerShell using: docker info",
            ])
        else:
            msg.extend([
                "  2. Check that the Docker service is running (e.g. 'sudo systemctl status docker').",
                "  3. Verify daemon connectivity using: docker info",
            ])
        return "\n".join(msg)

    def check_daemon_available(self, timeout_seconds: float = 3.0) -> DaemonStatus:
        """Ping the Docker daemon with a strict timeout to verify connectivity."""
        endpoint_type = self._detect_endpoint_type()
        cmd = ["docker", "info", "--format", "{{.ServerVersion}}"]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            if res.returncode == 0:
                version = res.stdout.strip()
                return DaemonStatus(
                    is_available=True,
                    server_version=version,
                    endpoint_type=endpoint_type,
                )
            error_details = res.stderr.strip() or f"exit code {res.returncode}"
            return DaemonStatus(
                is_available=False,
                error_message=self._format_daemon_diagnostic(endpoint_type, error_details),
                endpoint_type=endpoint_type,
            )
        except subprocess.TimeoutExpired:
            return DaemonStatus(
                is_available=False,
                error_message=self._format_daemon_diagnostic(endpoint_type, f"timed out after {timeout_seconds}s"),
                endpoint_type=endpoint_type,
            )
        except FileNotFoundError:
            return DaemonStatus(
                is_available=False,
                error_message="Docker CLI binary ('docker') was not found on system PATH.",
                endpoint_type=endpoint_type,
            )
        except Exception as e:
            return DaemonStatus(
                is_available=False,
                error_message=self._format_daemon_diagnostic(endpoint_type, str(e)),
                endpoint_type=endpoint_type,
            )

    def verify_image_identity(
        self,
        image_name_or_id: str | None = None,
        expected_image_id: str | None = None,
        expected_repo_digest: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> DockerIdentityInfo:
        """Inspect and verify Docker image identity.

        Enforces the No-Inference Invariant: local Image ID and remote RepoDigest
        are verified independently and never derived from each other.
        """
        target_image = image_name_or_id or self.image
        exp_id = expected_image_id or self.expected_image_id
        exp_repo = expected_repo_digest or self.expected_repo_digest

        cmd = ["docker", "image", "inspect", target_image]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except Exception as e:
            raise DockerDaemonUnreachableError(
                f"Failed to execute docker inspect: {e}"
            ) from e

        if res.returncode != 0:
            raise DockerImageNotFoundError(
                f"Docker image '{target_image}' could not be inspected or is not present locally.\n"
                f"Output: {res.stderr.strip()}"
            )

        try:
            inspect_list = json.loads(res.stdout)
            if not inspect_list or not isinstance(inspect_list, list):
                raise ValueError("Empty or non-list inspect output")
            data = inspect_list[0]
        except (json.JSONDecodeError, ValueError) as e:
            raise DockerImageNotFoundError(
                f"Failed to parse docker inspect output for '{target_image}': {e}"
            ) from e

        actual_id = data.get("Id", "")
        repo_digests = data.get("RepoDigests", []) or []
        repo_tags = data.get("RepoTags", []) or []
        created_at = data.get("Created")
        size_bytes = data.get("Size")

        # 1. Verify local Image ID if expected
        if exp_id:
            if actual_id != exp_id:
                raise DockerImageMismatchError(
                    f"Docker Image ID mismatch for '{target_image}':\n"
                    f"  Expected: {exp_id}\n"
                    f"  Actual:   {actual_id}"
                )

        # 2. Verify RepoDigest if expected
        is_repo_verified = False
        repo_status = "UNVERIFIED"
        if exp_repo:
            if exp_repo in repo_digests:
                is_repo_verified = True
                repo_status = "VERIFIED"
            else:
                raise DockerRepoDigestMismatchError(
                    f"Docker RepoDigest mismatch for '{target_image}':\n"
                    f"  Expected: {exp_repo}\n"
                    f"  Actual:   {repo_digests}"
                )
        else:
            # If no expected_repo_digest was specified, registry provenance was NOT verified
            is_repo_verified = False
            repo_status = "UNVERIFIED"
            if not repo_digests:
                logger.warning(
                    "[WARNING] Container image lacks remote RepoDigest; proceeding with local Image ID identity."
                )

        return DockerIdentityInfo(
            image_id=actual_id,
            repo_digests=repo_digests,
            repo_tags=repo_tags,
            is_repo_digest_verified=is_repo_verified,
            repo_digest_status=repo_status,
            created_at=created_at,
            size_bytes=size_bytes,
        )

    def stop_container(self, container_name: str, timeout: int = 10) -> bool:
        """Stop container gracefully with SIGTERM (docker stop -t timeout), then SIGKILL if needed."""
        try:
            stop_res = subprocess.run(
                ["docker", "stop", "-t", str(timeout), container_name],
                capture_output=True,
                text=True,
                timeout=timeout + 5.0,
                check=False,
            )
            if stop_res.returncode == 0:
                return True
        except subprocess.TimeoutExpired:
            pass
        except Exception as e:
            logger.warning("Error during docker stop: %s", e)

        # Force kill if still running
        try:
            kill_res = subprocess.run(
                ["docker", "kill", container_name],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            return kill_res.returncode == 0
        except Exception as e:
            logger.warning("Error during docker kill: %s", e)
            return False

    def _inspect_container_state(self, container_name: str) -> dict:
        """Inspect container execution state (ExitCode, OOMKilled, Error) after termination."""
        try:
            res = subprocess.run(
                ["docker", "inspect", "--format", "{{json .State}}", container_name],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                return json.loads(res.stdout.strip())
        except Exception:
            pass
        return {}

    def _remove_container(self, container_name: str) -> None:
        """Remove container to ensure no orphaned containers remain."""
        try:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
        except Exception:
            pass

    def run_container(
        self,
        command: list[str],
        image: str | None = None,
        stage_name: str = "stage",
        host_workspace_root: Path | str | None = None,
        container_workspace_root: str | None = None,
        extra_mounts: Mapping[str | Path, str] | None = None,
        environment: Mapping[str, str] | None = None,
        workdir: str | None = None,
        timeout_seconds: float = 3600.0,
        log_file: Path | str | None = None,
        output_line_callback: Callable[[str], None] | None = None,
        user: str | None = None,
        check_exit_code: bool = True,
    ) -> ContainerExecutionResult:
        """Execute a command in an isolated Docker container with real-time log streaming.

        Enforces mount security, timeout cancellation (SIGTERM -> SIGKILL),
        and exit code classification including OOM detection.
        """
        target_image = image or self.image
        host_ws = host_workspace_root or self.host_workspace_root
        if not host_ws:
            raise DockerSecurityError("host_workspace_root must be specified for container execution")

        cont_ws = container_workspace_root or self.container_workspace
        combined_extra = dict(self.extra_mounts)
        if extra_mounts:
            combined_extra.update(extra_mounts)

        # Set up path translator and validate mount safety
        translator = PathTranslator(
            host_workspace_root=host_ws,
            container_workspace_root=cont_ws,
            extra_mounts=combined_extra,
        )

        clean_stage = sanitize_stage_name(stage_name)
        container_id = f"autosilix_{clean_stage}_{uuid.uuid4().hex[:8]}"
        docker_cmd: list[str] = ["docker", "run", "--name", container_id]

        # Volume mounts
        docker_cmd.extend(["-v", f"{translator.host_root.as_posix()}:{translator.container_root}"])
        for h_mount, c_mount in translator.extra_mounts.items():
            docker_cmd.extend(["-v", f"{h_mount.as_posix()}:{c_mount}"])

        # Environment variables
        combined_env = dict(self.environment)
        if environment:
            combined_env.update(environment)
        for env_k, env_v in combined_env.items():
            docker_cmd.extend(["-e", f"{env_k}={env_v}"])

        # Working directory
        w_dir = workdir or translator.container_root
        docker_cmd.extend(["-w", w_dir])

        # User
        if user:
            docker_cmd.extend(["-u", user])

        docker_cmd.append(target_image)
        docker_cmd.extend(command)

        # Execution setup
        start_time = time.time()
        stdout_lines: list[str] = []
        timed_out = False
        log_fp = None
        log_path_str = str(log_file) if log_file else None

        if log_file:
            p_log = Path(log_file)
            p_log.parent.mkdir(parents=True, exist_ok=True)
            log_fp = open(p_log, "w", encoding="utf-8", errors="replace")

        def _stream_reader(pipe: subprocess.Popen) -> None:
            if pipe.stdout is None:
                return
            for line in iter(pipe.stdout.readline, ""):
                if not line:
                    break
                stdout_lines.append(line)
                if log_fp:
                    log_fp.write(line)
                    log_fp.flush()
                if output_line_callback:
                    try:
                        output_line_callback(line)
                    except Exception:
                        pass

        proc = None
        oom_killed = False
        exit_code = 1
        container_state: dict = {}

        try:
            proc = subprocess.Popen(
                docker_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
            )

            reader_thread = threading.Thread(target=_stream_reader, args=(proc,), daemon=True)
            reader_thread.start()

            try:
                proc.wait(timeout=timeout_seconds)
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                self.stop_container(container_id, timeout=10)
                try:
                    proc.wait(timeout=5.0)
                    exit_code = proc.returncode
                except subprocess.TimeoutExpired:
                    proc.kill()
                    exit_code = 143

            reader_thread.join(timeout=3.0)

            # Inspect container state for OOM before removal
            state = self._inspect_container_state(container_id)
            if state:
                container_state = state
                oom_killed = bool(state.get("OOMKilled", False))
                # Use container state exit code if available
                if "ExitCode" in state:
                    exit_code = state["ExitCode"]

        finally:
            if log_fp:
                try:
                    log_fp.close()
                except Exception:
                    pass
            self._remove_container(container_id)

        duration = time.time() - start_time
        full_stdout = "".join(stdout_lines)
        classification = classify_exit_code(exit_code, oom_killed=oom_killed, timed_out=timed_out)

        result = ContainerExecutionResult(
            exit_code=exit_code,
            classification=classification,
            stdout=full_stdout,
            oom_killed=oom_killed,
            timed_out=timed_out,
            duration_seconds=duration,
            container_name=container_id,
            log_file=log_path_str,
            container_state=container_state,
        )

        if check_exit_code and exit_code != 0:
            if oom_killed:
                raise DockerOOMError(
                    f"Container '{container_id}' was killed by Out of Memory (OOM, exit code 137).\n"
                    f"Affirmative Docker evidence: OOMKilled=True.\n"
                    f"Diagnostic: Increase Docker Desktop memory allocation (Settings -> Resources -> RAM >= 16 GB)."
                )
            if timed_out:
                raise DockerTimeoutError(
                    f"Stage '{stage_name}' container '{container_id}' timed out after {timeout_seconds:.1f} seconds."
                )
            if exit_code == 137:
                raise DockerContainerError(
                    f"Container '{container_id}' for stage '{stage_name}' terminated unexpectedly with exit code 137 (SIGKILL).\n"
                    f"Docker inspection confirmed OOMKilled=False. Termination was likely initiated externally (e.g. host docker kill or system process manager).\n"
                    f"Log file: {log_path_str or 'None'}"
                )
            if exit_code == 143:
                raise DockerContainerError(
                    f"Container '{container_id}' for stage '{stage_name}' terminated unexpectedly with exit code 143 (SIGTERM).\n"
                    f"Termination was initiated externally, not by AutoSilix timeout.\n"
                    f"Log file: {log_path_str or 'None'}"
                )
            raise DockerContainerError(
                f"Container '{container_id}' for stage '{stage_name}' failed with exit code {exit_code} ({classification}).\n"
                f"Log file: {log_path_str or 'None'}"
            )

        return result
