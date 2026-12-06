"""PyInstaller 打包入口（冻结成 tdx-mcp.exe 时的入口脚本）。

为什么需要单独一个脚本：
- 冻结后的 exe 里，``multiprocessing`` 的 **spawn** 子进程会重新执行本入口脚本。
  必须先调用 :func:`multiprocessing.freeze_support`，否则子进程会报
  "An attempt has been made to start a new process before the current process
  has finished its bootstrapping phase"（本服务的 worker 池正是用 spawn 起子进程）。
- ``freeze_support()`` 必须在 ``__main__`` 保护下、且在真正跑服务之前调用。

打包命令（仓库根目录）::

    pyinstaller --clean --noconfirm pyinstaller.spec

产物：``dist/tdx-mcp.exe``（单文件）。

注意：通达信客户端（``TdxW.exe``）与 TQ DLL（``PYPlugins/TPythClient.dll``）
**不打包进 exe**，运行时仍从本机通达信安装目录加载（见 ``config.ini`` 的
``new_tdx_mock_folder`` 或环境变量 ``TDX_DLL_PATH`` / ``TDX_TDXW_PATH``）。
"""
import multiprocessing
import sys


def main() -> int:
    # 冻结模式下，子进程重新执行本脚本时由 freeze_support 接管并退出
    multiprocessing.freeze_support()
    from py_tdx_mcp.main import cli

    return cli()


if __name__ == "__main__":
    sys.exit(main())
