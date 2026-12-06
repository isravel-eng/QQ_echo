"""Non-deploy validation for render.yaml and backend/Dockerfile (Render Free policy audit)."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def validate_render_blueprint(root: Path = ROOT) -> list[str]:
    """Return a list of validation errors (empty list = PASS)."""
    errors: list[str] = []
    blueprint_path = root / "render.yaml"
    dockerfile_path = root / "backend" / "Dockerfile"

    if not blueprint_path.exists():
        return ["Missing render.yaml at repository root."]
    if not dockerfile_path.exists():
        return ["Missing backend/Dockerfile."]

    spec = yaml.safe_load(blueprint_path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        return ["render.yaml root must be a YAML mapping."]

    # Policy: no auto-provisioned databases, paid workers, cron jobs, or persistent disks.
    if spec.get("databases"):
        errors.append("render.yaml must not auto-provision databases (provision manually).")

    services = spec.get("services")
    if not isinstance(services, list) or len(services) != 2:
        errors.append(f"render.yaml must declare exactly 2 services (API + Static Site), found {len(services or [])}.")
        return errors

    by_name = {s.get("name"): s for s in services if isinstance(s, dict)}
    for s in services:
        stype = s.get("type")
        if stype in {"worker", "cron", "pserv"}:
            errors.append(f"Paid/forbidden service type '{stype}' found for '{s.get('name')}'.")
        if s.get("disk"):
            errors.append(f"Paid persistent disk found for '{s.get('name')}'.")

    api = by_name.get("echo-api")
    if not api:
        errors.append("Missing required service 'echo-api'.")
    else:
        if api.get("type") != "web" or api.get("runtime") != "docker":
            errors.append("echo-api must be type=web, runtime=docker.")
        if api.get("plan") != "free":
            errors.append(f"echo-api plan must be 'free', got '{api.get('plan')}'.")
        if api.get("region") != "singapore":
            errors.append(f"echo-api region must be 'singapore', got '{api.get('region')}'.")
        if api.get("healthCheckPath") != "/health":
            errors.append(f"echo-api healthCheckPath must be '/health', got '{api.get('healthCheckPath')}'.")

        env_map = {e["key"]: e for e in (api.get("envVars") or []) if isinstance(e, dict) and "key" in e}
        if env_map.get("AUTH_MODE", {}).get("value") != "neon":
            errors.append("echo-api production Blueprint must enforce AUTH_MODE=neon.")
        if str(env_map.get("DEMO_MODE", {}).get("value")).lower() != "false":
            errors.append("echo-api production Blueprint must enforce DEMO_MODE=false.")
        for secret_key in (
            "DATABASE_URL",
            "NEON_AUTH_BASE_URL",
            "NEON_AUTH_JWKS_URL",
            "ADAPTION_API_KEY",
            "GEMINI_API_KEY",
            "CORS_ORIGINS",
        ):
            entry = env_map.get(secret_key)
            if not entry or entry.get("sync") is not False or "value" in entry:
                errors.append(f"echo-api env var '{secret_key}' must use sync: false with no hardcoded value.")
        for gen_key in ("JWT_SECRET_KEY", "WEBHOOK_SECRET"):
            entry = env_map.get(gen_key)
            if not entry or entry.get("generateValue") is not True or "value" in entry:
                errors.append(f"echo-api env var '{gen_key}' must use generateValue: true with no hardcoded value.")
        if env_map.get("UPLOAD_STORAGE_BACKEND", {}).get("value") != "postgres_bytea":
            errors.append("echo-api must use UPLOAD_STORAGE_BACKEND=postgres_bytea.")
        if str(env_map.get("MAX_UPLOAD_SIZE_MB", {}).get("value")) != "5":
            errors.append("echo-api must enforce MAX_UPLOAD_SIZE_MB=5.")
        if env_map.get("DATABASE_SSL_MODE", {}).get("value") != "require":
            errors.append("echo-api must enforce DATABASE_SSL_MODE=require for external Postgres TLS.")

    fe = by_name.get("echo-frontend")
    if not fe:
        errors.append("Missing required service 'echo-frontend'.")
    else:
        if fe.get("type") != "web" or fe.get("runtime") != "static":
            errors.append("echo-frontend must be type=web, runtime=static.")
        if fe.get("rootDir") != "frontend":
            errors.append("echo-frontend rootDir must be 'frontend'.")
        if fe.get("staticPublishPath") != "dist":
            errors.append("echo-frontend staticPublishPath must be 'dist'.")
        if fe.get("buildCommand") != "npm ci && npm run build":
            errors.append("echo-frontend buildCommand must be 'npm ci && npm run build'.")
        routes = fe.get("routes") or []
        has_spa = any(
            r.get("type") == "rewrite" and r.get("source") == "/*" and r.get("destination") == "/index.html"
            for r in routes
            if isinstance(r, dict)
        )
        if not has_spa:
            errors.append("echo-frontend missing SPA rewrite rule /* -> /index.html.")
        fe_env_entries = [e for e in (fe.get("envVars") or []) if isinstance(e, dict)]
        fe_envs = [e.get("key") for e in fe_env_entries]
        if fe_envs != ["VITE_API_BASE_URL", "VITE_NEON_AUTH_URL"]:
            errors.append(
                f"echo-frontend envVars must contain only VITE_API_BASE_URL and VITE_NEON_AUTH_URL, got {fe_envs}."
            )
        for fe_entry in fe_env_entries:
            if fe_entry.get("sync") is not False or "value" in fe_entry:
                errors.append(
                    f"echo-frontend env var '{fe_entry.get('key')}' must use sync: false with no hardcoded value."
                )

    # Dockerfile checks
    df_text = dockerfile_path.read_text(encoding="utf-8")
    if "0.0.0.0" not in df_text or "${PORT:-10000}" not in df_text:
        errors.append("backend/Dockerfile must bind 0.0.0.0:${PORT:-10000}.")
    if "--workers 1" not in df_text:
        errors.append("backend/Dockerfile must run single Uvicorn worker (--workers 1) for Render Free.")
    if "setuptools" not in df_text or "constraints.txt" not in df_text:
        errors.append("backend/Dockerfile must install setuptools/wheel and pin dependencies with constraints.txt.")

    return errors


def main() -> int:
    errs = validate_render_blueprint()
    if errs:
        print("Render Blueprint validation FAILED:")
        for e in errs:
            print(f"  - {e}")
        return 1
    print("Render Blueprint & Dockerfile validation PASSED (Free tier constraints verified; nothing deployed).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
