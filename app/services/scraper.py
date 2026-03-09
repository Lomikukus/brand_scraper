from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import urljoin, urlparse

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
        },
        "buttonSecondary": {
            "background": "transparent",
            "textColor": "#0A84FF",
            "borderRadius": "6px",
            "padding": "12px 20px",
            "border": "1px solid #0A84FF",
        },
        "sourceMeta": {"url": url, "engine": "default", "warnings": ["Using fallback theme."]},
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


def _extract_signals_from_page(page: Any) -> dict[str, Any]:
    script = """
    () => {
      const toHex = (color) => {
        if (!color) return '';
        if (color.startsWith('#')) return color;
        const m = color.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/i);
        if (!m) return '';
        return '#' + [m[1], m[2], m[3]].map(v => Number(v).toString(16).padStart(2, '0')).join('').toUpperCase();
      };

      const colors = [];
      const fonts = [];
      const buttons = [];
      const elements = Array.from(document.querySelectorAll('*')).slice(0, 1500);
      for (const el of elements) {
        const cs = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        const aboveFold = rect.top <= window.innerHeight;
        const weight = aboveFold ? 3 : 1;
        const bg = toHex(cs.backgroundColor);
        const fg = toHex(cs.color);
        for (let i = 0; i < weight; i++) {
          if (bg) colors.push(bg);
          if (fg) colors.push(fg);
          if (cs.fontFamily) fonts.push(cs.fontFamily);
        }
      }

      const cta = document.querySelectorAll("button, a[role='button'], a.btn, a.button, input[type='button']");
      Array.from(cta).slice(0, 10).forEach((btn) => {
        const bs = window.getComputedStyle(btn);
        buttons.push({
          background: toHex(bs.backgroundColor) || bs.backgroundColor,
          textColor: toHex(bs.color) || bs.color,
          borderRadius: bs.borderRadius,
          padding: bs.padding,
          border: bs.border,
          area: Math.max(1, btn.getBoundingClientRect().width * btn.getBoundingClientRect().height),
        });
      });

      const tokens = [];
      try {
        const rootStyle = window.getComputedStyle(document.documentElement);
        for (let i = 0; i < rootStyle.length; i++) {
          const key = rootStyle[i];
          if (key.startsWith('--')) {
            const val = rootStyle.getPropertyValue(key).trim();
            if (val && (val.includes('#') || val.includes('rgb'))) {
              tokens.push({name: key.slice(2), value: val});
            }
          }
        }
      } catch(e) {}

      return { colors, fonts, buttons, tokens };
    }
    """

    result = page.evaluate(script)
    if not isinstance(result, dict):
        raise ScrapeFailure("playwright_error", "Playwright returned invalid extraction payload.")

    return {
        "engine": "playwright",
        "colors": result.get("colors", []),
        "fonts": result.get("fonts", []),
        "buttons": result.get("buttons", []),
        "tokens": result.get("tokens", []),
        "meta_colors": [],
        "favicon": None,
    }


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

    for element in soup.select("button, a[role='button'], a.btn, a.button, input[type='button']")[:6]:
        style = element.get("style", "")
        if style:
            buttons.append(_extract_button_from_inline_style(style))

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

    return {
        "engine": "requests_bs4",
        "colors": colors,
        "fonts": fonts,
        "tokens": tokens,
        "buttons": buttons,
        "meta_colors": meta_colors,
        "favicon": favicon,
    }


def _playwright_signals(url: str, timeout_ms: int = 15000, headless: bool = True) -> dict[str, Any]:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless, args=["--disable-blink-features=AutomationControlled"])
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1440, "height": 900},
            )
            page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            page.wait_for_timeout(900)
            result = _extract_signals_from_page(page)
            browser.close()
            return result
    except PlaywrightError as exc:
        msg = str(exc).lower()
        if "executable doesn't exist" in msg or "browser has not been found" in msg:
            raise ScrapeFailure("browser_missing", "Playwright Chromium is not installed.") from exc
        if "timeout" in msg:
            raise ScrapeFailure("timeout", "The page timed out during JS rendering.") from exc
        if "net::" in msg or "dns" in msg:
            raise ScrapeFailure("network_error", "Unable to reach target URL.") from exc
        if "blocked" in msg or "forbidden" in msg or "challenge" in msg:
            raise ScrapeFailure("blocked", "The target appears to block browser automation.") from exc
        raise ScrapeFailure("playwright_error", "Browser-based style extraction failed.") from exc


def _merge_signals(playwright: dict[str, Any] | None, static: dict[str, Any] | None) -> dict[str, Any]:
    colors: list[str] = []
    fonts: list[str] = []
    buttons: list[dict[str, str]] = []
    tokens: list[dict[str, str]] = []
    meta_colors: list[str] = []

    for source in [playwright, static]:
        if not source:
            continue
        colors.extend(source.get("colors", []))
        fonts.extend(source.get("fonts", []))
        buttons.extend(source.get("buttons", []))
        tokens.extend(source.get("tokens", []))
        meta_colors.extend(source.get("meta_colors", []))

    return {
        "colors": colors,
        "fonts": fonts,
        "buttons": buttons,
        "tokens": tokens,
        "meta_colors": meta_colors,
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
        "sourceMeta": {"url": url, "engine": "deterministic", "warnings": []},
    }


def _calculate_confidence(raw_signals: dict[str, Any], engine_chain: list[str]) -> float:
    score = 0.35
    if "playwright" in engine_chain:
        score += 0.2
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


def _compose_result(
    *,
    url: str,
    playwright_data: dict[str, Any] | None,
    static_data: dict[str, Any] | None,
    warnings: list[str],
    engine_chain: list[str],
) -> dict[str, Any]:
    if not playwright_data and not static_data:
        theme = _default_theme(url)
        theme["sourceMeta"]["warnings"] = warnings
        return {
            "theme": theme,
            "confidence": 0.2,
            "evidence": {"colors": [], "fonts": [], "buttons": [], "tokens": []},
            "engine_chain": ["default"],
            "warnings": warnings,
            "meta": theme["sourceMeta"],
            "raw_signals": {"colors": [], "fonts": [], "buttons": [], "tokens": [], "meta_colors": []},
        }

    raw_signals = _merge_signals(playwright_data, static_data)
    base_theme = _build_base_theme(url, raw_signals)

    ai_refined = refine_theme_with_ai(raw_signals, base_theme)
    final_theme = ai_refined.get("theme", base_theme)
    confidence = _calculate_confidence(raw_signals, engine_chain) + float(ai_refined.get("confidence_delta", 0.0))
    confidence = max(0.0, min(0.99, confidence))

    ai_provider = ai_refined.get("provider", "off")
    if ai_provider != "off":
        engine_chain = [*engine_chain, "ai_refiner"]
    warnings.extend(ai_refined.get("warnings", []))

    final_theme["sourceMeta"] = {
        "url": url,
        "engine": engine_chain[-1] if engine_chain else "deterministic",
        "warnings": warnings,
        "aiProvider": ai_provider,
    }

    evidence = {
        "colors": _top_values([str(c).upper() for c in raw_signals.get("colors", [])], 10),
        "fonts": _top_values([_normalize_font(str(f)) for f in raw_signals.get("fonts", [])], 6),
        "buttons": raw_signals.get("buttons", [])[:4],
        "tokens": raw_signals.get("tokens", [])[:10],
    }

    return {
        "theme": final_theme,
        "confidence": confidence,
        "evidence": evidence,
        "engine_chain": engine_chain,
        "warnings": warnings,
        "meta": {
            "url": url,
            "provider": ai_provider,
            "explanations": ai_refined.get("explanations", []),
            "alternatives": ai_refined.get("alternatives", []),
        },
        "raw_signals": raw_signals,
    }


def start_scrape_session(url: str) -> dict[str, Any]:
    if not _is_valid_url(url):
        raise ScrapeFailure("invalid_url", "Please provide a valid HTTP/HTTPS URL.")
    return SESSION_MANAGER.start(url)


def capture_scrape_session(session_id: str) -> dict[str, Any]:
    entry = SESSION_MANAGER.get(session_id)
    if not entry:
        raise ScrapeFailure("session_not_found", "Scrape session not found or already closed.")

    warnings: list[str] = []
    engine_chain: list[str] = []

    try:
        entry.page.wait_for_timeout(800)
        headed_signals = _extract_signals_from_page(entry.page)
        engine_chain.append("playwright_headed")
    except Exception as exc:
        raise ScrapeFailure("capture_failed", f"Headed capture failed: {exc}") from exc

    static_data: dict[str, Any] | None = None
    try:
        static_data = _extract_static_signals(entry.page.url)
        engine_chain.append("requests_bs4")
    except ScrapeFailure as exc:
        warnings.append(f"HTTP fallback failed ({exc.code}): {exc.message}")

    SESSION_MANAGER.close(session_id)

    result = _compose_result(
        url=entry.page.url,
        playwright_data=headed_signals,
        static_data=static_data,
        warnings=warnings,
        engine_chain=engine_chain,
    )
    result["interaction_completed"] = True
    return result


def cancel_scrape_session(session_id: str) -> bool:
    return SESSION_MANAGER.close(session_id)


def scrape_styles(url: str) -> dict[str, Any]:
    if not _is_valid_url(url):
        raise ScrapeFailure("invalid_url", "Please provide a valid HTTP/HTTPS URL.")

    warnings: list[str] = []
    engine_chain: list[str] = []

    playwright_data: dict[str, Any] | None = None
    static_data: dict[str, Any] | None = None

    blocked_or_failed = False
    try:
        playwright_data = _playwright_signals(url, headless=True)
        engine_chain.append("playwright")
    except ScrapeFailure as exc:
        blocked_or_failed = True
        warnings.append("Headless extraction failed; evaluating headed fallback.")
        warnings.append(f"Playwright error ({exc.code}): {exc.message}")

    try:
        static_data = _extract_static_signals(url)
        engine_chain.append("requests_bs4")
    except ScrapeFailure as exc:
        warnings.append(f"HTTP fallback failed ({exc.code}): {exc.message}")

    result = _compose_result(
        url=url,
        playwright_data=playwright_data,
        static_data=static_data,
        warnings=warnings,
        engine_chain=engine_chain,
    )

    good_quality, reasons = _quality_gate(result.get("raw_signals", {}), float(result.get("confidence", 0.0)))
    if good_quality and not blocked_or_failed:
        return result

    if blocked_or_failed or not good_quality:
        try:
            session = start_scrape_session(url)
            return {
                "needs_interaction": True,
                "session_id": session["session_id"],
                "mode": session["mode"],
                "reason": ",".join(reasons) if reasons else "blocked_or_failed",
                "next_action": "Complete headed capture after solving login/challenge.",
                "instructions": session["instructions"],
                "warnings": result.get("warnings", []),
            }
        except ScrapeFailure as exc:
            result["warnings"] = [*result.get("warnings", []), f"Headed fallback unavailable ({exc.code}): {exc.message}"]
            return result
        except Exception as exc:
            result["warnings"] = [*result.get("warnings", []), f"Headed fallback unavailable: {exc}"]
            return result

    return result
