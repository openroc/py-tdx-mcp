"""tdxw.exe 进程监控与自动重启"""
import asyncio
import logging
import subprocess
import time

CHECK_INTERVAL = 5         # 检查间隔（秒）
REINIT_RETRIES = 30        # 池重试次数
REINIT_RETRY_DELAY = 1     # 重试间隔（秒）
POST_START_WAIT = 3        # 启动 tdxw 后等待（秒）


class TdxMonitor:
    """监控 tdxw.exe 进程，异常退出时自动重启并重新初始化 TQ 工作池"""

    def __init__(self, tdxw_path: str, pool):
        self.tdxw_path = tdxw_path
        self.pool = pool
        self.logger = logging.getLogger("tdx")
        self._running = False
        self._task: asyncio.Task | None = None
        self._last_was_running = True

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

    def _is_running(self) -> bool:
        try:
            r = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq TdxW.exe", "/NH"],
                capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return "TdxW.exe" in r.stdout
        except Exception:
            return False

    async def _start_tdxw(self) -> bool:
        self.logger.info("正在启动 TdxW.exe: %s", self.tdxw_path)
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", self.tdxw_path],
                shell=True, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.logger.info("TdxW.exe 已启动")
            return True
        except Exception as e:
            self.logger.error("TdxW.exe 启动失败: %s", e)
            return False

    async def _run(self):
        await asyncio.sleep(POST_START_WAIT)  # 启动后先等待，避免刚启动时的误判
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
                    # 重试初始化池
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
