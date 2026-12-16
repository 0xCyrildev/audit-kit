"""Sandbox layer.

One fresh, disposable environment per PoC variant. The default real backend is Docker with no
outbound network, dropped capabilities, a read-only root, pids/memory/CPU limits and no-new-privileges.
A process backend exists for builds and fuzzing but records a weaker isolation level, and the triager
will refuse to confirm a finding from it unless the engagement explicitly allows that.

The dry-run backend (`null`) executes nothing and returns scripted outcomes. It is the only backend
that may claim success without a real process.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .errors import BudgetExhausted, SandboxError
from .util import append_jsonl, ensure_dir, sha256_text, utc_now, write_json

SAFE_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"}


@dataclass(frozen=True)
class Limits:
    timeout_s: float = 120.0
    memory_mb: int = 1024
    cpus: float = 1.0
    pids: int = 128


@dataclass
class RunOutcome:
    run_id: str
    claim_id: str
    asset_id: str
    variant_id: str
    argv: list
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    error: str | None
    simulated: bool
    clean_start: bool
    isolation_level: str
    started_at: str
    ended_at: str
    workspace: str
    files: list
    command_hashes: list

    def to_dict(self) -> dict:
        return asdict(self)


class BaseProvider:
    name = "base"
    isolation_level = "unknown"
    simulated = False

    def execute(self, workspace: Path, argv: list, timeout: float) -> tuple:
        raise NotImplementedError


class NullProvider(BaseProvider):
    """No execution. Outcomes come from the scenario, keyed by claim and variant."""

    name = "null"
    isolation_level = "null"
    simulated = True

    def __init__(self, outcomes: dict | None = None, clock=time.monotonic):
        self.outcomes = outcomes or {}
        self.clock = clock

    def execute(self, workspace: Path, argv: list, timeout: float) -> tuple:
        raise SandboxError("NullProvider is driven by variant id, not by argv")


class ProcessProvider(BaseProvider):
    name = "process"
    isolation_level = "process"

    def __init__(self, runner=None):
        self.runner = runner or subprocess.run

    def execute(self, workspace: Path, argv: list, timeout: float) -> tuple:
        env = dict(SAFE_ENV)
        cmd = list(argv)
        if shutil.which("unshare") and os.geteuid() != 0:
            # A best-effort empty network namespace. Recorded honestly as process isolation.
            cmd = ["unshare", "--net", "--map-root-user"] + cmd
        completed = self.runner(
            cmd, cwd=str(workspace), env=env, timeout=timeout, capture_output=True, text=True
        )
        return completed.returncode, completed.stdout or "", completed.stderr or ""


class DockerProvider(BaseProvider):
    name = "docker"
    isolation_level = "container"

    def __init__(self, image: str, limits: Limits, runner=None, start_command=None):
        self.image = image
        self.limits = limits
        self.runner = runner or subprocess.run
        self.start_command = list(start_command or ["sleep", "3600"])

    def start_argv(self, name: str, workspace: Path) -> list:
        return [
            "docker", "run", "-d", "--name", name,
            "--network", "none",
            "--memory", f"{self.limits.memory_mb}m",
            "--memory-swap", f"{self.limits.memory_mb}m",
            "--cpus", str(self.limits.cpus),
            "--pids-limit", str(self.limits.pids),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "--user", "65534:65534",
            "-e", "HOME=/tmp",
            "-v", f"{workspace}:/work:rw",
            "-w", "/work",
            self.image,
        ] + self.start_command

    def exec_argv(self, name: str, argv: list) -> list:
        return ["docker", "exec", "-w", "/work", "-e", "HOME=/tmp", name] + list(argv)

    def execute_steps(self, workspace: Path, steps: list, timeout: float) -> list:
        """Run all steps in one fresh container; returns [(argv, rc, stdout, stderr, timed_out, error)]."""
        name = f"streatham-{sha256_text(str(workspace))[:16]}"
        results = []
        self.runner(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=30)
        started = time.monotonic()
        try:
            proc = self.runner(self.start_argv(name, workspace), capture_output=True, text=True, timeout=60)
            if getattr(proc, "returncode", 1) != 0:
                raise SandboxError(f"container failed to start: {getattr(proc, 'stderr', '')[:500]}")
            for argv in steps:
                remaining = max(1.0, timeout - (time.monotonic() - started))
                try:
                    done = self.runner(self.exec_argv(name, argv), capture_output=True, text=True,
                                       timeout=remaining)
                    results.append((argv, done.returncode, done.stdout or "", done.stderr or "",
                                    False, None))
                except subprocess.TimeoutExpired as exc:
                    results.append((argv, None, _text(exc.stdout), _text(exc.stderr), True,
                                    "timeout"))
                    break
        finally:
            self.runner(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=30)
        return results


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


class SandboxManager:
    def __init__(self, root: Path, guard, config: dict | None = None, budget=None,
                 dry_run: bool = False, runner=None, clock=time.monotonic):
        self.root = Path(root)
        self.guard = guard
        self.config = config or {}
        self.budget = budget
        self.dry_run = dry_run
        self.clock = clock
        self.runner = runner or subprocess.run
        self.runs_path = self.root / "sandbox_runs.jsonl"
        self.log_root = ensure_dir(self.root / "poc_runs")
        self.outcomes = (self.config.get("dry_run_outcomes") or {})
        self.limits = self._limits(self.config)
        self.allowed_binaries = set(self.config.get("allowed_binaries") or [
            "python3", "node", "cargo", "rustc", "forge", "cast", "anvil", "sui", "aptos",
            "go", "java", "ruby", "php", "bash", "sleep", "jq", "git",
        ])
        self.allow_weaker_isolation = bool(self.config.get("allow_weaker_isolation", False))
        self.backend = "null" if dry_run else self.config.get("backend", "docker")
        if self.backend not in {"docker", "process", "null"}:
            raise SandboxError(f"unknown sandbox backend: {self.backend}")
        if self.backend == "null" and not dry_run:
            raise SandboxError("null sandbox is dry-run only")

    @staticmethod
    def _limits(config) -> Limits:
        raw = config.get("limits") or {}
        return Limits(
            timeout_s=float(raw.get("timeout_s", 120)),
            memory_mb=int(raw.get("memory_mb", 1024)),
            cpus=float(raw.get("cpus", 1.0)),
            pids=int(raw.get("pids", 128)),
        )

    def available(self) -> tuple:
        if self.backend == "null":
            return self.dry_run, ("dry run" if self.dry_run else "null is dry-run only")
        if self.backend == "docker":
            if not shutil.which("docker"):
                return False, "docker binary absent"
            try:
                proc = self.runner(["docker", "version", "--format", "{{.Server.Version}}"],
                                   capture_output=True, text=True, timeout=15)
                ok = getattr(proc, "returncode", 1) == 0
                return ok, (getattr(proc, "stdout", "") or "docker unavailable").strip()[:120]
            except Exception as exc:  # noqa: BLE001
                return False, f"docker check failed: {exc}"
        return True, "process provider"

    def _provider(self, asset) -> BaseProvider:
        if self.backend == "null":
            return NullProvider(self.outcomes, clock=self.clock)
        if self.backend == "process":
            return ProcessProvider(runner=self.runner)
        image = (asset.sandbox or {}).get("image") or self.config.get("default_image")
        if not image:
            raise SandboxError(
                f"asset '{asset.id}' has no sandbox.image and sandbox.default_image is unset"
            )
        start = (asset.sandbox or {}).get("start_command")
        return DockerProvider(str(image), self.limits, runner=self.runner, start_command=start)

    def _next_run_id(self) -> str:
        existing = 0
        if self.runs_path.exists():
            with self.runs_path.open(encoding="utf-8") as fh:
                existing = sum(1 for _ in fh)
        return f"RUN-{existing + 1:04d}"

    def run_variant(self, claim: dict, manifest: dict, variant: dict, agent_id: str = "triager") -> RunOutcome:
        asset = self.guard.require_sandbox(claim["asset_id"], "poc")
        provider = self._provider(asset)
        if provider.isolation_level == "process" and not self.allow_weaker_isolation and not self.dry_run:
            raise SandboxError(
                "the triager refuses to confirm from process-level isolation; use the container "
                "backend or explicitly set sandbox.allow_weaker_isolation"
            )
        if provider.isolation_level == "null" and not self.dry_run:
            raise SandboxError("the null backend is dry-run only")

        remaining = None
        if self.budget is not None:
            remaining = self.budget.remaining(agent_id, "sandbox_seconds")
            if remaining is not None and remaining <= 0:
                raise BudgetExhausted(f"no sandbox seconds remain for {agent_id}")
        timeout = self.limits.timeout_s
        if remaining is not None:
            timeout = max(1.0, min(timeout, remaining))

        run_id = self._next_run_id()
        run_dir = ensure_dir(self.log_root / claim["id"] / run_id)
        workspace = ensure_dir(run_dir / "work")
        for name, content in (manifest.get("files") or {}).items():
            target = workspace / name
            ensure_dir(target.parent)
            target.write_text(content, encoding="utf-8")
        steps = [(manifest.get("setup") or []), (variant.get("steps") or [])]
        flat_steps = []
        for group in steps:
            flat_steps.extend(group)

        started_at = utc_now()
        started = self.clock()
        simulated = provider.simulated
        error = None
        timed_out = False
        exit_code = None
        stdout = ""
        stderr = ""
        results = []
        try:
            if isinstance(provider, NullProvider):
                outcome = self._null_outcome(claim, variant)
                simulated_seconds = float(outcome.get("simulated_seconds", 0.05))
                time.sleep(0)  # keep the branch explicit; no wall clock burn in dry runs
                stdout = str(outcome.get("stdout", ""))
                stderr = str(outcome.get("stderr", ""))
                exit_code = int(outcome.get("exit", 0))
                timed_out = bool(outcome.get("timed_out", False))
                error = outcome.get("error")
                for name, content in (outcome.get("files") or {}).items():
                    target = workspace / name
                    ensure_dir(target.parent)
                    target.write_text(str(content), encoding="utf-8")
                elapsed = simulated_seconds
            elif isinstance(provider, DockerProvider):
                results = provider.execute_steps(workspace, flat_steps, timeout)
                if not results:
                    error = "container produced no step results"
                else:
                    last = results[-1]
                    exit_code = last[1]
                    stdout = "\n".join(r[2] for r in results)
                    stderr = "\n".join(r[3] for r in results)
                    timed_out = any(r[4] for r in results)
                    if timed_out:
                        error = "timeout"
                elapsed = max(0.0, self.clock() - started)
            else:
                for argv in flat_steps:
                    remaining_timeout = max(1.0, timeout - (self.clock() - started))
                    try:
                        rc, out, err = provider.execute(workspace, argv, remaining_timeout)
                        results.append((argv, rc, out, err, False, None))
                        exit_code = rc
                        stdout += out
                        stderr += err
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        error = "timeout"
                        break
                elapsed = max(0.0, self.clock() - started)
        except SandboxError:
            # A missing dry-run outcome or a provider misconfiguration is a harness failure,
            # not a PoC result that can be recorded as a failed variant.
            raise
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
            elapsed = max(0.0, self.clock() - started)
        ended_at = utc_now()

        files = []
        for dirpath, _dirnames, filenames in os.walk(workspace):
            for fname in filenames:
                p = Path(dirpath) / fname
                files.append(str(p.relative_to(workspace)))
        files.sort()

        outcome = RunOutcome(
            run_id=run_id, claim_id=claim["id"], asset_id=claim["asset_id"],
            variant_id=str(variant.get("id")), argv=flat_steps, exit_code=exit_code,
            stdout=stdout, stderr=stderr, timed_out=timed_out, error=error,
            simulated=simulated, clean_start=True, isolation_level=provider.isolation_level,
            started_at=started_at, ended_at=ended_at, workspace=str(workspace), files=files,
            command_hashes=[sha256_text(" ".join(argv)) for argv in flat_steps],
        )
        (run_dir / "stdout.log").write_text(stdout, encoding="utf-8")
        (run_dir / "stderr.log").write_text(stderr, encoding="utf-8")
        write_json(run_dir / "run.json", outcome.to_dict())

        if self.budget is not None:
            try:
                self.budget.charge(agent_id, "sandbox_seconds", max(0.0, elapsed), source="sandbox")
            except BudgetExhausted:
                error = error or "budget exhausted after run"
                outcome.error = error

        append_jsonl(self.runs_path, {
            "run_id": run_id, "claim_id": claim["id"], "asset_id": claim["asset_id"],
            "variant_id": outcome.variant_id, "exit_code": exit_code, "timed_out": timed_out,
            "error": error, "simulated": simulated, "clean_start": True,
            "isolation_level": outcome.isolation_level, "files": files,
            "command_hashes": outcome.command_hashes, "at": ended_at,
        })
        return outcome

    def _null_outcome(self, claim: dict, variant: dict) -> dict:
        by_claim = self.outcomes.get(claim["id"]);
        if isinstance(by_claim, dict):
            out = by_claim.get(variant.get("id"))
            if isinstance(out, dict):
                return out
        # A control may be specified once for all claims.
        control = self.outcomes.get("control")
        if variant.get("negative") is True and isinstance(control, dict):
            return control
        raise SandboxError(
            f"dry run has no scripted outcome for {claim['id']} variant {variant.get('id')}"
        )

    def observable_present(self, outcome: RunOutcome, value: str, ignore=()) -> bool:
        if value and value in (outcome.stdout or ""):
            return True
        if value and value in (outcome.stderr or ""):
            return True
        ignored = {str(item) for item in ignore}
        if value:
            root = Path(outcome.workspace)
            for rel in outcome.files:
                if rel in ignored:
                    # Input files are the attacker's own source; the exploit's marker
                    # necessarily appears there and is not an observable of the run.
                    continue
                path = root / rel
                try:
                    if path.stat().st_size <= 1_048_576 and value in path.read_text(
                        encoding="utf-8", errors="ignore"
                    ):
                        return True
                except OSError:
                    continue
        return False

    def snapshot(self) -> dict:
        return {
            "backend": self.backend, "dry_run": self.dry_run,
            "limits": asdict(self.limits), "allowed_binaries": sorted(self.allowed_binaries),
            "allow_weaker_isolation": self.allow_weaker_isolation,
        }
