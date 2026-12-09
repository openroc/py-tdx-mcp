"""客户端监控的启动判据回归测试。

覆盖 2026-12-09 13:27 实测到的故障：快捷方式其实**已经把客户端拉起来了**，
但监控用 10 秒陈旧缓存判断"是否启动成功" → 误判失败 → 走备选方案又启动了
一个客户端实例 → 两个实例抢同一个 TQ 会话 → 所有 run_id 失效 → 大面积失败。
"""
import pytest

from py_tdx_mcp import monitor as monitor_module
from py_tdx_mcp.monitor import TdxMonitor


def make_monitor(tmp_path) -> TdxMonitor:
    exe = tmp_path / "TdxW.exe"
    exe.write_text("x", encoding="utf-8")
    # 快捷方式已存在 → 不会走 COM 创建逻辑
    (tmp_path / "TdxW_Shortcut.lnk").write_text("x", encoding="utf-8")
    return TdxMonitor(str(exe), pool=None)


@pytest.mark.asyncio
async def test_start_verification_does_not_use_stale_cache(tmp_path, monkeypatch):
    """启动后必须用新鲜检测：缓存里是启动前的 False。"""
    monitor = make_monitor(tmp_path)

    popen_calls = []

    def fake_popen(*args, **kwargs):
        popen_calls.append(args)
        return None

    monkeypatch.setattr(monitor_module.subprocess, "Popen", fake_popen)

    # 第一次检测（启动前）说没在跑，之后说在跑
    calls = {"n": 0}

    def fake_is_running():
        calls["n"] += 1
        return calls["n"] > 1

    monkeypatch.setattr(monitor, "_is_running", fake_is_running)

    ok = await monitor._start_tdxw()

    assert ok is True, "客户端已启动却被判为失败"
    # 关键：只启动了一次，没有再走备选方案启动第二个实例
    assert len(popen_calls) == 1, popen_calls


@pytest.mark.asyncio
async def test_start_reports_failure_when_client_never_appears(tmp_path, monkeypatch):
    """进程真的没起来时，要如实报告失败（不能无限重试启动）。"""
    monitor = make_monitor(tmp_path)

    popen_calls = []

    def fake_popen(*args, **kwargs):
        popen_calls.append(args)
        return None

    monkeypatch.setattr(monitor_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(monitor, "_is_running", lambda: False)

    # 缩短确认等待时间，避免测试等满 12s
    monkeypatch.setattr(monitor_module, "POST_START_VERIFY", 0.2)

    ok = await monitor._start_tdxw()

    assert ok is False
    # 两个方案都试过（快捷方式 + 直接启动）
    assert len(popen_calls) == 2, popen_calls
