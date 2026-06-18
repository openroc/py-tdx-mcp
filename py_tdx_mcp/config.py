"""配置管理"""
import os
from dataclasses import dataclass, field
from pathlib import Path

# Config.ini section header -> key name (lowercase)
_INI_SECTION_TDX = "tdx"
_INI_KEY_NEW_TDX_MOCK_FOLDER = "new_tdx_mock_folder"


def _parse_ini(content: str) -> dict[str, dict[str, str]]:
    """Parse INI string into {section: {key: value}}."""
    result: dict[str, dict[str, str]] = {}
    current_section = ""
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";") or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current_section = stripped[1:-1].strip()
            result[current_section] = {}
        elif current_section and "=" in stripped:
            key, *value_parts = stripped.split("=", 1)
            # Handle INI escape: \\ → \ (so S:\\path becomes S:\path)
            value = "=".join(value_parts).strip().replace("\\\\", "\\")
            result[current_section][key.strip()] = value
    return result


def _find_config_ini_path() -> Path | None:
    """Search for config.ini; prefer user config dir, then project root."""
    # 1. User config directory: %USERPROFILE%\.config\TdxMcpServer\config.ini
    user_path = Path(os.environ.get("USERPROFILE", "")) / ".config" / "TdxMcpServer" / "config.ini"
    if user_path.is_file():
        return user_path

    # 2. Project root (same directory as this file, walked up to repo root)
    current = Path(__file__).parent
    for parent in [current] + list(current.parents):
        candidate = parent / "config.ini"
        if candidate.is_file():
            return candidate

    return None


def _read_ini_config() -> dict[str, str]:
    """Read config.ini [tdx] section, return {key: value} dict."""
    ini_path = _find_config_ini_path()
    if not ini_path:
        return {}
    try:
        content = ini_path.read_text(encoding="utf-8")
    except Exception:
        return {}
    ini = _parse_ini(content)
    tdx_section = ini.get(_INI_SECTION_TDX, {})
    return tdx_section


@dataclass
class Config:
    host: str = "0.0.0.0"
    ports: list[int] = field(default_factory=lambda: [3100])
    min_workers: int = 2
    max_workers: int = 8
    dll_path: str = ""
    auth_token: str | None = None
    tdxw_path: str = ""

    @staticmethod
    def _tdx_path(base: str, relative: str) -> str:
        """Resolve a path relative to base, handling both absolute and relative."""
        p = Path(base) / relative
        return str(p.resolve()) if p.exists() else ""

    @classmethod
    def from_env(cls) -> "Config":
        """
        Load config with precedence:
        1. config.ini [tdx] new_tdx_mock_folder (lowest priority)
        2. TDX_DLL_PATH / TDX_TDXW_PATH env vars (override ini)
        3. --dll-path CLI arg (set dll_path explicitly)
        """
        # Base values from config.ini
        ini_tdx = _read_ini_config()
        ini_mock_folder = ini_tdx.get(_INI_KEY_NEW_TDX_MOCK_FOLDER, "")

        # Env overrides
        dll_path_env = os.environ.get("TDX_DLL_PATH", "")
        tdxw_path_env = os.environ.get("TDX_TDXW_PATH", "")
        port_str = os.environ.get("TDX_PORT", "3100")
        ports = [int(p.strip()) for p in port_str.split(",")]

        # Derive paths: env > ini
        dll_path = dll_path_env or (
            cls._tdx_path(ini_mock_folder, "PYPlugins/TPythClient.dll") if ini_mock_folder else ""
        )
        tdxw_path = tdxw_path_env or (
            cls._tdx_path(ini_mock_folder, "TdxW.exe") if ini_mock_folder else ""
        )

        return cls(
            host=os.environ.get("TDX_HOST", "0.0.0.0"),
            ports=ports,
            min_workers=int(os.environ.get("TDX_MIN_WORKERS", "2")),
            max_workers=int(os.environ.get("TDX_MAX_WORKERS", "8")),
            dll_path=dll_path,
            auth_token=os.environ.get("MCP_AUTH_TOKEN"),
            tdxw_path=tdxw_path,
        )