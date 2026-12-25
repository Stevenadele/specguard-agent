from __future__ import annotations

import ast
import subprocess
import sys
import time
from dataclasses import dataclass

from app.config import settings

ALLOWED_IMPORTS = {"math", "statistics", "json", "re", "collections", "datetime"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint"}


@dataclass
class SandboxResult:
    ok: bool
    stdout: str
    stderr: str
    latency_ms: float
    error: str | None = None


class PythonSandbox:
    """
    Subprocess-isolated Python execution sandbox with AST static analysis
    (import whitelist, forbidden builtin checks, dunder attribute escape prevention)
    and strict wall-clock timeout.
    """

    def __init__(self, timeout_sec: int | None = None) -> None:
        self.timeout_sec = timeout_sec or settings.sandbox_timeout_sec

    @staticmethod
    def validate_code(code: str) -> str | None:
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return f"SyntaxError: {exc}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root not in ALLOWED_IMPORTS:
                        return f"Import of '{root}' is not allowed in sandbox."
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root not in ALLOWED_IMPORTS:
                    return f"Import from '{root}' is not allowed in sandbox."
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_CALLS:
                    return f"Call to forbidden builtin '{node.func.id}' is blocked."
            elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
                return f"Access to dunder attribute '{node.attr}' is blocked."
        return None

    def execute(self, code: str) -> SandboxResult:
        start = time.perf_counter()
        err = self.validate_code(code)
        if err:
            return SandboxResult(
                ok=False,
                stdout="",
                stderr="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=err,
            )

        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", code],
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
                check=False,
            )
            ok = proc.returncode == 0
            return SandboxResult(
                ok=ok,
                stdout=proc.stdout.strip(),
                stderr=proc.stderr.strip(),
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=None if ok else (proc.stderr.strip() or f"Exit code {proc.returncode}"),
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                ok=False,
                stdout="",
                stderr="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Execution timed out after {self.timeout_sec}s.",
            )
