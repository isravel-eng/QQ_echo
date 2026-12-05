# Project Echo — Local Preflight Verification (Windows PowerShell)
$ErrorActionPreference = "Continue"

Write-Host "=== Project Echo Preflight Check ===" -ForegroundColor Cyan

function Check-Tool($Label, $Block) {
    try {
        $out = & $Block 2>&1 | Select-Object -First 1
        Write-Host ("[PASS] {0}: {1}" -f $Label, $out) -ForegroundColor Green
    } catch {
        Write-Host ("[FAIL] {0}: {1}" -f $Label, $_.Exception.Message) -ForegroundColor Red
    }
}

Check-Tool "OS" { [System.Environment]::OSVersion.VersionString }
Check-Tool "Shell" { "PowerShell " + $PSVersionTable.PSVersion.ToString() }
Check-Tool "Git" { git --version }
Check-Tool "Python (.venv)" { .\.venv\Scripts\python.exe --version }
Check-Tool "Node.js" { node --version }
Check-Tool "npm (npm.cmd)" { npm.cmd --version }
Check-Tool "Docker Engine" { docker info --format "{{.ServerVersion}} ({{.OSType}})" }
Check-Tool "Docker Compose V2" { docker compose version }

if (Test-Path ".venv\Scripts\python.exe") {
    Write-Host "`nRunning environment config validation..." -ForegroundColor Cyan
    .\.venv\Scripts\python.exe scripts\check_env.py
}
