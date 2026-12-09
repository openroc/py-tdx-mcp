"""tdxw.exe 进程监控 + GUI 登录检测 + 自动重启"""
import asyncio
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path


CHECK_INTERVAL = 5            # 进程检查间隔（秒）
POST_START_WAIT = 3           # 启动 tdxw 后等待窗口出现的时间（秒）
POST_START_VERIFY = 12        # 启动后确认进程真的出现（最多等多久，秒）
START_COOLDOWN = 15           # 启动冷却（秒）
LOGIN_RETRY_COOLDOWN = 15     # GUI 登录重试冷却（秒）
GUI_LOGIN_TIMEOUT = 30        # 每次登录尝试等待窗口的最长时间（秒）
GUI_CHECK_INTERVAL = 30       # GUI 状态周期性检查间隔（秒）
MAX_LOGIN_RETRIES = 10        # 最大登录重试次数（之后停止自动重试）


def _ps_escape(s: str) -> str:
    """PowerShell 单引号字符串转义"""
    return s.replace("'", "''")


class TdxMonitor:
    """
    监控 tdxw.exe 进程和 GUI 登录状态。

    状态流：
      NORMAL → 检测到进程不在 → 启动 tdxw → LOGIN_PENDING
      LOGIN_PENDING → 登录成功 → pool.reinitialize() → NORMAL
      LOGIN_PENDING → 登录失败 → 冷却后重试
      NORMAL → 周期性 GUI 检测 → 发现登录页 → 自动重新登录
                       → 进程消失 → 重启
    """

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

        # 登录/重试状态
        self.login_helper = None
        self._login_attempts = 0
        self._last_login_attempt = 0.0
        self._last_gui_check = 0.0

        # 启动状态
        self._last_start_attempt = 0.0

        # 进程检测结果缓存（_is_running 每次都会拉起一个 PowerShell 进程）
        self._running_state = False
        self._running_state_time = 0.0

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
        # 方法1: PowerShell .NET API（无控制台依赖，无编码问题）
        try:
            r = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "[Diagnostics.Process.GetProcessesByName('TdxW')].Count -gt 0",
                ],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if r.stdout.strip() == "True":
                return True
        except Exception as e:
            self.logger.debug("PowerShell 进程检测失败: %s", e)

        # 方法2: tasklist 回退（不区分大小写）
        try:
            r = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq TdxW.exe", "/NH"],
                capture_output=True, text=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return "tdxw.exe" in r.stdout.lower()
        except Exception as e:
            self.logger.warning("tasklist 进程检测失败: %s", e)
            return True  # fail-safe: 不确定时不启动新实例

    async def is_running_cached(self, max_age: float = 10.0) -> bool:
        """带缓存的进程检测。

        _is_running() 每次都会拉起一个 PowerShell 进程（几百毫秒），
        调用方（如启动建池流程）不应该高频重复调用。
        进程检测走 executor，避免阻塞事件循环。
        """
        now = time.time()
        if self._running_state_time and now - self._running_state_time < max_age:
            return self._running_state
        loop = asyncio.get_event_loop()
        self._running_state = await loop.run_in_executor(None, self._is_running)
        self._running_state_time = time.time()
        return self._running_state

    async def _check_running_fresh(self) -> bool:
        """进程检测（**不走缓存**）。

        用于"刚启动完，确认是不是真的起来了"：缓存里存的是启动**之前**的结果
        （10s 内有效），拿它判断启动结果必然失败 → 误报"启动失败" →
        接着走备选方案又启动一个客户端实例（实测 2026-12-09 13:27 就是这样：
        快捷方式其实把客户端拉起来了，监控却判失败并再启了一个）。
        """
        loop = asyncio.get_event_loop()
        running = await loop.run_in_executor(None, self._is_running)
        self._running_state = running
        self._running_state_time = time.time()
        return running

    async def _wait_running(self, timeout: float = POST_START_VERIFY) -> bool:
        """等待客户端进程出现（每次都用新鲜检测，不用缓存）。"""
        deadline = time.monotonic() + timeout
        while True:
            if await self._check_running_fresh():
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(2.0)

    def kill_tdxw(self) -> bool:
        """强制结束 tdxw.exe 进程（进程还在但 TQ 已死时使用）。

        按可执行文件路径精确匹配，避免误杀机器上其它目录的 TdxW.exe 实例。

        注意：内部是同步的 PowerShell 调用（最长 20s），调用方在事件循环里
        必须走 kill_tdxw_async()，否则会卡住整个服务器。
        """
        # 注意：这里必须用字符串拼接而不是 .format()/f-string。
        # PowerShell 脚本里有大量 { }（Where-Object { ... }、ForEach-Object { ... }），
        # 用 .format() 时必须写成 {{ }}，漏一处就会把 "{ $_.Path ... }" 当成字段名，
        # 抛 KeyError(' $_')，导致"重启客户端"永远不生效。
        script = (
            "$target = '" + _ps_escape(self.tdxw_path) + "'\n"
            "$killed = 0\n"
            "Get-Process -Name TdxW -ErrorAction SilentlyContinue | "
            "Where-Object { $_.Path -eq $target } | "
            "ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue; $killed++ }\n"
            "Write-Output $killed\n"
        )
        try:
            r = subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-NoProfile", "-Command", "-"],
                input=script, capture_output=True, text=True, timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            out = (r.stdout or "").strip().splitlines()
            killed = out[-1].strip() if out else ""
            if killed.isdigit() and int(killed) > 0:
                self.logger.info("TdxW.exe 进程已强制结束（%s 个）", killed)
                return True
            self.logger.warning(
                "未找到匹配的 TdxW.exe 进程（路径 %s）", self.tdxw_path
            )
            return False
        except Exception as e:
            self.logger.warning("结束 TdxW.exe 异常: %s", e)
            return False

    async def kill_tdxw_async(self) -> bool:
        """kill_tdxw 的异步版本：PowerShell 调用走 executor，不阻塞事件循环。"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.kill_tdxw)

    async def request_restart(self, reason: str = "") -> bool:
        """请求重启 tdxw.exe 客户端。

        只负责结束进程，随后交回监控主循环，由它走标准流程
        （检测到进程消失 → 启动 → GUI 登录 → 池重建）。
        """
        self.logger.warning("请求重启 TdxW.exe 客户端: %s", reason or "未说明原因")
        killed = await self.kill_tdxw_async()
        if killed:
            # 让 HealthCheckLoop 在客户端重启窗口内跳过探针
            self.pool._monitor_restart_pending = True
            return True
        # 进程可能本来就不在（或杀不掉）→ 交由监控主循环 5 秒内自行检测
        self.logger.warning("未能结束 TdxW.exe 进程，交由监控主循环处理")
        return False

    async def _ensure_shortcut_async(self) -> bool:
        """_ensure_shortcut 的异步版本：PowerShell 调用走 executor。"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._ensure_shortcut)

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
        now = time.time()
        if now - self._last_start_attempt < START_COOLDOWN:
            self.logger.info("启动冷却中，跳过")
            return False

        if not os.path.isfile(self.tdxw_path):
            self.logger.error("TdxW.exe 不存在: %s", self.tdxw_path)
            return False

        self.logger.info("========== 开始启动 TdxW.exe ==========")

        started = False
        # 方案0：快捷方式优先（自动登录）
        await self._ensure_shortcut_async()
        if os.path.isfile(self.shortcut_path):
            self.logger.info("方案0: 使用快捷方式启动: %s", self.shortcut_path)
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "", self.shortcut_path],
                    cwd=self.mock_folder, shell=True, close_fds=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                await asyncio.sleep(POST_START_WAIT)
                if await self._wait_running(POST_START_VERIFY):
                    self.logger.info("TdxW.exe 已启动（快捷方式）")
                    started = True
                else:
                    self.logger.warning("快捷方式启动后仍未检测到进程，尝试备选方案")
            except Exception as e:
                self.logger.warning("快捷方式启动异常: %s", e)

        # 方案1：直接启动 exe
        if not started:
            self.logger.info("方案1: 直接启动 TdxW.exe: %s", self.tdxw_path)
            try:
                subprocess.Popen(
                    ["cmd", "/c", "start", "", self.tdxw_path],
                    cwd=self.mock_folder, shell=True, close_fds=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                await asyncio.sleep(POST_START_WAIT)
                if await self._wait_running(POST_START_VERIFY):
                    self.logger.info("TdxW.exe 已启动（直接启动）")
                    started = True
                else:
                    self.logger.error("所有启动方案均失败")
            except Exception as e:
                self.logger.error("TdxW.exe 启动失败: %s", e)

        if started:
            self._last_start_attempt = now
            return True
        return False

    async def _run(self):
        await asyncio.sleep(POST_START_WAIT)
        await self._ensure_shortcut_async()

        while self._running:
            try:
                running = await self.is_running_cached()
                now = time.time()
                self.logger.debug("TdxW.exe 检测结果: %s", "运行中" if running else "未运行")

                if not running:
                    await self._handle_process_down()
                else:
                    await self._handle_process_up(now)

            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error("TdxMonitor 异常: %s", e)

            await asyncio.sleep(CHECK_INTERVAL)

    async def _handle_process_down(self):
        """tdxw.exe 进程不存在 → 启动它"""
        self.logger.warning("TdxW.exe 未运行，准备启动")
        # P0-2: flag 在此处设置（startup 结果未知），由 _handle_process_up 在
        # 登录成功后清除；若 startup 失败或登录放弃，由 finally 清除
        self.pool._monitor_restart_pending = True
        self._login_attempts = 0
        try:
            # 先标记"待登录"，再启动客户端：
            # 否则启动完成到 mark_pending 之间存在窗口，调用方可能误判客户端已就绪
            if self.login_helper:
                self.login_helper.mark_pending()
            ok = await self._start_tdxw()
            if ok:
                await asyncio.sleep(POST_START_WAIT)
                if self.login_helper:
                    # 有登录辅助 → 保持 pending，由 _handle_process_up 完成登录
                    self.logger.info("TdxW.exe 已启动，等待 GUI 登录")
                    return
                # 无登录辅助 → 立即 reinit
                self.logger.info("TdxW.exe 已启动，初始化工作进程")
                if not self.pool._bootstrap_done:
                    # 首次建池由启动流程（_bootstrap_pool）负责，避免重复重建
                    self.logger.info("工作池尚未建立，交由启动流程处理")
                    return
                ok = await self.pool.reinitialize()
                if not ok:
                    self.logger.error("TdxW.exe 已启动，但 TQ 工作池初始化失败（客户端尚未就绪？）")
            else:
                self.logger.error("TdxW.exe 启动失败")
        finally:
            # P0-2: 无 login_helper 时清除 flag；有 login_helper 时保持 True
            # 直到 _handle_process_up 的登录成功路径将其清除
            if not self.login_helper or not self.login_helper.pending:
                self.pool._monitor_restart_pending = False

    async def _handle_process_up(self, now: float):
        """tdxw.exe 进程在运行 → 检查是否需要 GUI 登录"""

        # --- Case 1: 登录待处理（刚启动或上次失败）---
        if self.login_helper and self.login_helper.pending:
            # 让 HealthCheckLoop 在整个登录窗口内跳过探针
            self.pool._monitor_restart_pending = True

            if self._login_attempts >= MAX_LOGIN_RETRIES:
                self.logger.error("GUI 登录已重试 %d 次，放弃自动登录", MAX_LOGIN_RETRIES)
                self.pool._monitor_restart_pending = False
                self.login_helper.mark_abandoned()
                return

            if now - self._last_login_attempt < LOGIN_RETRY_COOLDOWN:
                return

            self._last_login_attempt = now
            self._login_attempts += 1
            self.logger.info(
                "尝试 GUI 登录（第 %d/%d 次）",
                self._login_attempts, MAX_LOGIN_RETRIES,
            )

            ok = await self.login_helper.wait_and_login(timeout=GUI_LOGIN_TIMEOUT)
            if ok:
                self.pool._monitor_restart_pending = False
                self.logger.info("GUI 登录成功，初始化工作进程")
                if not self.pool._bootstrap_done:
                    # 首次建池由启动流程负责
                    self.logger.info("工作池尚未建立，交由启动流程处理")
                    return
                ok = await self.pool.reinitialize()
                if not ok:
                    self.logger.error("GUI 登录成功，但 TQ 工作池初始化失败")
                self._login_attempts = 0
            else:
                self.logger.error(
                    "GUI 登录失败，%s 秒后重试", LOGIN_RETRY_COOLDOWN,
                )
            return

        # --- Case 2: 已登录，周期性 GUI 健康检查 ---
        if self.login_helper and self.login_helper.succeeded:
            if now - self._last_gui_check < GUI_CHECK_INTERVAL:
                return
            self._last_gui_check = now

            self.logger.debug("执行周期性 GUI 状态检测")
            await self.login_helper.check_and_login(timeout=15.0)
