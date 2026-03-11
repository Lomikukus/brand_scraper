from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import queue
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
        self.reason = "initializing"
        self.instructions = "Browser is opening..."
        self.error: str | None = None
        self.result: dict[str, Any] | None = None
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
            return {"ok": False, "error": "worker_timeout", "state": self.state}

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "reason": self.reason,
            "instructions": self.instructions,
            "error": self.error,
            "result": self.result,
        }

    def _detect_blockers(self) -> tuple[bool, str]:
        try:
            text = (self._page.content() or "").lower()
            title = (self._page.title() or "").lower()
        except Exception:
            return False, ""

        blocker_terms = [
            "captcha",
            "verify you are human",
            "security check",
            "attention required",
            "cloudflare",
            "access denied",
        ]
        joined = title + "\n" + text
        for term in blocker_terms:
            if term in joined:
                return True, term

        try:
            blocker_selector = self._page.locator(
                "iframe[src*='captcha'], div.g-recaptcha, #cf-challenge-running, form#challenge-form"
            )
            if blocker_selector.count() > 0:
                return True, "captcha_selector"
        except Exception:
            pass

        return False, ""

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

          const logoCandidates = [];
          const pushLogo = (src) => {
            if (!src) return;
            try {
              const absolute = new URL(src, document.baseURI).href;
              if (!logoCandidates.includes(absolute)) logoCandidates.push(absolute);
            } catch (_e) {}
          };

          const logoSelectors = [
            "img[id*='logo' i]",
            "img[class*='logo' i]",
            "img[alt*='logo' i]",
            "img[aria-label*='logo' i]",
            "header img",
            "nav img"
          ];
          logoSelectors.forEach((selector) => {
            const imgs = Array.from(document.querySelectorAll(selector)).slice(0, 4);
            imgs.forEach((img) => pushLogo(img.getAttribute('src') || img.getAttribute('data-src')));
          });

          const ogImage = document.querySelector("meta[property='og:image'], meta[name='og:image']");
          if (ogImage) pushLogo(ogImage.getAttribute('content'));
          const favicon = document.querySelector("link[rel='icon'], link[rel='shortcut icon']");
          if (favicon) pushLogo(favicon.getAttribute('href'));

          return { colors, fonts, buttons, tokens, logoCandidates };
        }
        """
        result = self._page.evaluate(script)
        if not isinstance(result, dict):
            raise RuntimeError("Invalid capture payload from page")

        return {
            "engine": "playwright_headed",
            "colors": result.get("colors", []),
            "fonts": result.get("fonts", []),
            "buttons": result.get("buttons", []),
            "tokens": result.get("tokens", []),
            "meta_colors": [],
            "favicon": None,
            "logo_candidates": result.get("logoCandidates", []),
            "logo_url": (result.get("logoCandidates") or [None])[0],
            "page_url": self._page.url if self._page is not None else self.url,
        }

    def _save_storage_state(self) -> None:
        try:
            self._context.storage_state(path=str(self.storage_state_path))
        except Exception:
            pass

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
            self.instructions = "If login/challenge appears, complete it in Chromium."

            try:
                self._page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                # Some sites never become fully idle; continue with heuristics.
                pass

            self._page.wait_for_timeout(700)
            blocked, reason = self._detect_blockers()
            if blocked:
                self.state = _STATE_AWAITING_USER
                self.reason = f"challenge_detected:{reason}"
                self.instructions = "Challenge/login detected. Complete it in Chromium, then click Complete Capture."
            else:
                self.result = self._extract_signals_from_page()
                self.state = _STATE_AUTO_CAPTURED
                self.reason = "stable_auto_capture"
                self.instructions = "Styles auto-captured."

            while not self._stop_event.is_set():
                try:
                    command, payload, response_q = self._commands.get(timeout=0.2)
                except queue.Empty:
                    continue

                if command == "status":
                    response_q.put({"ok": True, **self.status_snapshot()})
                    continue

                if command == "capture":
                    try:
                        self._page.wait_for_timeout(600)
                        self.result = self._extract_signals_from_page()
                        self.state = _STATE_CAPTURED
                        self.reason = payload.get("reason", "manual_capture")
                        response_q.put({"ok": True, "result": self.result, "state": self.state})
                    except Exception as exc:
                        self.state = _STATE_FAILED
                        self.error = f"capture_failed:{exc}"
                        response_q.put({"ok": False, "error": str(exc), "state": self.state})
                    continue

                if command == "cancel":
                    self.state = _STATE_CANCELLED
                    self.reason = "cancelled"
                    response_q.put({"ok": True, "state": self.state})
                    self._stop_event.set()
                    continue

                response_q.put({"ok": False, "error": "unknown_command", "state": self.state})

        except Exception as exc:
            self.state = _STATE_FAILED
            self.error = str(exc)
        finally:
            self._cleanup()


class ScrapeSessionManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionWorker] = {}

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
            "instructions": "A Chromium window is open. Wait for auto capture or complete login/challenge and then capture.",
        }

    def _get(self, session_id: str) -> SessionWorker | None:
        with self._lock:
            return self._sessions.get(session_id)

    def status(self, session_id: str) -> dict[str, Any]:
        worker = self._get(session_id)
        if worker is None:
            return {"ok": False, "error": "session_not_found", "state": "not_found"}
        return worker.request("status")

    def capture(self, session_id: str) -> dict[str, Any]:
        worker = self._get(session_id)
        if worker is None:
            return {"ok": False, "error": "session_not_found", "state": "not_found"}

        result = worker.request("capture", {"reason": "manual_capture"})
        if result.get("ok"):
            return result
        return result

    def close(self, session_id: str) -> bool:
        with self._lock:
            worker = self._sessions.pop(session_id, None)
        if worker is None:
            return False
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
            return {"ok": True, "state": snap["state"], "result": snap["result"], "reason": snap.get("reason", "")}

        return {"ok": False, "state": snap["state"], "error": snap.get("error", "session_ended")}
