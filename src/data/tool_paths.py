"""PC-independent resolution of external tool paths via env vars, .env, and PATH."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _read_dotenv(dotenv_path: Path) -> dict[str, str]:
    """Parses simple KEY=VALUE pairs from a local .env file."""
    if not dotenv_path.is_file():
        return {}
    entries: dict[str, str] = {}
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        entries[key.strip()] = value.strip().strip('"').strip("'")
    return entries


def resolve_tool_path(
    env_var: str,
    executable_name: str,
    return_parent: bool = False,
) -> Path:
    """Resolves an external tool path via environment variable, .env, or PATH."""
    raw = os.environ.get(env_var) or _read_dotenv(_PROJECT_ROOT / ".env").get(env_var)
    if raw:
        return Path(raw).expanduser()

    found = shutil.which(executable_name)
    if found:
        resolved = Path(found).resolve()
        return resolved.parent if return_parent else resolved

    raise FileNotFoundError(
        f"Could not locate '{executable_name}'. Set {env_var} in your environment "
        "or .env (see .env.example), or add it to PATH."
    )
