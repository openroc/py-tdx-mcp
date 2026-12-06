@echo off
rem ---------------------------------------------------------------
rem 启动 py-tdx-mcp 服务（Windows）
rem
rem 用法： scripts\start_tdx_mcp.cmd
rem
rem 前置条件：
rem   1. 通达信客户端已安装并处于登录状态
rem      （路径来自 %USERPROFILE%\.config\TdxMcpServer\config.ini 的
rem       new_tdx_mock_folder，或环境变量 TDX_TDXW_PATH / TDX_DLL_PATH）
rem   2. Python 解释器可用（默认 S:\win-apps\Anaconda3\python.exe，
rem      可用环境变量 PYTHON 覆盖）
rem
rem 日志：%TEMP%\tdx_mcp_startup.log（每次启动覆盖）
rem ---------------------------------------------------------------
setlocal

rem 仓库根目录（本脚本位于 scripts\ 下）
cd /d "%~dp0.."

if "%PYTHON%"=="" set "PYTHON=S:\win-apps\Anaconda3\python.exe"
set "LOG=%TEMP%\tdx_mcp_startup.log"

"%PYTHON%" -m py_tdx_mcp.main --port 3100 3101 3102 > "%LOG%" 2>&1

endlocal
