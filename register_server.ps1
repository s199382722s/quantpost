# 讓網站在背景常駐，不需要開著 Claude 或任何視窗：
#   - 用 pythonw（沒有主控台視窗，不會被關視窗、Ctrl+C 一起關掉）
#   - 登入 Windows 時啟動；之後每 5 分鐘檢查一次，網站沒在跑就自動重開
# 用法（在專案資料夾的 PowerShell）：  powershell -ExecutionPolicy Bypass -File .\register_server.ps1
# 取消：Unregister-ScheduledTask -TaskName "QuantPostServer" -Confirm:$false
$py = (Get-Command python -ErrorAction Stop).Source
$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { throw "找不到 pythonw.exe（$pyw）" }
$log = Join-Path $PSScriptRoot "logs\server.log"
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pyw -Argument "-m quantpost serve --prod --port 5000 --log `"$log`"" -WorkingDirectory $PSScriptRoot
$atLogon = New-ScheduledTaskTrigger -AtLogOn -User $me
$every5 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "QuantPostServer" -Action $action -Trigger @($atLogon, $every5) -Settings $settings `
  -Principal $principal -Description "美股量化日報：網站伺服器（127.0.0.1:5000），每 5 分鐘自動檢查" -Force -ErrorAction Stop | Out-Null
Start-ScheduledTask -TaskName "QuantPostServer"
$r = $null
foreach ($i in 1..20) {  # 第一次啟動要建字型快取，可能要 10 幾秒
  Start-Sleep -Seconds 2
  try { $r = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:5000/browse" -TimeoutSec 5; break } catch {}
}
if ($r) { Write-Host "網站已在背景常駐：http://127.0.0.1:5000（狀態 $($r.StatusCode)）" }
else { Write-Host "已建立排程，但網站還沒回應；請看 logs\server.log" }
