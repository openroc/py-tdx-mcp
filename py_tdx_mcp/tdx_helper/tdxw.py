# -*- coding: utf-8 -*-
import time
import base64
import logging
from typing import Optional, Dict, Any, List, Tuple

from .common import (
    get_tdxw_handle,
    get_window_rect,
    bring_window_to_top as common_bring_to_top,
    is_scan_login_window,
    close_window_by_button,
    find_control_by_name,
    get_all_controls,
    Win32Api,
    PowerShellScript,
    run_powershell_output,
)
from .tdxw_config import get_config


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            '[%(asctime)s] %(levelname)s - %(message)s',
            datefmt='%H:%M:%S'
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(get_config().get('log_level', 'INFO'))
    return logger


class TdxwWindow:
    def __init__(self, handle: Optional[int] = None, logger: Optional[logging.Logger] = None):
        self._handle = handle
        self._rect = None
        self._logger = logger or get_logger(__name__)
        self._config = get_config()

    @property
    def handle(self) -> Optional[int]:
        if self._handle is None:
            self._handle = get_tdxw_handle()
        return self._handle

    @property
    def rect(self) -> Optional[Dict[str, int]]:
        if self._rect is None and self.handle:
            self._rect = get_window_rect(self.handle)
        return self._rect

    @property
    def title(self) -> str:
        if self.handle:
            return Win32Api.get_window_text(self.handle) or ""
        return ""

    def refresh(self):
        self._handle = get_tdxw_handle()
        self._rect = None

    def is_valid(self) -> bool:
        return self.handle is not None and self.handle != 0

    def is_scan_login_page(self) -> bool:
        if not self.is_valid():
            return False
        try:
            return is_scan_login_window(self.handle)
        except Exception as e:
            self._logger.debug(f"Error checking scan login: {e}")
            return False

    def bring_to_top(self) -> bool:
        if not self.is_valid():
            self._logger.warning("Cannot bring invalid window to top")
            return False
        try:
            return common_bring_to_top(self.handle)
        except Exception as e:
            self._logger.error(f"Error bringing window to top: {e}")
            return False

    def get_position(self) -> Optional[Tuple[int, int, int, int]]:
        if self.rect:
            return (self.rect['left'], self.rect['top'],
                    self.rect['right'], self.rect['bottom'])
        return None

    def _get_control_position(self, rel_x: int, rel_y: int) -> Optional[Tuple[int, int]]:
        if not self.rect:
            return None
        win_left = self.rect['left']
        win_top = self.rect['top']
        return (win_left + rel_x, win_top + rel_y)

    def get_username_input_position(self) -> Optional[Tuple[int, int]]:
        cfg = self._config
        return self._get_control_position(
            cfg['username_input_rel_x'],
            cfg['username_input_rel_y']
        )

    def get_password_input_position(self) -> Optional[Tuple[int, int]]:
        cfg = self._config
        return self._get_control_position(
            cfg['password_input_rel_x'],
            cfg['password_input_rel_y']
        )

    def get_login_button_position(self) -> Optional[Tuple[int, int]]:
        cfg = self._config
        return self._get_control_position(
            cfg['login_button_rel_x'],
            cfg['login_button_rel_y']
        )

    def get_close_button_position(self) -> Optional[Tuple[int, int]]:
        if not self.rect:
            return None
        cfg = self._config
        x = self.rect['right'] + cfg['close_button_offset_x']
        y = self.rect['top'] + cfg['close_button_offset_y']
        return (x, y)

    def close_scan_login(self) -> bool:
        if not self.is_valid():
            return False
        self._logger.info("Closing scan login window...")
        self.bring_to_top()
        time.sleep(self._config['window_activate_delay'])
        try:
            cfg = self._config
            return close_window_by_button(
                self.handle,
                offset_x=cfg['close_button_offset_x'],
                offset_y=cfg['close_button_offset_y'],
            )
        except Exception as e:
            self._logger.error(f"Error closing window: {e}")
            return False

    def _build_login_script(self, username: str, password: str, use_clipboard: bool = False) -> Optional[str]:
        user_pos = self.get_username_input_position()
        pass_pos = self.get_password_input_position()
        login_pos = self.get_login_button_position()

        if not all([user_pos, pass_pos, login_pos]):
            return None

        user_b64 = base64.b64encode(username.encode('utf-8')).decode('ascii')
        pass_b64 = base64.b64encode(password.encode('utf-8')).decode('ascii')

        if use_clipboard:
            input_block = '''
[System.Windows.Forms.Clipboard]::Clear()
Start-Sleep -Milliseconds 100
[System.Windows.Forms.Clipboard]::SetText($user)
Start-Sleep -Milliseconds 100
[Win32]::keybd_event([Win32]::VK_CONTROL, 0, [Win32]::KEYEVENTF_KEYDOWN, [IntPtr]::Zero) | Out-Null
[Win32]::keybd_event([Win32]::VK_V, 0, [Win32]::KEYEVENTF_KEYDOWN, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 50
[Win32]::keybd_event([Win32]::VK_V, 0, [Win32]::KEYEVENTF_KEYUP, [IntPtr]::Zero) | Out-Null
[Win32]::keybd_event([Win32]::VK_CONTROL, 0, [Win32]::KEYEVENTF_KEYUP, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 200
[System.Windows.Forms.SendKeys]::SendWait("{{TAB}}")
Start-Sleep -Milliseconds 300
[System.Windows.Forms.Clipboard]::SetText($pass)
Start-Sleep -Milliseconds 100
[Win32]::keybd_event([Win32]::VK_CONTROL, 0, [Win32]::KEYEVENTF_KEYDOWN, [IntPtr]::Zero) | Out-Null
[Win32]::keybd_event([Win32]::VK_V, 0, [Win32]::KEYEVENTF_KEYDOWN, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 50
[Win32]::keybd_event([Win32]::VK_V, 0, [Win32]::KEYEVENTF_KEYUP, [IntPtr]::Zero) | Out-Null
[Win32]::keybd_event([Win32]::VK_CONTROL, 0, [Win32]::KEYEVENTF_KEYUP, [IntPtr]::Zero) | Out-Null
'''
        else:
            input_block = '''
[System.Windows.Forms.SendKeys]::SendWait($user)
Start-Sleep -Milliseconds 200
[System.Windows.Forms.SendKeys]::SendWait("{{TAB}}")
Start-Sleep -Milliseconds 300
[System.Windows.Forms.SendKeys]::SendWait($pass)
Start-Sleep -Milliseconds 200
'''

        return PowerShellScript.build(
            f'''
$handle = {self.handle}
$userX = {user_pos[0]}; $userY = {user_pos[1]}
$passX = {pass_pos[0]}; $passY = {pass_pos[1]}
$loginX = {login_pos[0]}; $loginY = {login_pos[1]}
$user = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String("{user_b64}"))
$pass = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String("{pass_b64}"))

$screenWidth = [Win32]::GetSystemMetrics(0)
$screenHeight = [Win32]::GetSystemMetrics(1)

function Normalize-Coord([int]$x, [int]$y) {{
    return @([int]($x * 65535 / $screenWidth), [int]($y * 65535 / $screenHeight))
}}

$norm = Normalize-Coord $userX $userY
[Win32]::SetCursorPos($userX, $userY) | Out-Null
Start-Sleep -Milliseconds 100
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTDOWN -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $norm[0], $norm[1], 0, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 50
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTUP -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $norm[0], $norm[1], 0, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 200

{input_block}

[System.Windows.Forms.SendKeys]::SendWait("{{TAB}}")
Start-Sleep -Milliseconds 300

$norm = Normalize-Coord $loginX $loginY
[Win32]::SetCursorPos($loginX, $loginY) | Out-Null
Start-Sleep -Milliseconds 100
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTDOWN -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $norm[0], $norm[1], 0, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 50
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTUP -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $norm[0], $norm[1], 0, [IntPtr]::Zero) | Out-Null

Write-Host "LOGIN_OK"
'''
        )

    def do_login(self, username: str = None, password: str = None) -> bool:
        if not self.is_valid():
            self._logger.error("Window handle is invalid")
            return False

        cfg = self._config
        username = username or cfg['username']
        password = password or cfg['password']

        self._logger.info(f"Executing login for user: {username}")

        self.bring_to_top()
        time.sleep(self._config['window_activate_delay'])

        script = self._build_login_script(username, password, use_clipboard=False)
        if script is None:
            self._logger.error("Cannot get control positions")
            return False

        try:
            result = run_powershell_output(script, timeout=30)
            success = "LOGIN_OK" in result
            if success:
                self._logger.info("Login command sent successfully")
            else:
                self._logger.warning(f"Login command may have failed: {result}")
            return success
        except Exception as e:
            self._logger.error(f"Error during login: {e}")
            return False

    def do_login_with_clipboard(self, username: str = None, password: str = None) -> bool:
        if not self.is_valid():
            return False

        cfg = self._config
        username = username or cfg['username']
        password = password or cfg['password']

        self._logger.info(f"Executing login with clipboard for user: {username}")

        self.bring_to_top()
        time.sleep(self._config['window_activate_delay'])

        script = self._build_login_script(username, password, use_clipboard=True)
        if script is None:
            self._logger.error("Cannot get control positions")
            return False

        try:
            result = run_powershell_output(script, timeout=30)
            success = "LOGIN_OK" in result
            return success
        except Exception as e:
            self._logger.error(f"Error during clipboard login: {e}")
            return False

    def find_control(self, name: str) -> Optional[List[Dict[str, Any]]]:
        if not self.is_valid():
            return None
        try:
            return find_control_by_name(self.handle, name)
        except Exception as e:
            self._logger.error(f"Error finding control '{name}': {e}")
            return None

    def get_controls(self) -> Optional[List[Dict[str, Any]]]:
        if not self.is_valid():
            return None
        try:
            return get_all_controls(self.handle)
        except Exception as e:
            self._logger.error(f"Error getting controls: {e}")
            return None

    def dump_info(self) -> Dict[str, Any]:
        info = {
            'handle': self.handle,
            'rect': self.rect,
            'is_valid': self.is_valid(),
            'is_scan_login': self.is_scan_login_page() if self.is_valid() else None,
            'controls': None,
        }
        if self.is_valid():
            try:
                info['controls'] = self.get_controls()
            except Exception:
                pass
        return info

    def __repr__(self) -> str:
        return f"TdxwWindow(handle={self.handle}, rect={self.rect})"
