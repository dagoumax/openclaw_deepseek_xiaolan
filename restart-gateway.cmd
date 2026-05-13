@echo off
REM 重启 OpenClaw Gateway（不依赖网关连接）
REM 由 小蓝 通过独立进程启动

set NODE_PATH=E:\program_tool\nodejs\node.exe
set GATEWAY_SCRIPT=C:\Users\Lenovo\AppData\Roaming\npm\node_modules\openclaw\dist\index.js
set CONFIG=C:\Users\Lenovo\.openclaw\openclaw.json
set PORT=18789

echo [%DATE% %TIME%] 正在关闭旧网关...
%NODE_PATH% %GATEWAY_SCRIPT% gateway stop --config %CONFIG%
if %ERRORLEVEL% neq 0 echo [%DATE% %TIME%] 停止可能已超时，继续启动...

timeout /t 3 /nobreak >nul

echo [%DATE% %TIME%] 启动新网关...
start "OpenClaw Gateway" /B %NODE_PATH% %GATEWAY_SCRIPT% gateway --port %PORT% --config %CONFIG%

echo [%DATE% %TIME%] 正在等待网关就绪...
:waitloop
timeout /t 2 /nobreak >nul
%NODE_PATH% %GATEWAY_SCRIPT% gateway status --config %CONFIG% >nul 2>&1
if %ERRORLEVEL% neq 0 goto waitloop

echo [%DATE% %TIME%] 网关已重启完成！
