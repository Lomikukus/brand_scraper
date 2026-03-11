from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
import os
import re
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from app.services.ai_refiner import refine_theme_with_ai
from app.services.scrape_sessions import ScrapeSessionManager

HEX_PATTERN = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}\b")
RGB_PATTERN = re.compile(r"rgba?\([^\)]*\)")
FONT_SPLIT = re.compile(r"\s*,\s*")
CSS_FONT_PATTERN = re.compile(r"font-family\s*:\s*([^;}{]+)", flags=re.IGNORECASE)
CSS_VAR_PATTERN = re.compile(r"--([A-Za-z0-9_-]+)\s*:\s*([^;}{]+)")

SESSION_MANAGER = ScrapeSessionManager()


@dataclass
class ScrapeFailure(Exception):
    code: str
    message: str


def _is_valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def _ensure_playwright_runtime_ready() -> None:
    runtime_error = os.getenv("PLAYWRIGHT_RUNTIME_ERROR", "").strip()
    if runtime_error:
        raise ScrapeFailure(
            "playwright_runtime_error",
            (
                "Bundled browser runtime is unavailable. "
                f"{runtime_error} Please restart the app or rebuild the package."
            ),
        )


def _normalize_font(font_value: str) -> str:
    if not font_value:
        return ""
    return FONT_SPLIT.split(font_value)[0].strip().strip("\"'")


def _top_values(values: list[str], limit: int = 8) -> list[str]:
    cleaned = [value for value in values if value]
    counter = Counter(cleaned)
    return [item for item, _ in counter.most_common(limit)]


def _is_neutral_color(color: str) -> bool:
    normalized = color.upper()
    return normalized in {
        "#FFF",
        "#FFFFFF",
        "#F5F5F5",
        "#EEEEEE",
        "#DDD",
        "#000",
        "#111111",
        "#222222",
        "#333333",
    }


def _default_theme(url: str) -> dict[str, Any]:
    return {
        "palette": {"primary": "#0A84FF", "secondary": "#111111", "accent": "#F5F5F5", "all": ["#0A84FF", "#111111", "#F5F5F5"]},
        "typography": {"bodyFont": "Arial", "headingFont": "Arial", "all": ["Arial"]},
        "buttonPrimary": {
            "background": "#0A84FF",
            "textColor": "#FFFFFF",
            "borderRadius": "6px",
            "padding": "12px 20px",
            "border": "none",
            "iconChar": "",
            "iconPlacement": "right",
            "iconImage": "",
            "iconSvgDataUri": "",
        },
        "buttonSecondary": {
            "background": "transparent",
            "textColor": "#0A84FF",
            "borderRadius": "6px",
            "padding": "12px 20px",
            "border": "1px solid #0A84FF",
            "iconChar": "",
            "iconPlacement": "right",
            "iconImage": "",
            "iconSvgDataUri": "",
        },
        "sourceMeta": {"url": url, "engine": "default", "warnings": ["Using fallback theme."], "logoUrl": None},
    }


def _extract_hex_and_fonts_from_css(css_text: str) -> tuple[list[str], list[str], list[dict[str, str]]]:
    colors = HEX_PATTERN.findall(css_text) + RGB_PATTERN.findall(css_text)
    fonts = [match.strip() for match in CSS_FONT_PATTERN.findall(css_text)]
    tokens: list[dict[str, str]] = []
    for name, value in CSS_VAR_PATTERN.findall(css_text):
        val = value.strip()
        if HEX_PATTERN.search(val) or RGB_PATTERN.search(val):
            tokens.append({"name": name, "value": val})
    return colors, fonts, tokens


def _extract_button_from_inline_style(style: str) -> dict[str, str]:
    def _find(prop: str, default: str) -> str:
        match = re.search(rf"{prop}\s*:\s*([^;]+)", style, flags=re.IGNORECASE)
        return match.group(1).strip() if match else default

    return {
        "background": _find("background(?:-color)?", "#0A84FF"),
        "textColor": _find("color", "#FFFFFF"),
        "borderRadius": _find("border-radius", "6px"),
        "padding": _find("padding", "12px 20px"),
        "border": _find("border", "none"),
    }


def _svg_to_data_uri(svg_markup: str) -> str:
    if not svg_markup:
        return ""
    compact = re.sub(r">\s+<", "><", svg_markup.strip())
    return f"data:image/svg+xml;utf8,{quote(compact)}"


def _extract_button_profile(element: Any, base_url: str) -> dict[str, Any]:
    style = element.get("style", "") if hasattr(element, "get") else ""
    profile: dict[str, Any] = {
        **_extract_button_from_inline_style(style or ""),
        "iconChar": "",
        "iconPlacement": "right",
        "iconImage": "",
        "iconSvgDataUri": "",
    }

    text = ""
    if hasattr(element, "get_text"):
        text = (element.get_text(" ", strip=True) or "").strip()

    arrow_chars = ["→", "➜", "➝", "➞", "➤", "⇢", "⟶", "»"]
    for ch in arrow_chars:
        if text.endswith(ch):
            profile["iconChar"] = ch
            profile["iconPlacement"] = "right"
            break
        if text.startswith(ch):
            profile["iconChar"] = ch
            profile["iconPlacement"] = "left"
            break

    svg = element.find("svg") if hasattr(element, "find") else None
    if svg is not None:
        profile["iconSvgDataUri"] = _svg_to_data_uri(str(svg))
        profile["iconPlacement"] = "right"

    icon_img = element.find("img", src=True) if hasattr(element, "find") else None
    if icon_img and icon_img.get("src"):
        profile["iconImage"] = urljoin(base_url, icon_img.get("src"))
        profile["iconPlacement"] = "right"

    return profile


def _score_logo_candidate(url: str, source: str, context: str = "") -> float:
    score = 0.45
    lowered_url = url.lower()
    lowered_context = context.lower()

    if source == "logo_selector":
        score += 0.4
    elif source == "header":
        score += 0.32
    elif source == "og_image":
        score += 0.15
    elif source == "favicon":
        score -= 0.1

    for term in ["logo", "brand", "wordmark"]:
        if term in lowered_url:
            score += 0.2
            break

    for bad in ["testimonial", "customer", "client", "partner", "case-study", "sponsor", "ferrari"]:
        if bad in lowered_context or bad in lowered_url:
            score -= 0.35
            break

    name = PurePosixPath(lowered_url).name
    if name.count("-") >= 4 or name.count("_") >= 4:
        score -= 0.08

    return max(0.0, min(0.99, score))


def _rank_logo_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dedup: dict[str, dict[str, Any]] = {}
    for item in candidates:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url:
            continue
        source = item.get("source", "unknown")
        context = item.get("context", "")
        score = item.get("score")
        if not isinstance(score, (int, float)):
            score = _score_logo_candidate(url, str(source), str(context))
        entry = {"url": url, "source": str(source), "score": round(float(score), 3)}
        prev = dedup.get(url)
        if prev is None or entry["score"] > prev["score"]:
            dedup[url] = entry
    return sorted(dedup.values(), key=lambda x: x["score"], reverse=True)


def _extract_static_signals(url: str, timeout_s: int = 12) -> dict[str, Any]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )
    }

    try:
        response = requests.get(url, timeout=timeout_s, headers=headers)
    except requests.Timeout as exc:
        raise ScrapeFailure("timeout", "The page request timed out.") from exc
    except requests.RequestException as exc:
        raise ScrapeFailure("network_error", "Unable to fetch the target URL.") from exc

    if response.status_code in {401, 403}:
        raise ScrapeFailure("blocked", "Target website denied access.")
    if response.status_code >= 400:
        raise ScrapeFailure("http_error", f"Target returned HTTP {response.status_code}.")

    soup = BeautifulSoup(response.text, "html.parser")

    colors: list[str] = []
    fonts: list[str] = []
    tokens: list[dict[str, str]] = []
    buttons: list[dict[str, str]] = []
    meta_colors: list[str] = []
    logo_candidates: list[dict[str, Any]] = []

    style_tags = "\n".join(style.get_text(" ", strip=True) for style in soup.find_all("style"))
    c, f, t = _extract_hex_and_fonts_from_css(style_tags)
    colors.extend(c)
    fonts.extend(f)
    tokens.extend(t)

    inline_styles = "\n".join(element.get("style", "") for element in soup.find_all(attrs={"style": True}))
    colors.extend(HEX_PATTERN.findall(inline_styles))
    colors.extend(RGB_PATTERN.findall(inline_styles))

    for element in soup.find_all(attrs={"style": True}):
        style = element.get("style", "")
        font_match = re.search(r"font-family\s*:\s*([^;]+)", style, flags=re.IGNORECASE)
        if font_match:
            fonts.append(font_match.group(1).strip())

    for element in soup.select("button, a[role='button'], a.btn, a.button, input[type='button']")[:8]:
        buttons.append(_extract_button_profile(element, url))

    for link in soup.select("link[rel='stylesheet'][href]")[:12]:
        href = link.get("href")
        if not href:
            continue
        css_url = urljoin(url, href)
        try:
            css_resp = requests.get(css_url, timeout=timeout_s, headers=headers)
            if css_resp.status_code >= 400:
                continue
            c2, f2, t2 = _extract_hex_and_fonts_from_css(css_resp.text)
            colors.extend(c2)
            fonts.extend(f2)
            tokens.extend(t2)
        except requests.RequestException:
            continue

    for meta in soup.select('meta[name="theme-color"], meta[property="og:color"], meta[name="msapplication-TileColor"]'):
        content = (meta.get("content") or "").strip()
        if content:
            meta_colors.append(content)
            colors.append(content)

    favicon = None
    icon = soup.select_one('link[rel="icon"], link[rel="shortcut icon"]')
    if icon and icon.get("href"):
        favicon = urljoin(url, icon["href"])

    logo_selectors = [
        ("img[id*='logo' i]", "logo_selector"),
        ("img[class*='logo' i]", "logo_selector"),
        ("img[alt*='logo' i]", "logo_selector"),
        ("img[aria-label*='logo' i]", "logo_selector"),
        ("header img", "header"),
        ("nav img", "header"),
    ]
    for selector, source in logo_selectors:
        for img in soup.select(selector)[:4]:
            src = (img.get("src") or img.get("data-src") or "").strip()
            if src:
                cls = " ".join(img.get("class", [])) if isinstance(img.get("class", []), list) else str(img.get("class", ""))
                parent_cls = ""
                if img.parent is not None:
                    raw_parent_cls = img.parent.get("class", [])
                    if isinstance(raw_parent_cls, list):
                        parent_cls = " ".join(raw_parent_cls)
                    else:
                        parent_cls = str(raw_parent_cls or "")
                parent_context = " ".join(part for part in [cls, img.get("id") or "", parent_cls] if part)
                logo_candidates.append(
                    {
                        "url": urljoin(url, src),
                        "source": source,
                        "context": str(parent_context),
                    }
                )

    og_image = soup.select_one('meta[property="og:image"], meta[name="og:image"]')
    if og_image:
        og_value = (og_image.get("content") or "").strip()
        if og_value:
            logo_candidates.append({"url": urljoin(url, og_value), "source": "og_image", "context": ""})
    if favicon:
        logo_candidates.append({"url": favicon, "source": "favicon", "context": ""})

    ranked_logos = _rank_logo_candidates(logo_candidates)

    return {
        "engine": "requests_bs4",
        "colors": colors,
        "fonts": fonts,
        "tokens": tokens,
        "buttons": buttons,
        "meta_colors": meta_colors,
        "favicon": favicon,
        "logo_candidates": ranked_logos,
        "logo_url": ranked_logos[0]["url"] if ranked_logos else None,
    }


def _merge_signals(headed: dict[str, Any] | None, static: dict[str, Any] | None) -> dict[str, Any]:
    colors: list[str] = []
    fonts: list[str] = []
    buttons: list[dict[str, str]] = []
    tokens: list[dict[str, str]] = []
    meta_colors: list[str] = []
    logos: list[dict[str, Any]] = []

    for source in [headed, static]:
        if not source:
            continue
        colors.extend(source.get("colors", []))
        fonts.extend(source.get("fonts", []))
        buttons.extend(source.get("buttons", []))
        tokens.extend(source.get("tokens", []))
        meta_colors.extend(source.get("meta_colors", []))
        source_logos = source.get("logo_candidates", [])
        if isinstance(source_logos, list):
            for candidate in source_logos:
                if isinstance(candidate, dict):
                    logos.append(candidate)
                elif isinstance(candidate, str):
                    logos.append({"url": candidate, "source": "unknown", "context": ""})
        logo_url = source.get("logo_url")
        if isinstance(logo_url, str) and logo_url:
            logos.append({"url": logo_url, "source": "selected", "context": ""})

    ranked_logos = _rank_logo_candidates(logos)

    return {
        "colors": colors,
        "fonts": fonts,
        "buttons": buttons,
        "tokens": tokens,
        "meta_colors": meta_colors,
        "logos": ranked_logos,
    }


def _build_base_theme(url: str, raw_signals: dict[str, Any]) -> dict[str, Any]:
    all_colors = [c.upper() for c in raw_signals.get("colors", []) if isinstance(c, str)]
    all_fonts = [_normalize_font(f) for f in raw_signals.get("fonts", []) if isinstance(f, str)]

    color_ranked = _top_values(all_colors, limit=12)
    font_ranked = _top_values(all_fonts, limit=6)

    non_neutral = [c for c in color_ranked if not _is_neutral_color(c)]
    primary = non_neutral[0] if non_neutral else (color_ranked[0] if color_ranked else "#0A84FF")
    secondary = color_ranked[0] if color_ranked else "#111111"
    accent = non_neutral[1] if len(non_neutral) > 1 else (color_ranked[1] if len(color_ranked) > 1 else "#F5F5F5")

    button_candidates = raw_signals.get("buttons", [])
    primary_button = None
    secondary_button = None
    if isinstance(button_candidates, list) and button_candidates:
        ranked = sorted(
            [b for b in button_candidates if isinstance(b, dict)],
            key=lambda b: float(b.get("area", 0)) if str(b.get("area", "")).replace(".", "", 1).isdigit() else 0,
            reverse=True,
        )
        if ranked:
            primary_button = ranked[0]
        if len(ranked) > 1:
            secondary_button = ranked[1]

    logos = [logo for logo in raw_signals.get("logos", []) if isinstance(logo, dict)]
    logo_url = logos[0].get("url") if logos else None

    return {
        "palette": {
            "primary": primary,
            "secondary": secondary,
            "accent": accent,
            "all": color_ranked[:6],
        },
        "typography": {
            "bodyFont": font_ranked[0] if font_ranked else "Arial",
            "headingFont": font_ranked[1] if len(font_ranked) > 1 else (font_ranked[0] if font_ranked else "Arial"),
            "all": font_ranked[:4],
        },
        "buttonPrimary": {
            "background": primary,
            "textColor": "#FFFFFF",
            "borderRadius": "6px",
            "padding": "12px 20px",
            "border": "none",
            **(primary_button or {}),
        },
        "buttonSecondary": {
            "background": "transparent",
            "textColor": primary,
            "borderRadius": "6px",
            "padding": "12px 20px",
            "border": f"1px solid {primary}",
            **(secondary_button or {}),
        },
        "sourceMeta": {"url": url, "engine": "deterministic", "warnings": [], "logoUrl": logo_url},
    }


def _calculate_confidence(raw_signals: dict[str, Any], engine_chain: list[str]) -> float:
    score = 0.35
    if "playwright_headed" in engine_chain:
        score += 0.25
    color_count = len(raw_signals.get("colors", []))
    font_count = len(raw_signals.get("fonts", []))
    button_count = len(raw_signals.get("buttons", []))
    token_count = len(raw_signals.get("tokens", []))

    score += min(0.2, color_count / 500)
    score += min(0.1, font_count / 80)
    score += min(0.1, button_count / 8)
    score += min(0.1, token_count / 20)
    return max(0.0, min(0.98, score))


def _quality_gate(raw_signals: dict[str, Any], confidence: float) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if confidence < 0.55:
        reasons.append("low_confidence")
    if len(raw_signals.get("colors", [])) < 8:
        reasons.append("insufficient_colors")
    if len(raw_signals.get("fonts", [])) < 2:
        reasons.append("insufficient_fonts")
    if len(raw_signals.get("buttons", [])) < 1 and len(raw_signals.get("tokens", [])) < 2:
        reasons.append("weak_cta_or_tokens")
    return (len(reasons) == 0), reasons


def _compact_ai_signals(raw_signals: dict[str, Any]) -> dict[str, Any]:
    colors = [str(c).upper() for c in raw_signals.get("colors", []) if isinstance(c, str)]
    fonts = [_normalize_font(str(f)) for f in raw_signals.get("fonts", []) if isinstance(f, str)]
    buttons = [b for b in raw_signals.get("buttons", []) if isinstance(b, dict)]
    tokens = [t for t in raw_signals.get("tokens", []) if isinstance(t, dict)]
    logos = [l for l in raw_signals.get("logos", []) if isinstance(l, dict)]
    return {
        "colors": _top_values(colors, 24),
        "fonts": _top_values(fonts, 10),
        "buttons": buttons[:4],
        "tokens": tokens[:20],
        "logos": logos[:10],
    }


def _compose_result(
    *,
    url: str,
    headed_data: dict[str, Any] | None,
    static_data: dict[str, Any] | None,
    warnings: list[str],
    engine_chain: list[str],
) -> dict[str, Any]:
    if not headed_data and not static_data:
        theme = _default_theme(url)
        theme["sourceMeta"]["warnings"] = warnings
        return {
            "theme": theme,
            "confidence": 0.2,
            "evidence": {"colors": [], "fonts": [], "buttons": [], "tokens": [], "logos": []},
            "engine_chain": ["default"],
            "warnings": warnings,
            "meta": {
                **theme["sourceMeta"],
                "provider_configured": "off",
                "provider_used": "off",
                "provider_warnings": [],
            },
            "raw_signals": {"colors": [], "fonts": [], "buttons": [], "tokens": [], "meta_colors": [], "logos": []},
            "logo_candidates": [],
            "selected_logo_url": None,
        }

    raw_signals = _merge_signals(headed_data, static_data)
    base_theme = _build_base_theme(url, raw_signals)

    ai_refined = refine_theme_with_ai(_compact_ai_signals(raw_signals), base_theme)
    final_theme = ai_refined.get("theme", base_theme)
    confidence = _calculate_confidence(raw_signals, engine_chain) + float(ai_refined.get("confidence_delta", 0.0))
    confidence = max(0.0, min(0.99, confidence))

    ai_provider_used = ai_refined.get("provider_used", ai_refined.get("provider", "off"))
    ai_provider_configured = ai_refined.get("provider_configured", "off")
    if ai_provider_used != "off":
        engine_chain = [*engine_chain, "ai_refiner"]
    provider_warnings = ai_refined.get("provider_warnings", ai_refined.get("warnings", []))
    warnings.extend(provider_warnings)

    existing_meta = final_theme.get("sourceMeta", {}) if isinstance(final_theme.get("sourceMeta"), dict) else {}
    logo_url = existing_meta.get("logoUrl")
    if not isinstance(logo_url, str) or not logo_url:
        logos = raw_signals.get("logos", [])
        if isinstance(logos, list) and logos and isinstance(logos[0], dict):
            logo_url = logos[0].get("url")
        else:
            logo_url = None

    final_theme["sourceMeta"] = {
        "url": url,
        "engine": engine_chain[-1] if engine_chain else "deterministic",
        "warnings": warnings,
        "aiProvider": ai_provider_used,
        "logoUrl": logo_url,
    }

    evidence = {
        "colors": _top_values([str(c).upper() for c in raw_signals.get("colors", [])], 10),
        "fonts": _top_values([_normalize_font(str(f)) for f in raw_signals.get("fonts", [])], 6),
        "buttons": raw_signals.get("buttons", [])[:4],
        "tokens": raw_signals.get("tokens", [])[:10],
        "logos": raw_signals.get("logos", [])[:5],
    }

    return {
        "theme": final_theme,
        "confidence": confidence,
        "evidence": evidence,
        "engine_chain": engine_chain,
        "warnings": warnings,
        "meta": {
            "url": url,
            "provider": ai_provider_used,
            "provider_configured": ai_provider_configured,
            "provider_used": ai_provider_used,
            "provider_warnings": provider_warnings,
            "explanations": ai_refined.get("explanations", []),
            "alternatives": ai_refined.get("alternatives", []),
        },
        "raw_signals": raw_signals,
        "logo_candidates": raw_signals.get("logos", [])[:12],
        "selected_logo_url": logo_url,
    }


def start_scrape_session(url: str) -> dict[str, Any]:
    if not _is_valid_url(url):
        raise ScrapeFailure("invalid_url", "Please provide a valid HTTP/HTTPS URL.")
    _ensure_playwright_runtime_ready()
    return SESSION_MANAGER.start(url)


def scrape_session_status(session_id: str) -> dict[str, Any]:
    status = SESSION_MANAGER.status(session_id)
    if not status.get("ok") and status.get("error") == "session_not_found":
        return {
            "state": "failed",
            "reason": "session_not_found",
            "instructions": "Session expired. Start scraping again.",
            "error": "Scrape session not found or already closed.",
            "session_meta": {
                "state": "failed",
                "phase": "expired",
                "auto_capture_attempts": 0,
                "max_auto_capture_attempts": 0,
                "awaiting_reason": "session_not_found",
                "cooldown_ms": 0,
                "cookie_attempted": False,
                "cookie_clicked_count": 0,
            },
        }

    consumed = SESSION_MANAGER.consume_if_done(session_id)
    if consumed is None and status.get("cached") and status.get("state") in {"auto_captured", "captured", "failed", "cancelled"}:
        consumed = status
    if consumed is not None:
        if not consumed.get("ok"):
            terminal_state = str(consumed.get("state") or "failed")
            return {
                "state": terminal_state if terminal_state in {"failed", "cancelled"} else "failed",
                "reason": consumed.get("error", "session_ended"),
                "instructions": "Scrape session ended before a valid capture payload was produced.",
                "error": consumed.get("error", "session_ended"),
                "session_meta": consumed.get("session_meta", {}),
            }

        headed_signals = consumed["result"]
        url = headed_signals.get("page_url", "https://captured.local")
        warnings: list[str] = []
        static_data: dict[str, Any] | None = None
        try:
            if _is_valid_url(url):
                static_data = _extract_static_signals(url)
        except ScrapeFailure:
            static_data = None

        session_meta = consumed.get("session_meta", {})
        if isinstance(session_meta, dict):
            session_meta = {**session_meta, "phase": "ai_refine"}
        result = _compose_result(
            url=url,
            headed_data=headed_signals,
            static_data=static_data,
            warnings=warnings,
            engine_chain=["playwright_headed"],
        )
        result["interaction_completed"] = True
        if isinstance(session_meta, dict):
            result["session_meta"] = {**session_meta, "phase": "applying_theme"}
        else:
            result["session_meta"] = consumed.get("session_meta", {})
        return {
            "state": consumed.get("state", "captured"),
            "result": result,
            "session_meta": result.get("session_meta", {}),
        }

    return {
        "state": status.get("state", "loading"),
        "reason": status.get("reason", ""),
        "instructions": status.get("instructions", ""),
        "error": status.get("error"),
        "session_meta": status.get("session_meta", {}),
    }


def capture_scrape_session(session_id: str) -> dict[str, Any]:
    capture = SESSION_MANAGER.capture(session_id)
    if not capture.get("ok"):
        raise ScrapeFailure("capture_failed", capture.get("error", "Could not capture session."))

    consumed = SESSION_MANAGER.consume_if_done(session_id)
    if consumed is None or not consumed.get("ok"):
        raise ScrapeFailure("capture_failed", "Session finished without capture payload.")

    headed_signals = consumed["result"]
    url = headed_signals.get("page_url", "https://captured.local")
    static_data: dict[str, Any] | None = None
    try:
        if _is_valid_url(url):
            static_data = _extract_static_signals(url)
    except ScrapeFailure:
        static_data = None

    session_meta = consumed.get("session_meta", {})
    if isinstance(session_meta, dict):
        session_meta = {**session_meta, "phase": "ai_refine"}
    result = _compose_result(
        url=url,
        headed_data=headed_signals,
        static_data=static_data,
        warnings=[],
        engine_chain=["playwright_headed"],
    )
    result["interaction_completed"] = True
    if isinstance(session_meta, dict):
        result["session_meta"] = {**session_meta, "phase": "applying_theme"}
    else:
        result["session_meta"] = consumed.get("session_meta", {})
    return result


def cancel_scrape_session(session_id: str) -> bool:
    return SESSION_MANAGER.close(session_id)


def scrape_styles(url: str) -> dict[str, Any]:
    if not _is_valid_url(url):
        raise ScrapeFailure("invalid_url", "Please provide a valid HTTP/HTTPS URL.")

    session = start_scrape_session(url)
    return {
        "needs_interaction": True,
        "session_id": session["session_id"],
        "mode": session["mode"],
        "reason": "headed_first",
        "next_action": "Wait for auto-capture or click Complete Capture after login/challenge.",
        "instructions": session["instructions"],
        "warnings": [],
        "session_meta": {
            "state": "loading",
            "phase": "opening_browser",
            "auto_capture_attempts": 0,
            "max_auto_capture_attempts": 5,
            "awaiting_reason": "",
            "cooldown_ms": 0,
            "cookie_attempted": False,
            "cookie_clicked_count": 0,
        },
    }
