"""py-tdx-mcp: Python TDX MCP Server"""
import sys

__version__ = "1.1.0"


def _patch_console_encoding() -> None:
    """让控制台输出在非 UTF-8 代码页下也不崩。

    本服务的日志与 CLI 帮助都是中文。stdout/stderr 一旦被重定向到管道或文件，
    Python 就不再走 Windows 控制台 API，而是用 ANSI 代码页编码且 ``errors='strict'``，
    遇到中文直接抛 `UnicodeEncodeError`——CLI 帮助会以退出码 1 结束，日志则刷
    "--- Logging error ---"（2026-12-06 GitHub Actions 首次运行就是这么失败的：
    runner 是英文 Windows，代码页 cp437）。

    这里统一改成 UTF-8 + ``errors='replace'``：真实控制台走控制台 API 不受影响，
    重定向到文件时得到的是 UTF-8（而不是一堆问号或转义序列）。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _patch_ssl_default_certs() -> None:
    """让损坏的 Windows 系统证书库不至于让整个服务起不来。

    aiohttp 在 **import 时**就会调用 `ssl.create_default_context()`，而后者在
    Windows 上会加载系统证书库（ROOT/CA）。证书库里只要有一张结构损坏的证书，
    OpenSSL 就会抛 `SSLError: [ASN1: NOT_ENOUGH_DATA]`，进而让 `import aiohttp`
    直接失败——服务连启动都做不到（2026-12-06 实测：ROOT 库首张 USERTrust ECC
    根证书的 ASN.1 结构损坏）。

    本服务只提供明文 HTTP，不做任何证书链校验，系统信任库对它是多余的，
    因此这里把该失败降级为"忽略"；若用户显式提供了 `SSL_CERT_FILE`
    （或 `%TEMP%\\cacert.pem`），仍会尝试加载它，尽量保留可用的根证书。
    """
    import os
    import ssl

    original = ssl.SSLContext.load_default_certs

    def load_default_certs(self, *args, **kwargs):
        try:
            return original(self, *args, **kwargs)
        except ssl.SSLError:
            # 系统证书库有问题：先尝试备用 CA 文件，再降级为忽略
            cert_file = os.environ.get("SSL_CERT_FILE") or os.path.join(
                os.environ.get("TEMP", "/tmp"), "cacert.pem"
            )
            if os.path.exists(cert_file):
                try:
                    self.load_verify_locations(cafile=cert_file)
                except Exception:
                    pass
            return None

    if getattr(load_default_certs, "_py_tdx_mcp_patch", False):
        return
    load_default_certs._py_tdx_mcp_patch = True
    ssl.SSLContext.load_default_certs = load_default_certs


_patch_ssl_default_certs()
_patch_console_encoding()
