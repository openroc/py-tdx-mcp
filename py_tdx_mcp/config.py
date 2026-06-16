"""配置管理"""
import os
from dataclasses import dataclass, field

@dataclass
class Config:
    host: str = "0.0.0.0"
    ports: list[int] = field(default_factory=lambda: [3100])
    min_workers: int = 2
    max_workers: int = 8
    dll_path: str = ""
    auth_token: str | None = None

    @classmethod
    def from_env(cls) -> "Config":
        dll_path = os.environ.get("TDX_DLL_PATH", "")
        port_str = os.environ.get("TDX_PORT", "3100")
        ports = [int(p.strip()) for p in port_str.split(",")]
        return cls(
            host=os.environ.get("TDX_HOST", "0.0.0.0"),
            ports=ports,
            min_workers=int(os.environ.get("TDX_MIN_WORKERS", "2")),
            max_workers=int(os.environ.get("TDX_MAX_WORKERS", "8")),
            dll_path=dll_path,
            auth_token=os.environ.get("MCP_AUTH_TOKEN"),
        )