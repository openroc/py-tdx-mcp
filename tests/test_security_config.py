"""安全与配置层的单元测试（不需要运行中的 MCP 服务）。

覆盖深度审核里的：

- M14：``send_file`` 的目录白名单（``TDX_SEND_FILE_ROOTS``）—— 默认不配置即不限制
  （保持历史行为），配置后只允许白名单目录下的文件，且挡掉 ``..`` 目录穿越。
- L20：``TDX_PORT`` / worker 数量的非法值给可读报错，而不是裸 ``ValueError`` 栈。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from py_tdx_mcp.config import Config, _parse_ports, _parse_roots
from py_tdx_mcp.main import (
    _apply_cli_overrides,
    _build_arg_parser,
    _check_path_allowed,
    _is_loopback,
)


# --------------------------------------------------------------------------- 端口解析


def test_parse_ports_accepts_comma_list():
    assert _parse_ports("3100") == [3100]
    assert _parse_ports("3100, 3101 ,3102") == [3100, 3101, 3102]


def test_parse_ports_skips_empty_segments():
    # "3100," 之前直接 int("") 崩在启动阶段
    assert _parse_ports("3100,") == [3100]
    assert _parse_ports("3100,,3101") == [3100, 3101]


def test_parse_ports_rejects_garbage():
    with pytest.raises(SystemExit) as exc:
        _parse_ports("abc")
    assert "非法端口" in str(exc.value)


def test_parse_ports_rejects_out_of_range():
    with pytest.raises(SystemExit):
        _parse_ports("70000")
    with pytest.raises(SystemExit):
        _parse_ports("0")


def test_parse_ports_rejects_empty():
    with pytest.raises(SystemExit):
        _parse_ports("")


# --------------------------------------------------------------------------- 目录白名单


def test_parse_roots():
    assert _parse_roots("") == []
    assert _parse_roots("C:\\a;C:\\b") == ["C:\\a", "C:\\b"]


def test_send_file_roots_default_is_unrestricted():
    """默认不配置白名单 = 保持历史行为（不拦任何路径）。"""
    assert Config().send_file_roots == []


def test_send_file_roots_read_from_env(monkeypatch):
    monkeypatch.setenv("TDX_SEND_FILE_ROOTS", "C:\\tmp;C:\\data")
    cfg = Config.from_env()
    assert cfg.send_file_roots == ["C:\\tmp", "C:\\data"]


def test_check_path_allowed_accepts_file_under_root(tmp_path):
    target = tmp_path / "sub" / "a.txt"
    target.parent.mkdir()
    target.write_text("x", encoding="utf-8")
    assert _check_path_allowed(str(target), [str(tmp_path)]) is None


def test_check_path_allowed_rejects_file_outside_root(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    root = tmp_path / "allowed"
    root.mkdir()
    err = _check_path_allowed(str(outside), [str(root)])
    assert err is not None
    assert "不在允许的目录内" in err


def test_check_path_allowed_blocks_traversal(tmp_path):
    """``..`` 穿越不能绕过白名单。"""
    root = tmp_path / "allowed"
    root.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("x", encoding="utf-8")
    evil = str(root / ".." / "secret.txt")
    err = _check_path_allowed(evil, [str(root)])
    assert err is not None


def test_check_path_allowed_root_itself_is_inside(tmp_path):
    """白名单根目录本身算"在目录内"（是否真是文件由 DLL 判定，这里只管越界）。"""
    assert _check_path_allowed(str(tmp_path), [str(tmp_path)]) is None


# --------------------------------------------------------------------------- 监听地址


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "localhost", "::1", "LOCALHOST"])
def test_is_loopback_true(host):
    assert _is_loopback(host) is True


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "", "example.com"])
def test_is_loopback_false(host):
    assert _is_loopback(host) is False


def test_default_host_is_loopback(monkeypatch):
    """默认只监听本机。

    服务默认没有鉴权，绑 0.0.0.0 等于"谁能连上就能用全部工具"
    （含 send_file 发送本机文件），所以默认值必须是 127.0.0.1。
    """
    monkeypatch.delenv("TDX_HOST", raising=False)
    assert Config().host == "127.0.0.1"
    assert Config.from_env().host == "127.0.0.1"


def test_env_host_overrides_default(monkeypatch):
    """环境变量仍可显式改成对外监听。"""
    monkeypatch.setenv("TDX_HOST", "0.0.0.0")
    assert Config.from_env().host == "0.0.0.0"


def test_cli_host_overrides_env(monkeypatch):
    """--host 优先于 TDX_HOST（与 --dll-path 的优先级一致）。"""
    monkeypatch.setenv("TDX_HOST", "0.0.0.0")
    args = _build_arg_parser().parse_args(["--host", "127.0.0.1"])
    config = _apply_cli_overrides(Config.from_env(), args)
    assert config.host == "127.0.0.1"


def test_cli_host_can_open_up_external_access(monkeypatch):
    """显式 --host 0.0.0.0 可以对外提供服务（此时启动时会打无鉴权告警）。"""
    monkeypatch.delenv("TDX_HOST", raising=False)
    args = _build_arg_parser().parse_args(["--host", "0.0.0.0"])
    config = _apply_cli_overrides(Config.from_env(), args)
    assert config.host == "0.0.0.0"
    assert _is_loopback(config.host) is False


def test_cli_without_host_keeps_config(monkeypatch):
    """不给 --host 时不覆盖环境变量/默认值。"""
    monkeypatch.setenv("TDX_HOST", "0.0.0.0")
    args = _build_arg_parser().parse_args([])
    config = _apply_cli_overrides(Config.from_env(), args)
    assert config.host == "0.0.0.0"


# --------------------------------------------------------------------------- worker 数量


def test_invalid_worker_count_falls_back_to_default(monkeypatch):
    """TDX_MIN_WORKERS=abc 之前直接崩，现在回落到默认值。"""
    monkeypatch.setenv("TDX_MIN_WORKERS", "abc")
    monkeypatch.setenv("TDX_MAX_WORKERS", "abc")
    cfg = Config.from_env()
    assert cfg.min_workers == 2
    assert cfg.max_workers == 4


def test_env_var_does_not_leak_between_tests(monkeypatch):
    monkeypatch.delenv("TDX_SEND_FILE_ROOTS", raising=False)
    assert Config.from_env().send_file_roots == []
    assert os.environ.get("TDX_SEND_FILE_ROOTS") is None
    assert Path(os.environ.get("USERPROFILE", "")).exists() is True
