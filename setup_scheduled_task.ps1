# 创建 Windows 任务计划：24小时自动运行交易引擎
# 以管理员身份运行此脚本！

$TaskName = "CTE Trading Engine"
$ProjectDir = "E:\code\Crypto Trading & Evolution Engine"
$PythonExe = "D:\软件\python\python.exe"
$LogDir = "$ProjectDir\data_files\logs"
$LogFile = "$LogDir\engine_24h.log"

# 确保日志目录存在
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

# 删除旧任务（如果存在）
$null = Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false 2>$null

# 创建任务
$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c cd /d $ProjectDir && $PythonExe -u main.py trade --sandbox --no-tui >> `"$LogFile`" 2>&1"

$Trigger = New-ScheduledTaskTrigger -AtStartup

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit 0  # 无时间限制

$Principal = New-ScheduledTaskPrincipal `
    -UserId "SYSTEM" `
    -LogonType ServiceAccount `
    -RunLevel Highest

Register-ScheduledTask -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Crypto Trading Engine - 24/7 auto trading on OKX sandbox"

Write-Host "任务计划已创建: $TaskName"
Write-Host "日志文件: $LogFile"
Write-Host ""
Write-Host "管理命令:"
Write-Host "  启动: Start-ScheduledTask -TaskName `"$TaskName`""
Write-Host "  停止: Stop-ScheduledTask -TaskName `"$TaskName`""
Write-Host "  状态: Get-ScheduledTask -TaskName `"$TaskName`""
Write-Host "  日志: Get-Content -Path `"$LogFile`" -Tail 50 -Wait"
