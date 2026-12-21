"""Export SupplyChain Guardian AI's OpenAPI 3.1 spec to docs/ and public/.

Generates SwaggerHub-ready JSON & YAML specs in `docs/` and bundled offline
fallback specs in `public/` so the in-app `/api-docs` Swagger UI works even
when the FastAPI backend is offline.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402


def build_openapi_spec() -> dict:
    spec = app.openapi()
    spec["servers"] = [
        {
            "url": "http://localhost:8000",
            "description": "Local FastAPI Development Server",
        }
    ]
    components = spec.setdefault("components", {})
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes.setdefault(
        "HTTPBearer",
        {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "JWT access token returned by POST /api/v1/auth/demo-switch. "
                "Roles: Merchandiser, Factory MD, Buying House."
            ),
        },
    )
    return spec


def write_spec(spec: dict, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "openapi.json"
    yaml_path = target_dir / "openapi.yaml"
    json_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    yaml_path.write_text(
        yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120),
        encoding="utf-8",
    )


def main() -> None:
    spec = build_openapi_spec()
    write_spec(spec, REPO_ROOT / "docs")
    write_spec(spec, REPO_ROOT / "public")
    write_spec(spec, REPO_ROOT / "swagger-portal")

    paths = spec.get("paths", {})
    op_count = sum(
        1
        for methods in paths.values()
        for m in methods.keys()
        if m.lower() in {"get", "post", "put", "patch", "delete", "options", "head"}
    )
    tag_count = len(spec.get("tags", []))
    print(f"Exported OpenAPI {spec.get('openapi')} spec: {op_count} operations, {tag_count} tags")
    print(f"  - {REPO_ROOT / 'docs' / 'openapi.json'}")
    print(f"  - {REPO_ROOT / 'docs' / 'openapi.yaml'}")
    print(f"  - {REPO_ROOT / 'public' / 'openapi.json'}")
    print(f"  - {REPO_ROOT / 'public' / 'openapi.yaml'}")
    print(f"  - {REPO_ROOT / 'swagger-portal' / 'openapi.json'}")
    print(f"  - {REPO_ROOT / 'swagger-portal' / 'openapi.yaml'}")


if __name__ == "__main__":
    main()
