# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：产出**单文件** ``tdx-mcp.exe``。

用法（仓库根目录）::

    pip install pyinstaller
    pyinstaller --clean --noconfirm pyinstaller.spec

产物：``dist/tdx-mcp.exe``。

要点：
- 入口是 ``scripts/pyinstaller_entry.py``：冻结后 multiprocessing 的 spawn
  子进程会重跑入口，必须由 ``multiprocessing.freeze_support()`` 接管。
- 通达信客户端与 TQ DLL **不打包**：运行时从本机通达信安装目录加载
  （``config.ini`` 的 ``new_tdx_mock_folder`` 或 ``TDX_DLL_PATH``）。
- cffi 走的是 ABI 模式（运行时 ``dlopen``），所以 DLL 不需要进包，但
  ``_cffi_backend``（cffi 的 C 扩展）必须进包。
"""
import os
import re

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = SPECPATH


def _read_version() -> str:
    """从 ``py_tdx_mcp/__init__.py`` 读取版本号，保持版本资源与代码一致。"""
    init_py = os.path.join(SPEC_DIR, "py_tdx_mcp", "__init__.py")
    with open(init_py, encoding="utf-8") as f:
        matched = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', f.read())
    return matched.group(1) if matched else "0.0.0"


def _write_version_file(version: str) -> str:
    """生成 PyInstaller 的版本资源文件（写入 PE 版本信息）。"""
    numbers = [int(p) for p in version.split(".") if p.isdigit()]
    while len(numbers) < 4:
        numbers.append(0)
    major, minor, micro, build = numbers[:4]
    path = os.path.join(SPEC_DIR, "build", "version_info.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {micro}, {build}),
    prodvers=({major}, {minor}, {micro}, {build}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [StringStruct('CompanyName', 'py-tdx-mcp'),
           StringStruct('FileDescription', 'TDX MCP Server'),
           StringStruct('FileVersion', '{version}'),
           StringStruct('InternalName', 'tdx-mcp'),
           StringStruct('OriginalFilename', 'tdx-mcp.exe'),
           StringStruct('ProductName', 'py-tdx-mcp'),
           StringStruct('ProductVersion', '{version}')])
      ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
        )
    return path


VERSION = _read_version()
VERSION_FILE = _write_version_file(VERSION)

a = Analysis(
    [os.path.join(SPEC_DIR, "scripts", "pyinstaller_entry.py")],
    pathex=[SPEC_DIR],
    binaries=[],
    datas=[],
    # 显式收集子模块：包是动态 import 的（worker 走 multiprocessing spawn）
    hiddenimports=(
        collect_submodules("py_tdx_mcp")
        + ["_cffi_backend", "cffi", "aiohttp", "aiohttp.web"]
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "pandas",
        "IPython",
        "pytest",
        "setuptools",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="tdx-mcp",
    debug=False,
    version=VERSION_FILE,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
