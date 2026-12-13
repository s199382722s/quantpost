# 每天早上 07:30 把 GitHub 每日更新的報告複製到這台電腦（本機網站、Tailscale 網址就會是最新日期）。
#   - GitHub 在台灣時間週二～週六 06:30 更新；電腦當時沒開，開機後會補跑
#   - 用 pythonw，不跳視窗；結果記在 logs\sync.log
# 用法：powershell -ExecutionPolicy Bypass -File .\register_sync.ps1
# 取消：Unregister-ScheduledTask -TaskName "QuantPostSync" -Confirm:$false
$py = (Get-Command python -ErrorAction Stop).Source
$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { throw "找不到 pythonw.exe（$pyw）" }
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot "logs") | Out-Null
$log = Join-Path $PSScriptRoot "logs\sync.log"
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-m quantpost sync --log `"$log`"" -WorkingDirectory $PSScriptRoot
$daily = New-ScheduledTaskTrigger -Daily -At "07:30"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "QuantPostSync" -Action $action -Trigger $daily -Settings $settings `
  -Principal $principal -Description "美股量化日報：每天 07:30 從 GitHub 取回最新報告" -Force -ErrorAction Stop | Out-Null
Write-Host "已建立排程 QuantPostSync（每天 07:30）"
