# -*- coding: utf-8 -*-
import subprocess
import os
import sys
import locale
import base64
import ctypes
from ctypes import wintypes


def get_powershell_path():
    if os.path.exists(r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'):
        return r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
    if os.path.exists(r'/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'):
        return r'/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
    if os.path.exists(r'C:\Windows\Syswow64\WindowsPowerShell\v1.0\powershell.exe'):
        return r'C:\Windows\Syswow64\WindowsPowerShell\v1.0\powershell.exe'
    raise FileNotFoundError("找不到 PowerShell")

POWERSHELL_PATH = get_powershell_path()


def get_output_encoding():
    if sys.platform == 'win32':
        try:
            return locale.getdefaultlocale()[1] or 'gbk'
        except Exception:
            return 'gbk'
    return 'utf-8'

ENCODING = get_output_encoding()


def run_powershell(script, timeout=30, check=True):
    try:
        result = subprocess.run(
            [POWERSHELL_PATH, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout
        )
        if check and result.returncode != 0:
            stderr = result.stderr.decode(ENCODING, errors='ignore')
            raise RuntimeError(f"PowerShell error: {stderr}")
        return result
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"PowerShell script timeout after {timeout}s")
    except FileNotFoundError:
        raise RuntimeError(f"PowerShell not found at {POWERSHELL_PATH}")


def run_powershell_output(script, timeout=30):
    result = run_powershell(script, timeout=timeout, check=False)
    return result.stdout.decode(ENCODING, errors='ignore').strip()


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_MOVE = 0x0001

SW_RESTORE = 9
HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001

VK_TAB = 0x09
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_V = 0x56
VK_SHIFT = 0x10
VK_ESCAPE = 0x1B

KEYEVENTF_KEYDOWN = 0x0000
KEYEVENTF_KEYUP = 0x0002


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG),
                ("y", wintypes.LONG)]


class Win32Api:
    _user32 = None

    @staticmethod
    def get_user32():
        if Win32Api._user32 is None:
            Win32Api._user32 = ctypes.windll.user32
        return Win32Api._user32

    @staticmethod
    def get_window_rect(hwnd):
        user32 = Win32Api.get_user32()
        rect = RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return {
                'left': rect.left,
                'top': rect.top,
                'right': rect.right,
                'bottom': rect.bottom
            }
        return None

    @staticmethod
    def get_client_rect(hwnd):
        user32 = Win32Api.get_user32()
        rect = RECT()
        if user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return {
                'left': rect.left,
                'top': rect.top,
                'right': rect.right,
                'bottom': rect.bottom
            }
        return None

    @staticmethod
    def set_cursor_pos(x, y):
        user32 = Win32Api.get_user32()
        return user32.SetCursorPos(x, y)

    @staticmethod
    def get_cursor_pos():
        user32 = Win32Api.get_user32()
        point = POINT()
        if user32.GetCursorPos(ctypes.byref(point)):
            return (point.x, point.y)
        return None

    @staticmethod
    def set_foreground_window(hwnd):
        user32 = Win32Api.get_user32()
        return user32.SetForegroundWindow(hwnd)

    @staticmethod
    def show_window(hwnd, cmd_show=SW_RESTORE):
        user32 = Win32Api.get_user32()
        return user32.ShowWindow(hwnd, cmd_show)

    @staticmethod
    def set_window_pos(hwnd, hwnd_insert_after, x, y, cx, cy, flags):
        user32 = Win32Api.get_user32()
        return user32.SetWindowPos(hwnd, hwnd_insert_after, x, y, cx, cy, flags)

    @staticmethod
    def get_window_text(hwnd):
        user32 = Win32Api.get_user32()
        length = user32.GetWindowTextLengthW(hwnd) + 1
        buffer = ctypes.create_unicode_buffer(length)
        user32.GetWindowTextW(hwnd, buffer, length)
        return buffer.value

    @staticmethod
    def mouse_click(x, y, use_absolute=True):
        user32 = Win32Api.get_user32()
        Win32Api.set_cursor_pos(x, y)
        ctypes.windll.kernel32.Sleep(50)
        if use_absolute:
            screen_width = ctypes.windll.user32.GetSystemMetrics(0)
            screen_height = ctypes.windll.user32.GetSystemMetrics(1)
            norm_x = int(x * 65535 / screen_width)
            norm_y = int(y * 65535 / screen_height)
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN | MOUSEEVENTF_ABSOLUTE, norm_x, norm_y, 0, None)
            ctypes.windll.kernel32.Sleep(50)
            user32.mouse_event(MOUSEEVENTF_LEFTUP | MOUSEEVENTF_ABSOLUTE, norm_x, norm_y, 0, None)
        else:
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
            ctypes.windll.kernel32.Sleep(50)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)


class PowerShellScript:
    PWSH_HEADER = '''Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32 {
    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")]
    public static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")]
    public static extern void mouse_event(uint dwFlags, int dx, int dy, int dwData, IntPtr dwExtraInfo);
    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")]
    public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
    [DllImport("user32.dll")]
    public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, IntPtr dwExtraInfo);
    [DllImport("user32.dll")]
    public static extern int GetSystemMetrics(int nIndex);

    public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
    public const uint MOUSEEVENTF_LEFTUP = 0x0004;
    public const uint MOUSEEVENTF_ABSOLUTE = 0x8000;
    public const int SW_RESTORE = 9;
    public static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
    public const uint SWP_NOMOVE = 0x0002;
    public const uint SWP_NOSIZE = 0x0001;
    public const uint KEYEVENTF_KEYDOWN = 0x0000;
    public const uint KEYEVENTF_KEYUP = 0x0002;
    public const byte VK_TAB = 0x09;
    public const byte VK_RETURN = 0x0D;
    public const byte VK_CONTROL = 0x11;
    public const byte VK_V = 0x56;

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
Add-Type -AssemblyName System.Windows.Forms
'''

    @classmethod
    def build(cls, *parts):
        return cls.PWSH_HEADER + "\n".join(parts)


def get_tdxw_handle():
    script = '''Get-Process -Name TdxW -ErrorAction SilentlyContinue |
                Select-Object -First 1 |
                ForEach-Object { $_.MainWindowHandle }'''
    try:
        result = run_powershell_output(script, timeout=10)
        return int(result)
    except (ValueError, Exception):
        return None


def bring_window_to_top(handle):
    script = PowerShellScript.build(f'''
$handle = {handle}
[Win32]::ShowWindow($handle, [Win32]::SW_RESTORE) | Out-Null
Start-Sleep -Milliseconds 100
[Win32]::SetWindowPos($handle, [Win32]::HWND_TOPMOST, 0, 0, 0, 0, [Win32]::SWP_NOMOVE -bor [Win32]::SWP_NOSIZE) | Out-Null
Start-Sleep -Milliseconds 100
[Win32]::SetForegroundWindow($handle) | Out-Null
Start-Sleep -Milliseconds 200
Write-Host "TOP_OK"
''')
    result = run_powershell_output(script, timeout=10)
    return "TOP_OK" in result


def get_window_rect(handle):
    script = PowerShellScript.build(f'''
$handle = {handle}
$rect = New-Object Win32+RECT
[Win32]::GetWindowRect($handle, [ref]$rect) | Out-Null
Write-Host ("RECT:" + $rect.Left + "," + $rect.Top + "," + $rect.Right + "," + $rect.Bottom)
''')
    try:
        result = run_powershell_output(script, timeout=10)
        for line in result.split('\n'):
            if line.startswith('RECT:'):
                parts = line[5:].split(',')
                return {
                    'left': int(parts[0]),
                    'top': int(parts[1]),
                    'right': int(parts[2]),
                    'bottom': int(parts[3])
                }
    except Exception:
        pass
    return None


def is_scan_login_window(handle):
    script = f'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$e = [System.Windows.Automation.AutomationElement]::FromHandle({handle})
$c = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, "扫码登录")
$r = $e.FindAll([System.Windows.Automation.TreeScope]::Descendants, $c)
if ($r.Count -gt 0) {{ Write-Host "TRUE" }} else {{ Write-Host "FALSE" }}
'''
    try:
        result = run_powershell_output(script, timeout=10)
        return "TRUE" in result
    except Exception:
        return False


def close_window_by_button(handle, offset_x=-25, offset_y=8):
    script = PowerShellScript.build(
        f'''
$handle = {handle}
$windowRect = New-Object Win32+RECT
[Win32]::GetWindowRect($handle, [ref]$windowRect) | Out-Null
$screenWidth = [Win32]::GetSystemMetrics(0)
$screenHeight = [Win32]::GetSystemMetrics(1)
$x = $windowRect.Right + {offset_x}
$y = $windowRect.Top + {offset_y}
$normX = [int]($x * 65535 / $screenWidth)
$normY = [int]($y * 65535 / $screenHeight)
[Win32]::SetCursorPos($x, $y) | Out-Null
Start-Sleep -Milliseconds 100
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTDOWN -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $normX, $normY, 0, [IntPtr]::Zero) | Out-Null
Start-Sleep -Milliseconds 50
[Win32]::mouse_event([Win32]::MOUSEEVENTF_LEFTUP -bor [Win32]::MOUSEEVENTF_ABSOLUTE, $normX, $normY, 0, [IntPtr]::Zero) | Out-Null
Write-Host "CLOSE_OK"
'''
    )
    try:
        result = run_powershell_output(script, timeout=10)
        return "CLOSE_OK" in result
    except Exception:
        return False


def find_control_by_name(handle, name, include_children=True):
    name_b64 = base64.b64encode(name.encode('utf-8')).decode('ascii')
    scope = "Descendants" if include_children else "Children"
    script = f'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$name = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String("{name_b64}"))
$e = [System.Windows.Automation.AutomationElement]::FromHandle({handle})
$c = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, $name)
$r = $e.FindAll([System.Windows.Automation.TreeScope]::{scope}, $c)
$results = @()
foreach ($item in $r) {{
    $rect = $item.Current.BoundingRectangle
    $results += [PSCustomObject]@{{
        Name = $item.Current.Name
        Type = $item.Current.ControlType.ProgrammaticName
        ClassName = $item.Current.ClassName
        X = [int]$rect.X
        Y = [int]$rect.Y
        Width = [int]$rect.Width
        Height = [int]$rect.Height
    }}
}}
$results | ConvertTo-Json -Compress
'''
    try:
        import json
        result = run_powershell_output(script, timeout=30)
        if result:
            return json.loads(result)
        return []
    except Exception:
        return None


def get_all_controls(handle):
    script = f'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$e = [System.Windows.Automation.AutomationElement]::FromHandle({handle})
$condition = [System.Windows.Automation.Condition]::TrueCondition
$all = $e.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
$results = @()
foreach ($c in $all) {{
    $rect = $c.Current.BoundingRectangle
    if (-not $rect.IsEmpty) {{
        $results += [PSCustomObject]@{{
            Name = $c.Current.Name
            Type = $c.Current.ControlType.ProgrammaticName
            ClassName = $c.Current.ClassName
            X = [int]$rect.X
            Y = [int]$rect.Y
            Width = [int]$rect.Width
            Height = [int]$rect.Height
        }}
    }}
}}
$results | ConvertTo-Json -Compress
'''
    try:
        import json
        result = run_powershell_output(script, timeout=30)
        if result:
            data = json.loads(result)
            return data if isinstance(data, list) else [data]
        return []
    except Exception:
        return None
