#!/usr/bin/env python3
"""Offline validator for Docker Compose, Dockerfiles, Kubernetes YAML, Helm Chart, and CI workflow."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    errors: list[str] = []

    # 1. Validate docker-compose.yml and docker-compose.prod.yml
    for fname in ("docker-compose.yml", "docker-compose.prod.yml"):
        p = ROOT / fname
        if not p.is_file():
            errors.append(f"Missing {fname}")
            continue
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        services = doc.get("services") or {}
        if not services:
            errors.append(f"{fname}: no services defined")
        for s_name, svc in services.items():
            for dep in (svc.get("depends_on") or []):
                dep_name = dep if isinstance(dep, str) else None
                if dep_name and dep_name not in services:
                    errors.append(f"{fname}: {s_name} depends_on missing service '{dep_name}'")
            for vol in (svc.get("volumes") or []):
                if isinstance(vol, str) and vol.startswith("./"):
                    host_rel = vol.split(":", 1)[0]
                    if not (ROOT / host_rel).exists():
                        errors.append(f"{fname}: {s_name} volume host path missing: {host_rel}")

    # 2. Validate multi-stage non-root Dockerfiles with HEALTHCHECK
    for df in (ROOT / "frontend" / "Dockerfile", ROOT / "server" / "Dockerfile"):
        txt = df.read_text(encoding="utf-8")
        if "AS " not in txt:
            errors.append(f"{df}: missing multi-stage build")
        if "\nUSER " not in txt:
            errors.append(f"{df}: missing non-root USER directive")
        if "HEALTHCHECK " not in txt:
            errors.append(f"{df}: missing HEALTHCHECK directive")

    # 3. Validate Kubernetes manifests
    k8s_path = ROOT / "deploy" / "k8s" / "qwater-ap.yaml"
    docs = list(yaml.safe_load_all(k8s_path.read_text(encoding="utf-8")))
    if not docs:
        errors.append("deploy/k8s/qwater-ap.yaml: empty manifest stream")
    for idx, doc in enumerate(docs):
        if not isinstance(doc, dict):
            errors.append(f"deploy/k8s/qwater-ap.yaml doc #{idx}: not a mapping")
            continue
        for req in ("apiVersion", "kind", "metadata"):
            if req not in doc:
                errors.append(f"deploy/k8s/qwater-ap.yaml doc #{idx}: missing '{req}'")
        if doc.get("kind") == "Deployment":
            sec = (((doc.get("spec") or {}).get("template") or {}).get("spec") or {}).get("securityContext") or {}
            if not sec.get("runAsNonRoot"):
                errors.append(f"k8s Deployment {doc['metadata'].get('name')}: must set runAsNonRoot: true")

    # 4. Validate Helm Chart metadata & values
    for rel in ("deploy/helm/qwater-ap/Chart.yaml", "deploy/helm/qwater-ap/values.yaml"):
        yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))

    # 5. Validate GitHub Actions & Dependabot YAML
    for rel in (".github/workflows/ci.yml", ".github/dependabot.yml"):
        yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))

    if errors:
        for e in errors:
            print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    print(
        f"PASS: Validated docker-compose*.yml, 2 multi-stage non-root Dockerfiles, "
        f"{len(docs)} Kubernetes manifests, Helm chart, and CI workflows."
    )


if __name__ == "__main__":
    main()
