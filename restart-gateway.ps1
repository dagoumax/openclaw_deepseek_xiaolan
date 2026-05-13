# 重启 OpenClaw Gateway（完全独立进程，不依赖网关）
# 启动方式：Start-Process powershell -ArgumentList "-NoProfile -File ..." -WindowStyle Hidden

$logFile = "$env:TEMP\openclaw\restart-gateway.log"
"[$((Get-Date).ToString('HH:mm:ss'))] 开始重启..." | Out-File $logFile

$port = 18789

# 1) 找老网关并 kill
$connections = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue | Where-Object State -EQ Listen
if ($connections) {
    $oldPid = $connections[0].OwningProcess
    "  -> 发现老网关 PID=$oldPid" | Out-File $logFile -Append
    taskkill /PID $oldPid /F 2>&1 | Out-File $logFile -Append
    Start-Sleep -Seconds 3
} else {
    "  -> 未发现运行中的网关" | Out-File $logFile -Append
}

# 2) 等待端口释放
for ($i=0; $i -lt 10; $i++) {
    $check = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue | Where-Object State -EQ Listen
    if (-not $check) { break }
    "  -> 等待端口释放...($i)" | Out-File $logFile -Append
    Start-Sleep -Seconds 1
}

# 3) 启动新网关——用 cmd /c start 完全脱离进程树
$cmd = "start `"OpenClaw Gateway`" /B /MIN `"E:\program_tool\nodejs\node.exe`" `"C:\Users\Lenovo\AppData\Roaming\npm\node_modules\openclaw\dist\index.js`" gateway --port 18789 --config `"C:\Users\Lenovo\.openclaw\openclaw.json`""
"  -> 执行: $cmd" | Out-File $logFile -Append
cmd.exe /c $cmd
"[$((Get-Date).ToString('HH:mm:ss'))] 启动命令已发送" | Out-File $logFile -Append

# 4) 等待就绪
Start-Sleep -Seconds 5
$newConn = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue | Where-Object State -EQ Listen
if ($newConn) {
    "  -> 新网关已启动 (PID=$($newConn.OwningProcess))" | Out-File $logFile -Append
} else {
    "  -> 警告：未检测到新网关监听" | Out-File $logFile -Append
}
"[$((Get-Date).ToString('HH:mm:ss'))] 完成" | Out-File $logFile -Append
