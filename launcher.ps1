Set-Location 'E:\code\Crypto Trading & Evolution Engine'
Write-Host '[1/2] Starting engine...'
Start-Process -WindowStyle Minimized -FilePath 'D:\软件\python\python.exe' -ArgumentList 'main.py trade --sandbox --no-tui'
Start-Sleep -Seconds 3
Write-Host '[2/2] Opening monitor...'
& 'D:\软件\python\python.exe' main.py monitor