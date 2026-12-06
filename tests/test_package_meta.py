"""包元数据一致性用例。

防止"发版时只改了一处版本号"：``pyproject.toml``、``py_tdx_mcp.__version__``
与 MCP ``initialize`` 响应里的 ``serverInfo.version`` 必须一致。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

import httpx
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from py_tdx_mcp import __version__  # noqa: E402

BASE_URL = os.environ.get("TDX_MCP_URL", "http://localhost:3100").rstrip("/")
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("version") and "=" in line:
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise AssertionError("pyproject.toml 里找不到 version 字段")


def test_pyproject_version_matches_package():
    assert _pyproject_version() == __version__, (
        "pyproject.toml 的 version 与 py_tdx_mcp.__version__ 不一致"
    )


def test_serverinfo_version_matches_package():
    """MCP initialize 返回的 serverInfo.version 要跟包版本一致。"""
    with httpx.Client(timeout=30) as c:
        try:
            c.get(BASE_URL + "/health", timeout=5)
        except Exception as exc:
            pytest.skip(f"MCP 服务不可达 {BASE_URL}（{exc}）")
        r = c.post(
            BASE_URL + "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            timeout=30,
        )
        r.raise_for_status()
        info = json.loads(r.text)["result"]["serverInfo"]
    assert info["version"] == __version__, info
