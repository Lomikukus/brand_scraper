from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import json
import sys
import uuid
from typing import Any



def _library_path() -> Path:
    root = Path.home() / ".ai_email_builder"
    root.mkdir(parents=True, exist_ok=True)
    return root / "themes.json"



def _load() -> list[dict[str, Any]]:
    path = _library_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except Exception:
        pass
    return []



def _save(items: list[dict[str, Any]]) -> None:
    path = _library_path()
    path.write_text(json.dumps(items, indent=2), encoding="utf-8")



def list_themes() -> list[dict[str, Any]]:
    return _load()



def save_theme(name: str, theme: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    items = _load()
    entry = {
        "id": str(uuid.uuid4()),
        "name": (name or "Untitled Theme").strip() or "Untitled Theme",
        "theme": theme,
        "metadata": {
            **(metadata or {}),
            "created_at": datetime.now(UTC).isoformat(),
        },
    }
    items.append(entry)
    _save(items)
    return entry



def apply_theme(theme_id: str) -> dict[str, Any] | None:
    for item in _load():
        if item.get("id") == theme_id:
            return item
    return None



def rename_theme(theme_id: str, name: str) -> bool:
    items = _load()
    updated = False
    for item in items:
        if item.get("id") == theme_id:
            item["name"] = (name or "Untitled Theme").strip() or "Untitled Theme"
            updated = True
            break
    if updated:
        _save(items)
    return updated



def delete_theme(theme_id: str) -> bool:
    items = _load()
    next_items = [item for item in items if item.get("id") != theme_id]
    if len(next_items) == len(items):
        return False
    _save(next_items)
    return True
