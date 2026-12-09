"""配置管理"""
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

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


# INI keys for login / GUI coordinates
_INI_KEY_TDXW_USERNAME = "tdxw_username"
_INI_KEY_TDXW_PASSWORD = "tdxw_password"
_INI_KEY_TDXW_LOGIN_METHOD = "tdxw_login_method"

# GUI coordinate ini keys (map directly to tdx_helper.tdxw_config keys)
_COORD_INI_KEYS = [
    "username_input_rel_x",
    "username_input_rel_y",
    "password_input_rel_x",
    "password_input_rel_y",
    "login_button_rel_x",
    "login_button_rel_y",
    "close_button_offset_x",
    "close_button_offset_y",
]

# GUI coordinate env var prefix
_COORD_ENV_PREFIX = "TDX_COORD_"


def _read_int_env(name: str, default: int = 0) -> int:
    """Read an integer from environment, returning *default* on missing / invalid."""
    v = os.environ.get(name, "")
    if not v:
        return default
    try:
        return int(v)
    except ValueError:
        logger.warning("%s=%r 不是整数，使用默认值 %d", name, v, default)
        return default


def _parse_ports(port_str: str) -> list[int]:
    """解析端口列表。

    非法值给出可读的报错并退出，而不是抛裸 ``ValueError`` 栈
    （之前 ``TDX_PORT=abc`` 或 ``TDX_PORT=3100,`` 直接崩在启动阶段）。
    """
    ports: list[int] = []
    for raw in port_str.split(","):
        item = raw.strip()
        if not item:
            continue
        try:
            port = int(item)
        except ValueError:
            raise SystemExit(
                f"TDX_PORT 含非法端口 {item!r}：应为 1-65535 的整数，多个端口用逗号分隔"
            )
        if not (1 <= port <= 65535):
            raise SystemExit(f"TDX_PORT 端口 {port} 越界：应为 1-65535")
        ports.append(port)
    if not ports:
        raise SystemExit("TDX_PORT 为空：请至少指定一个端口")
    return ports


def _parse_roots(roots_str: str) -> list[str]:
    """解析目录白名单（``;`` 分隔）。空串 = 不限制。"""
    return [p.strip() for p in roots_str.split(";") if p.strip()]


@dataclass
class Config:
    # 默认只监听本机：服务默认没有鉴权，绑到所有网卡等于"谁能连上就能用全部工具"
    # （含 send_file 发送本机文件）。需要对外提供服务时显式指定 0.0.0.0
    # （命令行 --host 0.0.0.0 或环境变量 TDX_HOST=0.0.0.0）。
    host: str = "127.0.0.1"
    ports: list[int] = field(default_factory=lambda: [3100])
    min_workers: int = 2
    # max_workers 上限 4：实测吞吐在 4 个 worker 见顶（2→51 rps，4→64 rps，
    # 6→59 rps），瓶颈在 TdxW 客户端而不是池；再往上加反而会被客户端拒绝
    # InitConnect（"返回ID小于0"）。
    max_workers: int = 4
    dll_path: str = ""
    auth_token: str | None = None
    # send_file 允许发送的目录白名单；空列表 = 不限制（保持历史行为）。
    # 环境变量 TDX_SEND_FILE_ROOTS，多个目录用 ";" 分隔。
    send_file_roots: list[str] = field(default_factory=list)
    tdxw_path: str = ""
    tdxw_username: str = ""
    tdxw_password: str = ""
    tdxw_login_method: str = "sendkeys"
    log_level: str = "INFO"

    @staticmethod
    def _tdx_path(base: str, relative: str) -> str:
        """Resolve a path relative to base, handling both absolute and relative."""
        p = Path(base) / relative
        return str(p.resolve()) if p.exists() else ""

    def tdxw_coordinate_overrides(self) -> dict:
        """
        Return a dict of coordinate overrides read from env vars (TDX_COORD_*)
        and config.ini. Only includes keys whose value differs from 0 / default.
        """
        overrides: dict[str, int] = {}

        # 1. Environment variables (highest priority)
        for key in _COORD_INI_KEYS:
            env_name = _COORD_ENV_PREFIX + key.upper()
            val = _read_int_env(env_name)
            if val != 0:
                overrides[key] = val

        # 2. config.ini (lower priority — won't override env if already set)
        ini_tdx = _read_ini_config()
        for key in _COORD_INI_KEYS:
            if key in overrides:
                continue  # already set by env
            raw = ini_tdx.get(key, "")
            if raw:
                try:
                    overrides[key] = int(raw)
                except ValueError:
                    pass

        return overrides

    @classmethod
    def from_env(cls) -> "Config":
        """
        Load config with precedence:
        1. config.ini [tdx] (lowest priority)
        2. Environment variables (override ini)
        3. --dll-path / --port CLI args (highest, set *after* from_env call)
        """
        # Base values from config.ini
        ini_tdx = _read_ini_config()
        ini_mock_folder = ini_tdx.get(_INI_KEY_NEW_TDX_MOCK_FOLDER, "")

        # Env overrides
        dll_path_env = os.environ.get("TDX_DLL_PATH", "")
        tdxw_path_env = os.environ.get("TDX_TDXW_PATH", "")
        port_str = os.environ.get("TDX_PORT", "3100")
        ports = _parse_ports(port_str)

        # Derive paths: env > ini
        dll_path = dll_path_env or (
            cls._tdx_path(ini_mock_folder, "PYPlugins/TPythClient.dll") if ini_mock_folder else ""
        )
        tdxw_path = tdxw_path_env or (
            cls._tdx_path(ini_mock_folder, "TdxW.exe") if ini_mock_folder else ""
        )

        # Credentials: env > ini
        tdxw_username = os.environ.get("TDX_TDXW_USERNAME") or ini_tdx.get(_INI_KEY_TDXW_USERNAME, "")
        tdxw_password = os.environ.get("TDX_TDXW_PASSWORD") or ini_tdx.get(_INI_KEY_TDXW_PASSWORD, "")
        tdxw_login_method = os.environ.get("TDX_LOGIN_METHOD") or ini_tdx.get(_INI_KEY_TDXW_LOGIN_METHOD, "sendkeys")

        return cls(
            host=os.environ.get("TDX_HOST", "127.0.0.1"),
            ports=ports,
            min_workers=_read_int_env("TDX_MIN_WORKERS", 2),
            max_workers=_read_int_env("TDX_MAX_WORKERS", 4),
            dll_path=dll_path,
            auth_token=os.environ.get("MCP_AUTH_TOKEN"),
            send_file_roots=_parse_roots(os.environ.get("TDX_SEND_FILE_ROOTS", "")),
            tdxw_path=tdxw_path,
            tdxw_username=tdxw_username,
            tdxw_password=tdxw_password,
            tdxw_login_method=tdxw_login_method,
        )