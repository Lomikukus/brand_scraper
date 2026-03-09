from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

HEX_PATTERN = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}\b")
RGB_PATTERN = re.compile(r"rgba?\([^\)]*\)")
FONT_SPLIT = re.compile(r"\s*,\s*")
CSS_FONT_PATTERN = re.compile(r"font-family\s*:\s*([^;}{]+)", flags=re.IGNORECASE)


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
    font = FONT_SPLIT.split(font_value)[0].strip().strip("\"'")
    return font


def _top_values(values: list[str], limit: int = 8) -> list[str]:
    cleaned = [value for value in values if value]
    counter = Counter(cleaned)
    return [item for item, _ in counter.most_common(limit)]


def _default_theme(url: str) -> dict[str, Any]:
    return {
        "palette": {"primary": "#0A84FF", "secondary": "#111111", "accent": "#F5F5F5"},
        "typography": {"bodyFont": "Arial", "headingFont": "Arial"},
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


def _normalize_theme(
    *,
    url: str,
    colors: list[str],
    fonts: list[str],
    primary_button: dict[str, str] | None,
    secondary_button: dict[str, str] | None,
    engine: str,
    warnings: list[str],
) -> dict[str, Any]:
    top_colors = _top_values([value.upper() for value in colors], limit=6)
    top_fonts = _top_values([_normalize_font(font) for font in fonts], limit=4)

    palette = {
        "primary": top_colors[0] if len(top_colors) > 0 else "#0A84FF",
        "secondary": top_colors[1] if len(top_colors) > 1 else "#111111",
        "accent": top_colors[2] if len(top_colors) > 2 else "#F5F5F5",
        "all": top_colors,
    }

    typography = {
        "bodyFont": top_fonts[0] if len(top_fonts) > 0 else "Arial",
        "headingFont": top_fonts[1] if len(top_fonts) > 1 else (top_fonts[0] if top_fonts else "Arial"),
        "all": top_fonts,
    }

    default_primary = {
        "background": palette["primary"],
        "textColor": "#FFFFFF",
        "borderRadius": "6px",
        "padding": "12px 20px",
        "border": "none",
    }
    default_secondary = {
        "background": "transparent",
        "textColor": palette["primary"],
        "borderRadius": "6px",
        "padding": "12px 20px",
        "border": f"1px solid {palette['primary']}",
    }

    return {
        "palette": palette,
        "typography": typography,
        "buttonPrimary": {**default_primary, **(primary_button or {})},
        "buttonSecondary": {**default_secondary, **(secondary_button or {})},
        "sourceMeta": {"url": url, "engine": engine, "warnings": warnings},
    }


def _extract_hex_and_fonts_from_soup(soup: BeautifulSoup) -> tuple[list[str], list[str]]:
    colors: list[str] = []
    fonts: list[str] = []

    style_tags = "\n".join(style.get_text(" ", strip=True) for style in soup.find_all("style"))
    colors.extend(HEX_PATTERN.findall(style_tags))

    inline_styles = "\n".join(
        element.get("style", "") for element in soup.find_all(attrs={"style": True})
    )
    colors.extend(HEX_PATTERN.findall(inline_styles))
    colors.extend(RGB_PATTERN.findall(style_tags + "\n" + inline_styles))

    for element in soup.find_all(attrs={"style": True}):
        style = element.get("style", "")
        match = re.search(r"font-family\s*:\s*([^;]+)", style, flags=re.IGNORECASE)
        if match:
            fonts.append(match.group(1).strip())

    return colors, fonts


def _extract_hex_and_fonts_from_css(css_text: str) -> tuple[list[str], list[str]]:
    colors = HEX_PATTERN.findall(css_text) + RGB_PATTERN.findall(css_text)
    fonts = [match.strip() for match in CSS_FONT_PATTERN.findall(css_text)]
    return colors, fonts


def _extract_styles_from_linked_css(
    *, soup: BeautifulSoup, base_url: str, headers: dict[str, str], timeout_s: int
) -> tuple[list[str], list[str]]:
    colors: list[str] = []
    fonts: list[str] = []
    css_links = [
        urljoin(base_url, link["href"])
        for link in soup.select("link[rel='stylesheet'][href]")
        if link.get("href")
    ][:8]

    for css_url in css_links:
        try:
            css_response = requests.get(css_url, timeout=timeout_s, headers=headers)
            if css_response.status_code >= 400:
                continue
            linked_colors, linked_fonts = _extract_hex_and_fonts_from_css(css_response.text)
            colors.extend(linked_colors)
            fonts.extend(linked_fonts)
        except requests.RequestException:
            continue

    return colors, fonts


def _extract_button_from_soup(soup: BeautifulSoup) -> dict[str, str] | None:
    candidate = soup.select_one("button, a[role='button'], a.btn, a.button, input[type='button']")
    if not candidate:
        return None

    style = candidate.get("style", "")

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


def _playwright_extract(url: str, timeout_ms: int = 12000) -> tuple[list[str], list[str], dict[str, str] | None]:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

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
      const elements = Array.from(document.querySelectorAll('*')).slice(0, 800);
      for (const el of elements) {
        const cs = window.getComputedStyle(el);
        const bg = toHex(cs.backgroundColor);
        const fg = toHex(cs.color);
        if (bg) colors.push(bg);
        if (fg) colors.push(fg);
        if (cs.fontFamily) fonts.push(cs.fontFamily);
      }
      const btn = document.querySelector("button, a[role='button'], a.btn, a.button, input[type='button']");
      let button = null;
      if (btn) {
        const bs = window.getComputedStyle(btn);
        button = {
          background: toHex(bs.backgroundColor) || bs.backgroundColor,
          textColor: toHex(bs.color) || bs.color,
          borderRadius: bs.borderRadius,
          padding: bs.padding,
          border: bs.border,
        };
      }
      return { colors, fonts, button };
    }
    """

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                ),
                java_script_enabled=True,
            )
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(600)
            result = page.evaluate(script)
            browser.close()
    except PlaywrightError as exc:
        msg = str(exc).lower()
        if "executable doesn't exist" in msg or "browser has not been found" in msg:
            raise ScrapeFailure(
                "browser_missing",
                "Playwright Chromium is not installed. Run: python -m playwright install chromium",
            ) from exc
        if "timeout" in msg:
            raise ScrapeFailure("timeout", "The page timed out during JS rendering.") from exc
        if "net::" in msg or "dns" in msg:
            raise ScrapeFailure("network_error", "Unable to reach target URL.") from exc
        if "blocked" in msg or "forbidden" in msg:
            raise ScrapeFailure("blocked", "The target appears to block browser automation.") from exc
        raise ScrapeFailure("playwright_error", "Browser-based style extraction failed.") from exc

    colors = result.get("colors", []) if isinstance(result, dict) else []
    fonts = result.get("fonts", []) if isinstance(result, dict) else []
    button = result.get("button", None) if isinstance(result, dict) else None
    return colors, fonts, button


def _requests_extract(url: str, timeout_s: int = 12) -> tuple[list[str], list[str], dict[str, str] | None]:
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
    colors, fonts = _extract_hex_and_fonts_from_soup(soup)
    linked_colors, linked_fonts = _extract_styles_from_linked_css(
        soup=soup, base_url=url, headers=headers, timeout_s=timeout_s
    )
    colors.extend(linked_colors)
    fonts.extend(linked_fonts)
    button = _extract_button_from_soup(soup)
    return colors, fonts, button


def scrape_styles(url: str) -> dict[str, Any]:
    if not _is_valid_url(url):
        raise ScrapeFailure("invalid_url", "Please provide a valid HTTP/HTTPS URL.")

    warnings: list[str] = []

    try:
        colors, fonts, primary_button = _playwright_extract(url)
        return _normalize_theme(
            url=url,
            colors=colors,
            fonts=fonts,
            primary_button=primary_button,
            secondary_button=None,
            engine="playwright",
            warnings=warnings,
        )
    except Exception as exc:
        warnings.append("Playwright extraction failed; using HTTP fallback.")
        if isinstance(exc, ScrapeFailure):
            warnings.append(f"Playwright error ({exc.code}): {exc.message}")
        else:
            warnings.append("Playwright unavailable in this environment.")

    try:
        colors, fonts, primary_button = _requests_extract(url)
        return _normalize_theme(
            url=url,
            colors=colors,
            fonts=fonts,
            primary_button=primary_button,
            secondary_button=None,
            engine="requests_bs4",
            warnings=warnings,
        )
    except ScrapeFailure as exc:
        warnings.append(f"HTTP fallback failed ({exc.code}): {exc.message}")
        theme = _default_theme(url)
        theme["sourceMeta"]["warnings"] = warnings
        theme["sourceMeta"]["engine"] = "default"
        return theme
