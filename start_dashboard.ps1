# 開啟網頁儀表板：http://127.0.0.1:5000
Set-Location -Path $PSScriptRoot
Start-Process "http://127.0.0.1:5000"
python -m quantpost serve
