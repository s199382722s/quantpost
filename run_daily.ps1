# 每日自動執行：美股盤後 + 總經 + 財報（週六加跑量化週報）（抓數據 → 出圖 → AI 寫稿）。由 register_task.ps1 排進 Windows 工作排程器。
Set-Location -Path $PSScriptRoot
New-Item -ItemType Directory -Force -Path "$PSScriptRoot\logs" | Out-Null
$log = "$PSScriptRoot\logs\daily_$(Get-Date -Format yyyyMMdd).log"
python -m quantpost daily *>> $log
python -m quantpost macro *>> $log
python -m quantpost earnings *>> $log
# 前幾天的總經、盤後報告：補上之後才公布的實際值
python -m quantpost refresh *>> $log
# 量化週報每週六早上跑一次（涵蓋整週）
if ((Get-Date).DayOfWeek -eq 'Saturday') { python -m quantpost quant *>> $log }
