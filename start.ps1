# AI BRAIN CORE — one-command start (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "[AI BRAIN CORE] creating virtual environment..." -ForegroundColor Cyan
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        & py -3 -m venv .venv
    } else {
        & python -m venv .venv
    }
}

Write-Host "[AI BRAIN CORE] installing dependencies..." -ForegroundColor Cyan
& $venvPython -m pip install --quiet --upgrade pip
& $venvPython -m pip install --quiet -r requirements.txt

Write-Host "[AI BRAIN CORE] starting memory engine..." -ForegroundColor Cyan
& $venvPython run.py @args
