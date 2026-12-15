#!/usr/bin/env python3
"""Validate apps/<APP_ID>/request.yaml files and generate timestamprules.yaml for Terraform."""
import pathlib
import re
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent / "apps"
SCOPE_RE = re.compile(r"^(HOST_GROUP-[0-9A-F]+|HOST-[0-9A-F]+|KUBERNETES_CLUSTER-[0-9A-F]+|environment)$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
ALLOWED_ATTRIBUTES = {
    "dt.entity.process_group", "log.source", "log.source.origin", "host.tag",
    "k8s.container.name", "k8s.namespace.name", "k8s.deployment.name",
    "k8s.pod.annotation", "k8s.pod.label", "k8s.workload.name", "k8s.workload.kind",
    "container.name", "dt.entity.container_group", "process.technology",
}
# Date/time tokens that make a pattern meaningful
DATE_TOKENS = re.compile(r"%[YymdbBjHIMSfpzZTDFeas]")


def valid_timezone(tz: str) -> bool:
    try:
        ZoneInfo(tz)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def process(req: pathlib.Path, errors: list) -> None:
    app_dir = req.parent
    try:
        data = yaml.safe_load(req.read_text()) or {}
    except yaml.YAMLError as e:
        errors.append(f"{req}: invalid YAML - {e}")
        return

    app_id = data.get("app_id")
    if app_id != app_dir.name:
        errors.append(f"{req}: app_id '{app_id}' must match folder name '{app_dir.name}'")
    scope = str(data.get("scope", ""))
    if not SCOPE_RE.match(scope):
        errors.append(f"{req}: invalid scope '{scope}' (use HOST_GROUP-<id>, HOST-<id>, KUBERNETES_CLUSTER-<id> or environment)")

    rules = data.get("timestamp_rules") or []
    if not rules:
        errors.append(f"{req}: at least one entry is required under timestamp_rules")

    names, out = set(), []
    for r in rules:
        name = str(r.get("name", ""))
        pattern = str(r.get("pattern", "")).strip()
        tz = str(r.get("timezone", "")).strip()
        boundary = r.get("entry_boundary")
        matchers = r.get("matchers") or []

        if not NAME_RE.match(name):
            errors.append(f"{req}: invalid name '{name}' (lowercase letters, digits, hyphens)")
        if name in names:
            errors.append(f"{req}: duplicate name '{name}'")
        names.add(name)

        if not pattern or not DATE_TOKENS.search(pattern):
            errors.append(f"{req}: '{name}' pattern '{pattern}' must contain date/time tokens like %Y %m %d %H %M %S")
        if not valid_timezone(tz):
            errors.append(f"{req}: '{name}' invalid timezone '{tz}' (e.g. Asia/Kolkata, UTC)")
        if boundary is not None and not str(boundary).strip():
            errors.append(f"{req}: '{name}' entry_boundary cannot be empty")

        if not matchers:
            errors.append(f"{req}: '{name}' needs at least one matcher")
        clean_matchers = []
        for m in matchers:
            attr = m.get("attribute")
            vals = m.get("values") or []
            if attr not in ALLOWED_ATTRIBUTES:
                errors.append(f"{req}: '{name}' unsupported matcher attribute '{attr}'")
            if not vals:
                errors.append(f"{req}: '{name}' matcher '{attr}' needs at least one value")
            clean_matchers.append({"attribute": attr, "operator": "MATCHES", "values": [str(v) for v in vals]})

        rule = {
            "name": f"{app_id}-{name}",
            "enabled": bool(r.get("enabled", True)),
            "pattern": pattern,
            "timezone": tz,
            "matchers": clean_matchers,
        }
        if boundary:
            rule["entry_boundary"] = str(boundary)
        out.append(rule)

    final = {"app_id": app_id, "scope": scope, "timestamp_rules": out}
    (app_dir / "timestamprules.yaml").write_text(
        "# AUTO-GENERATED - do not edit. Edit request.yaml instead.\n"
        + yaml.safe_dump(final, sort_keys=False)
    )


def main() -> int:
    errors: list = []
    requests = sorted(ROOT.glob("*/request.yaml"))
    for req in requests:
        process(req, errors)
    for gen in ROOT.glob("*/timestamprules.yaml"):
        if not (gen.parent / "request.yaml").exists():
            gen.unlink()
    if errors:
        print("Validation FAILED:\n  - " + "\n  - ".join(errors))
        return 1
    print(f"Validated {len(requests)} request(s). timestamprules.yaml generated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())