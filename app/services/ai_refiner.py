from __future__ import annotations

from copy import deepcopy
import os
import re
from typing import Any

from app.services.ai_runtime import run_provider_fallback

HEX_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")



def _safe_css_value(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    clean = value.strip()
    if not clean:
        return fallback
    if any(token in clean.lower() for token in ["javascript:", "expression(", "url("]):
        return fallback
    return clean



def _validate_theme(theme: dict[str, Any], fallback_theme: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(fallback_theme)

    palette = theme.get("palette", {}) if isinstance(theme.get("palette"), dict) else {}
    for key in ["primary", "secondary", "accent"]:
        candidate = palette.get(key)
        if isinstance(candidate, str) and HEX_RE.match(candidate):
            merged["palette"][key] = candidate.upper()

    typography = theme.get("typography", {}) if isinstance(theme.get("typography"), dict) else {}
    for key in ["bodyFont", "headingFont"]:
        merged["typography"][key] = _safe_css_value(typography.get(key), merged["typography"][key])

    for button_key in ["buttonPrimary", "buttonSecondary"]:
        source = theme.get(button_key, {}) if isinstance(theme.get(button_key), dict) else {}
        for style_key, fallback in merged[button_key].items():
            merged[button_key][style_key] = _safe_css_value(source.get(style_key), fallback)

    return merged



def refine_theme_with_ai(raw_signals: dict[str, Any], base_theme: dict[str, Any]) -> dict[str, Any]:
    configured_provider = os.getenv("AI_PROVIDER", "off").strip().lower()
    payload, warnings, provider = run_provider_fallback(
        lambda p: p.refine_theme(raw_signals=raw_signals, base_theme=base_theme)
    )

    if payload is None:
        return {
            "theme": base_theme,
            "confidence_delta": 0.0,
            "provider": "off",
            "warnings": warnings,
            "provider_configured": configured_provider,
            "provider_used": "off",
            "provider_warnings": warnings,
            "explanations": ["AI refinement skipped."],
            "alternatives": [],
        }

    candidate_theme = payload.get("theme", {}) if isinstance(payload, dict) else {}
    validated_theme = _validate_theme(candidate_theme, base_theme)

    try:
        confidence_delta = float(payload.get("confidence_delta", 0.0))
    except Exception:
        confidence_delta = 0.0

    confidence_delta = max(-0.4, min(0.4, confidence_delta))

    explanations = payload.get("explanations", []) if isinstance(payload, dict) else []
    alternatives = payload.get("alternatives", []) if isinstance(payload, dict) else []

    return {
        "theme": validated_theme,
        "confidence_delta": confidence_delta,
        "provider": provider,
        "warnings": warnings,
        "provider_configured": configured_provider,
        "provider_used": provider,
        "provider_warnings": warnings,
        "explanations": explanations if isinstance(explanations, list) else [],
        "alternatives": alternatives if isinstance(alternatives, list) else [],
    }



def prompt_edit_email_with_ai(context: dict[str, Any], user_prompt: str) -> dict[str, Any]:
    configured_provider = os.getenv("AI_PROVIDER", "off").strip().lower()
    payload, warnings, provider = run_provider_fallback(
        lambda p: p.prompt_edit_email(context=context, user_prompt=user_prompt)
    )

    if payload is None:
        return {
            "operations": [
                {
                    "type": "note",
                    "target": "email",
                    "description": "AI provider unavailable. No structural changes applied.",
                }
            ],
            "preview_html": context.get("html", ""),
            "preview_css": context.get("css", ""),
            "warnings": warnings,
            "provider": "off",
            "provider_configured": configured_provider,
            "provider_used": "off",
            "provider_warnings": warnings,
        }

    operations = payload.get("operations", []) if isinstance(payload, dict) else []
    preview_html = payload.get("preview_html", context.get("html", "")) if isinstance(payload, dict) else context.get("html", "")
    preview_css = payload.get("preview_css", context.get("css", "")) if isinstance(payload, dict) else context.get("css", "")

    return {
        "operations": operations if isinstance(operations, list) else [],
        "preview_html": preview_html if isinstance(preview_html, str) else context.get("html", ""),
        "preview_css": preview_css if isinstance(preview_css, str) else context.get("css", ""),
        "warnings": warnings,
        "provider": provider,
        "provider_configured": configured_provider,
        "provider_used": provider,
        "provider_warnings": warnings,
        "notes": payload.get("notes", []) if isinstance(payload, dict) else [],
    }
