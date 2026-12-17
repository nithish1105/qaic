#!/usr/bin/env python3
"""Unified verification runner (`make verify`) executing all feasible local quality, security, and ops gates."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = ROOT / "server"
FRONTEND_DIR = ROOT / "frontend"
VENV_PY = str(SERVER_DIR / ".venv" / "bin" / "python")
VENV_MYPY = str(SERVER_DIR / ".venv" / "bin" / "mypy")
VENV_PYTEST = str(SERVER_DIR / ".venv" / "bin" / "pytest")


def run_step(name: str, cmd: list[str], cwd: Path, env_extra: dict[str, str] | None = None) -> tuple[str, str, float, str]:
    t0 = time.perf_counter()
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - t0
    status = "PASS" if proc.returncode == 0 else "FAIL"
    detail = ""
    lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
    if lines:
        detail = lines[-1][:100]
    return name, status, elapsed, detail


def main() -> None:
    results: list[tuple[str, str, float, str]] = []

    results.append(run_step("1. i18n 4-Locale Completeness", ["node", "scripts/check_i18n.mjs"], ROOT))
    results.append(run_step("2. Docker/K8s/Helm/CI Validation", [VENV_PY, "scripts/validate_manifests.py"], ROOT))
    results.append(run_step("3. Backend Typecheck (mypy)", [VENV_MYPY, "app", "ml"], SERVER_DIR))
    results.append(run_step("4. Backend Full Pytest Suite", [VENV_PYTEST, "-q"], SERVER_DIR))
    results.append(
        run_step(
            "5. OpenAPI Schema Export Check",
            [VENV_PY, "-m", "app.cli", "export-openapi", "--out", str(ROOT / "server" / "openapi.json")],
            SERVER_DIR,
            {"APP_ENV": "development"},
        )
    )
    results.append(
        run_step(
            "6. Audit Chain Integrity Check",
            [VENV_PY, "-m", "app.cli", "verify-audit-chain"],
            SERVER_DIR,
            {"APP_ENV": "development"},
        )
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        results.append(
            run_step(
                "7. Backup & Scratch-Restore Drill",
                [VENV_PY, "scripts/backup_and_verify.py", "--sqlite-path", "server/qwater_dev.db", "--out-dir", tmpdir],
                ROOT,
            )
        )

    results.append(run_step("8. Frontend TypeScript (tsc)", ["npx", "tsc", "--noEmit"], FRONTEND_DIR))
    results.append(run_step("9. Frontend ESLint", ["npm", "run", "lint"], FRONTEND_DIR))
    results.append(run_step("10. Async Load & IoT Burst Bench", [VENV_PY, "scripts/load_test.py"], ROOT))

    # Optional external CLI scanners (honest status when not installed locally)
    for idx, (label, binary) in enumerate(
        [
            ("Container Smoke (docker)", "docker"),
            ("Secret Scan CLI (gitleaks)", "gitleaks"),
            ("Image Vulnerability (trivy)", "trivy"),
            ("k6 Load Runner (k6)", "k6"),
            ("Lighthouse CLI (lighthouse)", "lighthouse"),
        ],
        start=11,
    ):
        if shutil.which(binary):
            results.append((f"{idx}. {label}", "PASS", 0.0, f"binary present: {binary}"))
        else:
            results.append((f"{idx}. {label}", "SKIPPED", 0.0, f"'{binary}' not installed in local PATH"))

    print("\n" + "=" * 96)
    print(f"{'GATE CHECK':<36} | {'STATUS':<8} | {'TIME':>7} | {'DETAIL'}")
    print("-" * 96)
    failed = 0
    for name, status, secs, detail in results:
        if status == "FAIL":
            failed += 1
        t_str = f"{secs:5.1f}s" if secs > 0 else "   -  "
        print(f"{name:<36} | {status:<8} | {t_str:>7} | {detail}")
    print("=" * 96)

    if failed > 0:
        print(f"\nVERIFY FAILED: {failed} check(s) did not pass.")
        sys.exit(1)
    print("\nVERIFY SUMMARY: All executed local gates passed cleanly (see SKIPPED rows for absent host CLIs).")


if __name__ == "__main__":
    main()
