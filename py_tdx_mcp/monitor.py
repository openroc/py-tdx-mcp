"""tdxw.exe 进程监控与自动重启"""
import asyncio
import logging
import os
import subprocess
import tempfile
from pathlib import Path


CHECK_INTERVAL = 5          # 检查间隔（秒）
REINIT_RETRIES = 30         # 池重试次数
REINIT_RETRY_DELAY = 1      # 重试间隔（秒）
POST_START_WAIT = 3         # 启动 tdxw 后等待（秒）
START_COOLDOWN = 15         # 启动冷却（秒）


def _ps_escape(s: str) -> str:
    """PowerShell 单引号字符串转义"""
    return s.replace("'", "''")


class TdxMonitor:
    """监控 tdxw.exe 进程，异常退出时自动重启并重新初始化 TQ 工作池"""

    def __init__(self, tdxw_path: str, pool):
        self.tdxw_path = tdxw_path
        self.mock_folder = str(Path(tdxw_path).parent)
        self.shortcut_path = str(Path(tdxw_path).parent / "TdxW_Shortcut.lnk")
        # 如果原目录不可写，降级到 TEMP
        if not os.access(str(Path(tdxw_path).parent), os.W_OK):
            self.shortcut_path = os.path.join(tempfile.gettempdir(), "TdxW_Shortcut.lnk")
        self.pool = pool
        self.logger = logging.getLogger("tdx")
        self._running = False
        self._task: asyncio.Task | None = None
        self._last_was_running = True
        self._last_start_attempt = 0.0

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    @staticmethod
    def _is_running() -> bool:
        try:
            r = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq TdxW.exe", "/NH"],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return "TdxW.exe" in r.stdout
        except Exception:
            return False

    def _ensure_shortcut(self):
        """使用 PowerShell COM 创建快捷方式（实现自动登录）"""
        if os.path.isfile(self.shortcut_path):
            return True
        self.logger.info("正在创建快捷方式: %s", self.shortcut_path)
        script = (
            "$shell = New-Object -ComObject WScript.Shell\n"
            f"$shortcut = $shell.CreateShortcut('{_ps_escape(self.shortcut_path)}')\n"
            f"$shortcut.TargetPath = '{_ps_escape(self.tdxw_path)}'\n"
            f"$shortcut.WorkingDirectory = '{_ps_escape(self.mock_folder)}'\n"
            "$shortcut.Save()\n"
            f"if (Test-Path '{_ps_escape(self.shortcut_path)}') {{ exit 0 }} else {{ exit 1 }}"
        )
        try:
            r = subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-NoProfile", "-Command", "-"],
                input=script, capture_output=True, text=True, timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if r.returncode == 0:
                self.logger.info("快捷方式已创建: %s", self.shortcut_path)
                return True
            self.logger.warning("快捷方式创建失败: %s", r.stderr.strip() or r.stdout.strip())
            return False
        except Exception as e:
            self.logger.warning("快捷方式创建异常: %s", e)
            return False

    async def _start_tdxw(self) -> bool:
        now = __import__("time").time()
        if now - self._last_start_attempt < START_COOLDOWN:
            self.logger.info("启动冷却中，跳过")
            return False
        self._last_start_attempt = now

        if not os.path.isfile(self.tdxw_path):
            self.logger.error("TdxW.exe 不存在: %s", self.tdxw_path)
            return False

        self.logger.info("========== 开始启动 TdxW.exe ==========")

        # 方案0：快捷方式优先（自动登录）
        self._ensure_shortcut()
        if os.path.isfile(self.shortcut_path):
            self.logger.info("方案0: 使用快捷方式启动: %s", self.shortcut_path)
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "", self.shortcut_path],
                    cwd=self.mock_folder, shell=True, close_fds=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                await asyncio.sleep(POST_START_WAIT)
                if self._is_running():
                    self.logger.info("TdxW.exe 已启动（快捷方式）")
                    return True
                self.logger.warning("快捷方式启动失败，尝试备选方案")
            except Exception as e:
                self.logger.warning("快捷方式启动异常: %s", e)

        # 方案1：直接启动 exe
        self.logger.info("方案1: 直接启动 TdxW.exe: %s", self.tdxw_path)
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", self.tdxw_path],
                cwd=self.mock_folder, shell=True, close_fds=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            await asyncio.sleep(POST_START_WAIT)
            if self._is_running():
                self.logger.info("TdxW.exe 已启动（直接启动）")
                return True
            self.logger.error("所有启动方案均失败")
            return False
        except Exception as e:
            self.logger.error("TdxW.exe 启动失败: %s", e)
            return False

    async def _run(self):
        await asyncio.sleep(POST_START_WAIT)
        self._ensure_shortcut()
        while self._running:
            try:
                running = self._is_running()
                if running:
                    self._last_was_running = True
                else:
                    self.logger.warning("TdxW.exe 未运行")
                    if self._last_was_running:
                        self.logger.warning("TdxW.exe 异常退出，准备重启")
                    await self._start_tdxw()
                    await asyncio.sleep(POST_START_WAIT)
                    for attempt in range(REINIT_RETRIES):
                        try:
                            await self.pool.reinitialize()
                            self.logger.info("TQ 工作池重新初始化成功")
                            break
                        except Exception as e:
                            self.logger.warning(
                                "TQ 池重试 %d/%d 失败: %s",
                                attempt + 1, REINIT_RETRIES, e,
                            )
                            await asyncio.sleep(REINIT_RETRY_DELAY)
                    else:
                        self.logger.error("TQ 工作池重新初始化失败，已达最大重试次数")
                    self._last_was_running = False
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error("TdxMonitor 异常: %s", e)
            await asyncio.sleep(CHECK_INTERVAL)
