"""兼容入口：Windows 证书库损坏的容错补丁已内置到 `py_tdx_mcp/__init__.py`。

补丁必须随包安装（服务器在 import aiohttp 之前就要生效），因此实现放在包内；
本文件仅为兼容旧调用方式而保留——导入它等价于导入 `py_tdx_mcp`。
"""
from py_tdx_mcp import _patch_ssl_default_certs  # noqa: F401

_patch_ssl_default_certs()
