from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import queue
import re
import sys
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlparse


_STATE_LOADING = "loading"
_STATE_AUTO_CAPTURED = "auto_captured"
_STATE_AWAITING_USER = "awaiting_user"
_STATE_CAPTURED = "captured"
_STATE_FAILED = "failed"
_STATE_CANCELLED = "cancelled"


@dataclass
class SessionWorker:
    session_id: str
    url: str
    storage_state_path: Path

    def __post_init__(self) -> None:
        self.state = _STATE_LOADING
        self.phase = "opening_browser"
        self.reason = "initializing"
        self.instructions = "Browser is opening..."
        self.error: str | None = None
        self.result: dict[str, Any] | None = None
        self.auto_capture_attempts = 0
        self.max_auto_capture_attempts = 5
        self.awaiting_reason = ""
        self.next_auto_capture_eta_ms = 0
        self.cookie_attempted = False
        self.cookie_clicked_count = 0

        self._commands: queue.Queue[tuple[str, dict[str, Any], queue.Queue[dict[str, Any]]]] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name=f"scrape-session-{self.session_id}", daemon=True)
        self._stop_event = threading.Event()

        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def start(self) -> None:
        self._thread.start()

    def request(self, command: str, payload: dict[str, Any] | None = None, timeout_s: float = 40.0) -> dict[str, Any]:
        response_q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        self._commands.put((command, payload or {}, response_q))
        try:
            return response_q.get(timeout=timeout_s)
        except queue.Empty:
            return {"ok": False, "error": "worker_timeout", "state": self.state, "session_meta": self._session_meta()}

    def _session_meta(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "phase": self.phase,
            "auto_capture_attempts": self.auto_capture_attempts,
            "max_auto_capture_attempts": self.max_auto_capture_attempts,
            "awaiting_reason": self.awaiting_reason,
            "cooldown_ms": self.next_auto_capture_eta_ms,
            "cookie_attempted": self.cookie_attempted,
            "cookie_clicked_count": self.cookie_clicked_count,
        }

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "reason": self.reason,
            "instructions": self.instructions,
            "error": self.error,
            "result": self.result,
            "session_meta": self._session_meta(),
        }

    def _detect_blockers(self) -> tuple[int, str]:
        try:
            text = (self._page.content() or "").lower()
            title = (self._page.title() or "").lower()
        except Exception:
            return 0, ""

        score = 0
        reasons: list[str] = []
        blocker_terms = [
            "captcha",
            "verify you are human",
            "security check",
            "attention required",
            "cloudflare",
            "access denied",
            "challenge",
            "bot detection",
        ]
        joined = title + "\n" + text
        for term in blocker_terms:
            if term in joined:
                score += 1
                reasons.append(term)

        try:
            blocker_selector = self._page.locator(
                "iframe[src*='captcha'], div.g-recaptcha, #cf-challenge-running, form#challenge-form"
            )
            selector_count = blocker_selector.count()
            if selector_count > 0:
                score += 2
                reasons.append("captcha_selector")
        except Exception:
            pass

        if score >= 2:
            return score, ",".join(reasons[:3]) or "challenge"
        return score, ""

    def _extract_signals_from_page(self) -> dict[str, Any]:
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
            const afterStyle = window.getComputedStyle(btn, '::after');
            const beforeStyle = window.getComputedStyle(btn, '::before');
            const cleanContent = (raw) => {
              if (!raw || raw === 'none') return '';
              return raw.replace(/^['"]|['"]$/g, '').trim();
            };
            const afterContent = cleanContent(afterStyle.content);
            const beforeContent = cleanContent(beforeStyle.content);
            const afterBg = afterStyle.backgroundImage && afterStyle.backgroundImage !== 'none' ? afterStyle.backgroundImage : '';
            const beforeBg = beforeStyle.backgroundImage && beforeStyle.backgroundImage !== 'none' ? beforeStyle.backgroundImage : '';
            const bgMatch = (v) => {
              if (!v) return '';
              const m = v.match(/url\\((['"]?)(.*?)\\1\\)/i);
              if (!m || !m[2]) return '';
              try {
                return new URL(m[2], document.baseURI).href;
              } catch (_e) {
                return '';
              }
            };

            let iconSvgDataUri = '';
            const svgEl = btn.querySelector('svg');
            if (svgEl) {
              try {
                const svgMarkup = svgEl.outerHTML.replace(/>\\s+</g, '><').trim();
                iconSvgDataUri = 'data:image/svg+xml;utf8,' + encodeURIComponent(svgMarkup);
              } catch (_e) {}
            }

            const iconChar = afterContent || beforeContent || '';
            const iconPlacement = afterContent ? 'right' : (beforeContent ? 'left' : 'right');
            const iconImage = bgMatch(afterBg) || bgMatch(beforeBg);

            buttons.push({
              background: toHex(bs.backgroundColor) || bs.backgroundColor,
              textColor: toHex(bs.color) || bs.color,
              borderRadius: bs.borderRadius,
              padding: bs.padding,
              border: bs.border,
              area: Math.max(1, btn.getBoundingClientRect().width * btn.getBoundingClientRect().height),
              iconChar,
              iconPlacement,
              iconImage,
              iconSvgDataUri,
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

          const logoCandidates = [];
          const pushLogo = (src, source, bonus) => {
            if (!src) return;
            try {
              const absolute = new URL(src, document.baseURI).href;
              if (!logoCandidates.some((x) => x.url === absolute)) {
                logoCandidates.push({ url: absolute, source, score: bonus || 0.5 });
              }
            } catch (_e) {}
          };

          const logoSelectors = [
            ["img[id*='logo' i]", 'logo_selector', 0.95],
            ["img[class*='logo' i]", 'logo_selector', 0.9],
            ["img[alt*='logo' i]", 'logo_selector', 0.85],
            ["img[aria-label*='logo' i]", 'logo_selector', 0.85],
            ["header img", 'header', 0.8],
            ["nav img", 'header', 0.75]
          ];
          logoSelectors.forEach(([selector, source, bonus]) => {
            const imgs = Array.from(document.querySelectorAll(selector)).slice(0, 6);
            imgs.forEach((img) => {
              const rect = img.getBoundingClientRect();
              const areaBonus = Math.max(0, Math.min(0.2, (rect.width * rect.height) / 30000));
              pushLogo(img.getAttribute('src') || img.getAttribute('data-src'), source, bonus + areaBonus);
            });
          });

          const ogImage = document.querySelector("meta[property='og:image'], meta[name='og:image']");
          if (ogImage) pushLogo(ogImage.getAttribute('content'), 'og_image', 0.5);
          const favicon = document.querySelector("link[rel='icon'], link[rel='shortcut icon']");
          if (favicon) pushLogo(favicon.getAttribute('href'), 'favicon', 0.3);

          return { colors, fonts, buttons, tokens, logoCandidates };
        }
        """
        result = self._page.evaluate(script)
        if not isinstance(result, dict):
            raise RuntimeError("Invalid capture payload from page")

        logos = result.get("logoCandidates", [])
        logo_url = None
        if isinstance(logos, list) and logos:
            first = logos[0]
            if isinstance(first, dict):
                logo_url = first.get("url")

        return {
            "engine": "playwright_headed",
            "colors": result.get("colors", []),
            "fonts": result.get("fonts", []),
            "buttons": result.get("buttons", []),
            "tokens": result.get("tokens", []),
            "meta_colors": [],
            "favicon": None,
            "logo_candidates": logos if isinstance(logos, list) else [],
            "logo_url": logo_url,
            "page_url": self._page.url if self._page is not None else self.url,
        }

    def _has_sufficient_capture_quality(self, payload: dict[str, Any]) -> bool:
        colors = payload.get("colors", [])
        fonts = payload.get("fonts", [])
        buttons = payload.get("buttons", [])
        tokens = payload.get("tokens", [])
        return len(colors) >= 10 and len(fonts) >= 2 and (len(buttons) >= 1 or len(tokens) >= 2)

    def _save_storage_state(self) -> None:
        try:
            self._context.storage_state(path=str(self.storage_state_path))
        except Exception:
            pass

    def _auto_accept_cookies(self) -> None:
        if self._page is None:
            return

        self.phase = "cookie_handling"
        self.cookie_attempted = True
        click_count = 0
        selectors = [
            "button#onetrust-accept-btn-handler",
            "button[aria-label*='accept' i]",
            "button[id*='accept' i]",
            "button[class*='accept' i]",
            "button[data-testid*='accept' i]",
            "button[title*='accept' i]",
            "[role='button'][aria-label*='accept' i]",
        ]
        text_terms = [
            "accept",
            "accept all",
            "i agree",
            "allow all",
            "agree",
            "ok",
            "got it",
            "alle akzeptieren",
            "zustimmen",
            "akzeptieren",
        ]
        try:
            for selector in selectors:
                if click_count >= 2:
                    break
                locator = self._page.locator(selector).first
                if locator.count() > 0 and locator.is_visible():
                    locator.click(timeout=800)
                    click_count += 1
                    self._page.wait_for_timeout(180)
        except Exception:
            pass

        if click_count < 1:
            for term in text_terms:
                if click_count >= 2:
                    break
                try:
                    loc = self._page.get_by_role("button", name=re.compile(term, re.IGNORECASE)).first
                    if loc.count() > 0 and loc.is_visible():
                        loc.click(timeout=800)
                        click_count += 1
                        self._page.wait_for_timeout(180)
                except Exception:
                    continue

        self.cookie_clicked_count = click_count

    def _cleanup(self) -> None:
        self._save_storage_state()
        for obj_name in ["_page", "_context", "_browser", "_playwright"]:
            obj = getattr(self, obj_name, None)
            if obj is None:
                continue
            try:
                if obj_name == "_playwright":
                    obj.stop()
                else:
                    obj.close()
            except Exception:
                pass

    def _process_command(self, timeout_s: float = 0.15) -> bool:
        try:
            command, payload, response_q = self._commands.get(timeout=timeout_s)
        except queue.Empty:
            return False

        if command == "status":
            response_q.put({"ok": True, **self.status_snapshot()})
            return True

        if command == "capture":
            try:
                self.phase = "auto_capture"
                self._page.wait_for_timeout(500)
                self.result = self._extract_signals_from_page()
                self.state = _STATE_CAPTURED
                self.reason = payload.get("reason", "manual_capture")
                response_q.put({"ok": True, "result": self.result, "state": self.state, "session_meta": self._session_meta()})
            except Exception as exc:
                self.state = _STATE_FAILED
                self.error = f"capture_failed:{exc}"
                response_q.put({"ok": False, "error": str(exc), "state": self.state, "session_meta": self._session_meta()})
            return True

        if command == "cancel":
            self.state = _STATE_CANCELLED
            self.phase = "cancelled"
            self.reason = "cancelled"
            response_q.put({"ok": True, "state": self.state, "session_meta": self._session_meta()})
            self._stop_event.set()
            return True

        response_q.put({"ok": False, "error": "unknown_command", "state": self.state, "session_meta": self._session_meta()})
        return True

    def _try_auto_capture_once(self) -> None:
        if self.state != _STATE_LOADING:
            return
        self.phase = "auto_capture"
        if self.auto_capture_attempts >= self.max_auto_capture_attempts:
            self.state = _STATE_AWAITING_USER
            self.awaiting_reason = "low_quality_auto_capture"
            self.reason = "awaiting_manual_capture"
            self.instructions = "Auto-capture is still uncertain. If page looks ready, click Complete Capture."
            self.next_auto_capture_eta_ms = 0
            return

        self.auto_capture_attempts += 1
        self.reason = f"auto_capture_attempt_{self.auto_capture_attempts}"
        self.instructions = "Auto-capture in progress..."

        try:
            try:
                self._page.wait_for_load_state("networkidle", timeout=3500)
            except Exception:
                pass
            self._page.wait_for_timeout(550)

            blocker_score, blocker_reason = self._detect_blockers()
            if blocker_score >= 2:
                self.state = _STATE_AWAITING_USER
                self.awaiting_reason = blocker_reason or "challenge_detected"
                self.reason = f"challenge_detected:{self.awaiting_reason}"
                self.instructions = "Challenge/login detected. Complete it in Chromium, then click Complete Capture."
                self.next_auto_capture_eta_ms = 0
                return

            payload = self._extract_signals_from_page()
            if self._has_sufficient_capture_quality(payload):
                self.result = payload
                self.state = _STATE_AUTO_CAPTURED
                self.phase = "auto_capture"
                self.reason = "stable_auto_capture"
                self.instructions = "Styles auto-captured."
                self.next_auto_capture_eta_ms = 0
                return

            self.next_auto_capture_eta_ms = 1000
            self.instructions = "Auto-capture in progress..."
        except Exception as exc:
            self.error = str(exc)
            self.next_auto_capture_eta_ms = 1200
            if self.auto_capture_attempts >= self.max_auto_capture_attempts:
                self.state = _STATE_AWAITING_USER
                self.awaiting_reason = "auto_capture_error"
                self.reason = "awaiting_manual_capture"
                self.instructions = "Auto-capture failed repeatedly. Use Complete Capture when page is ready."

    def _run(self) -> None:
        from playwright.sync_api import sync_playwright

        try:
            parsed = urlparse(self.url)
            if parsed.scheme not in {"http", "https"}:
                raise RuntimeError("Unsupported URL scheme")

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(
                headless=False,
                args=["--disable-blink-features=AutomationControlled"],
            )
            if self.storage_state_path.exists():
                self._context = self._browser.new_context(storage_state=str(self.storage_state_path))
            else:
                self._context = self._browser.new_context()

            self._page = self._context.new_page()
            self._page.goto(self.url, wait_until="domcontentloaded", timeout=45000)
            self.phase = "cookie_handling"
            self._auto_accept_cookies()
            self.instructions = "Chromium opened. Auto-capture running..."
            self.state = _STATE_LOADING
            self.reason = "page_loaded"
            self.phase = "auto_capture"

            next_try_at = time.time()
            while not self._stop_event.is_set():
                now = time.time()
                if self.state == _STATE_LOADING and now >= next_try_at:
                    self._try_auto_capture_once()
                    next_try_at = time.time() + max(0.5, self.next_auto_capture_eta_ms / 1000.0)

                self._process_command(timeout_s=0.12)

                if self.state in {_STATE_AUTO_CAPTURED, _STATE_CAPTURED, _STATE_FAILED, _STATE_CANCELLED}:
                    # keep serving status/cancel briefly until consumed
                    self._process_command(timeout_s=0.08)

        except Exception as exc:
            self.state = _STATE_FAILED
            self.error = str(exc)
        finally:
            self._cleanup()


class ScrapeSessionManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionWorker] = {}
        self._completed: dict[str, tuple[float, dict[str, Any]]] = {}
        self._completed_ttl_s = 60.0

    def _prune_completed_locked(self) -> None:
        now = time.time()
        expired = [sid for sid, (ts, _payload) in self._completed.items() if now - ts > self._completed_ttl_s]
        for sid in expired:
            self._completed.pop(sid, None)

    def _storage_root(self) -> Path:
        if getattr(sys, "frozen", False):
            root = Path.home() / ".ai_email_builder" / "scrape_storage"
        else:
            root = Path(__file__).resolve().parents[2] / ".scrape_storage"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _storage_state_for_domain(self, domain: str) -> Path:
        safe_domain = "".join(ch if ch.isalnum() or ch in {"-", "."} else "_" for ch in domain)
        return self._storage_root() / f"{safe_domain}.json"

    def start(self, url: str) -> dict[str, str]:
        parsed = urlparse(url)
        domain = parsed.netloc or "unknown"
        storage_state_path = self._storage_state_for_domain(domain)

        session_id = str(uuid.uuid4())
        worker = SessionWorker(session_id=session_id, url=url, storage_state_path=storage_state_path)
        worker.start()

        with self._lock:
            self._sessions[session_id] = worker

        return {
            "session_id": session_id,
            "mode": "headed_external_chromium",
            "instructions": "A Chromium window is open. Auto-capture is running.",
        }

    def _get(self, session_id: str) -> SessionWorker | None:
        with self._lock:
            return self._sessions.get(session_id)

    def status(self, session_id: str) -> dict[str, Any]:
        worker = self._get(session_id)
        if worker is not None:
            return worker.request("status")
        with self._lock:
            self._prune_completed_locked()
            done = self._completed.get(session_id)
        if done is not None:
            return {"ok": True, **done[1], "cached": True}
        return {"ok": False, "error": "session_not_found", "state": "not_found"}

    def capture(self, session_id: str) -> dict[str, Any]:
        worker = self._get(session_id)
        if worker is None:
            return {"ok": False, "error": "session_not_found", "state": "not_found"}
        return worker.request("capture", {"reason": "manual_capture"})

    def close(self, session_id: str) -> bool:
        with self._lock:
            worker = self._sessions.pop(session_id, None)
        if worker is None:
            with self._lock:
                self._prune_completed_locked()
                return self._completed.pop(session_id, None) is not None
        worker.request("cancel", {}, timeout_s=5)
        return True

    def consume_if_done(self, session_id: str) -> dict[str, Any] | None:
        worker = self._get(session_id)
        if worker is None:
            return None

        snap = worker.status_snapshot()
        if snap["state"] not in {_STATE_AUTO_CAPTURED, _STATE_CAPTURED, _STATE_FAILED, _STATE_CANCELLED}:
            return None

        with self._lock:
            self._sessions.pop(session_id, None)
        if snap["state"] in {_STATE_AUTO_CAPTURED, _STATE_CAPTURED} and isinstance(snap.get("result"), dict):
            payload = {
                "ok": True,
                "state": snap["state"],
                "result": snap["result"],
                "reason": snap.get("reason", ""),
                "session_meta": snap.get("session_meta", {}),
            }
        else:
            payload = {
                "ok": False,
                "state": snap["state"],
                "error": snap.get("error", "session_ended"),
                "session_meta": snap.get("session_meta", {}),
            }
        with self._lock:
            self._prune_completed_locked()
            self._completed[session_id] = (time.time(), payload)
        worker.request("cancel", {}, timeout_s=5)
        return payload
