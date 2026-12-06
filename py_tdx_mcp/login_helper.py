"""Async bridge: synchronous tdxw GUI login → asyncio TdxMonitor"""
import asyncio
import logging
import threading
import time
from typing import Optional

from .tdx_helper.tdxw import TdxwWindow
from .tdx_helper.tdxw_config import update_config


GUI_WAIT_INTERVAL = 1.0
POST_CLICK_DELAY = 0.5


class TdxLoginHelper:
    """
    Bridges synchronous tdxw GUI login code into asyncio.
    Call ensure_logged_in() after tdxw.exe has been launched.
    """

    def __init__(
        self,
        username: str = "",
        password: str = "",
        login_method: str = "sendkeys",
        coordinate_overrides: Optional[dict] = None,
    ):
        self.username = username
        self.password = password
        self.login_method = login_method  # "sendkeys" or "clipboard"
        self.coordinate_overrides = coordinate_overrides or {}
        self.logger = logging.getLogger("tdx.login")

        # State: only one login attempt at a time.
        # P1-2: _lock serialises all access to _pending / _succeeded across the
        # asyncio event-loop thread and the executor thread.  Plain bool
        # assignment is GIL-atomic but the compound "read then write" sequences
        # in wait_and_login() and _do_login_now() need explicit locking to
        # avoid a race where the event loop and the executor thread each see a
        # stale value of _pending and both proceed concurrently.
        self._lock = threading.Lock()
        self._last_attempt_time = 0.0
        self._pending = False       # True between start/restart and login completion
        self._succeeded = False     # True once a successful login has been confirmed

    @property
    def enabled(self) -> bool:
        return bool(self.username and self.password)

    @property
    def pending(self) -> bool:
        with self._lock:
            return self._pending

    @property
    def succeeded(self) -> bool:
        with self._lock:
            return self._succeeded

    async def wait_and_login(self, timeout: float = 30.0) -> bool:
        """
        Wait for the TdxW window to appear, then handle login.
        Safe to call multiple times (only actually runs if _pending).

        Returns:
            True if login succeeded or already on market window.
            False if GUI automation failed (coordinates wrong, timeout, etc.).
        """
        with self._lock:
            if not self.enabled or not self._pending:
                return self._succeeded

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, self._blocking_ensure_logged_in, timeout)
        with self._lock:
            if result:
                self._pending = False
                self._succeeded = True
            return result

    def mark_pending(self):
        """Call after tdxw.exe is launched — next wait_and_login will attempt GUI login."""
        with self._lock:
            self._pending = True
            self._succeeded = False

    def mark_succeeded(self):
        """Use when external state confirms login is already done."""
        with self._lock:
            self._pending = False
            self._succeeded = True

    def mark_abandoned(self):
        """Give up on GUI login (retries exhausted) — pending cleared, not succeeded."""
        with self._lock:
            self._pending = False
            self._succeeded = False

    def reset(self):
        """Full reset (e.g. after tdxw process truly vanished)."""
        with self._lock:
            self._pending = False
            self._succeeded = False

    async def check_and_login(self, timeout: float = 15.0) -> bool:
        """
        Force GUI health check regardless of _pending state.
        Detects scan-login page and handles it. Safe to call periodically.

        Returns True (no error propagation) — caller logs as needed.
        """
        if not self.enabled:
            return True
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._blocking_check_and_login, timeout)

    # ------------------------------------------------------------------
    # Sync blocking helpers (run in executor thread)
    # ------------------------------------------------------------------

    def _check_window_state(self, window: TdxwWindow) -> bool:
        """
        Check a live TdxwWindow and login if needed.
        Returns True if market window (already OK) or login succeeded.
        """
        if window.is_scan_login_page():
            self.logger.info("Periodic check: scan-login page detected → closing + login")
            window.close_scan_login()
            time.sleep(POST_CLICK_DELAY)
            return self._do_login_now(window)

        # Window exists and isn't showing scan-login — assume OK
        return True

    def _do_login_now(self, window: TdxwWindow) -> bool:
        """Execute credential entry on an active window."""
        if self.login_method == "clipboard":
            ok = window.do_login_with_clipboard(self.username, self.password)
        else:
            ok = window.do_login(self.username, self.password)
        if ok:
            with self._lock:
                self._pending = False
                self._succeeded = True
        return ok

    def _ensure_window(self, timeout: float) -> Optional[TdxwWindow]:
        """Wait up to *timeout* seconds for the TdxW window to appear."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            window = TdxwWindow()
            if window.is_valid():
                return window
            time.sleep(GUI_WAIT_INTERVAL)
        return None

    def _blocking_ensure_logged_in(self, timeout: float) -> bool:
        """
        Blocking login flow — runs in executor.
        Called after tdxw.exe has been launched and we are waiting for its window.
        """
        # P1-2: check _pending under lock to avoid racing with mark_pending()
        with self._lock:
            if not self._pending:
                # Already cleared by another thread — skip
                return self._succeeded

        self._apply_config()

        window = self._ensure_window(timeout)
        if window is None:
            self.logger.warning("TdxW window did not appear within %.0fs", timeout)
            return False

        self.logger.info("TdxW window ready (handle=%s, title=%s)", window.handle, window.title)

        # Close scan-login if present
        if window.is_scan_login_page():
            self.logger.info("Scan-login page detected → closing")
            if window.close_scan_login():
                time.sleep(POST_CLICK_DELAY)
            else:
                self.logger.warning("Failed to close scan-login, attempting login anyway")

        return self._do_login_now(window)

    def _blocking_check_and_login(self, timeout: float) -> bool:
        """
        Blocking GUI health check — runs in executor.
        Finds the existing window, checks its state, and re-logs in if needed.
        Always returns True (errors are logged, not propagated).
        """
        self._apply_config()

        window = TdxwWindow()
        if not window.is_valid():
            self.logger.debug("GUI check: window not available (tdxw might be starting)")
            return True

        if window.is_scan_login_page():
            self.logger.info("GUI check: scan-login page detected → re-logging in")
            window.close_scan_login()
            time.sleep(POST_CLICK_DELAY)
            ok = self._do_login_now(window)
            if not ok:
                self.logger.warning("GUI check: re-login automation failed (scan-login still showing)")

        return True

    def _apply_config(self):
        """Push runtime config into tdx_helper's internal config before any GUI call."""
        update_config(username=self.username, password=self.password)
        if self.coordinate_overrides:
            update_config(**self.coordinate_overrides)
