"""py-tdx-mcp: Python TDX MCP Server"""
__version__ = "0.1.0"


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
