# 建立 Windows 排程：週二到週六 台灣時間 06:30（美股收盤後）自動執行 run_daily.ps1。
# 用法：在專案資料夾開 PowerShell，執行  .\register_task.ps1
# 取消：Unregister-ScheduledTask -TaskName "QuantPostDaily" -Confirm:$false
$script = Join-Path $PSScriptRoot "run_daily.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`"" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Tuesday,Wednesday,Thursday,Friday,Saturday -At 06:30
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "QuantPostDaily" -Action $action -Trigger $trigger -Settings $settings -Description "美股量化日報：每日盤後數據與草稿" -Force
Write-Host "已建立排程 QuantPostDaily（週二至週六 06:30）"
