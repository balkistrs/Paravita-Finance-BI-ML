$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "Demarrage du portail PharmaFlow E-Commerce & Finance BI (Balkis Trabelsi)..."
Write-Host "URL Boutique : http://127.0.0.1:8000/"
Write-Host "URL Finance  : http://127.0.0.1:8000/finance/"
& "$root\.venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
