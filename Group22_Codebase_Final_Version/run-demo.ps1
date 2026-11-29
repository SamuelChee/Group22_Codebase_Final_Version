<#
.SYNOPSIS
    Run the Contoso portal for a group demo on the local network.

.DESCRIPTION
    Binds Streamlit to 0.0.0.0 so groupmates can reach it, prints the local and
    network URLs, and optionally uses a separate demo database.

.PARAMETER Port
    TCP port to listen on. Defaults to 8501.

.PARAMETER Database
    Optional SQLite path for demo data. Relative paths resolve to the project root.

.EXAMPLE
    .\run-demo.ps1

.EXAMPLE
    .\run-demo.ps1 -Port 8600 -Database demo\contoso-demo.db
#>
param(
    [int]$Port = 8501,
    [string]$Database = ''
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'No .venv found. Run .\run.ps1 once to create it and install dependencies.'
}
& $python -c 'import streamlit, fastmcp, langchain, langchain_ollama' 2>$null
if ($LASTEXITCODE -ne 0) {
    throw 'Dependencies are missing. Run .\run.ps1 once to install them.'
}

if ($Database) {
    $env:SUPPORT_DB = [System.IO.Path]::GetFullPath($Database)
    Write-Host "Database: $env:SUPPORT_DB"
}

$addresses = @()
try {
    $addresses = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
        Where-Object {
            $_.IPAddress -notlike '127.*' -and
            $_.IPAddress -notlike '169.254.*' -and
            $_.PrefixOrigin -ne 'WellKnown'
        } |
        Select-Object -ExpandProperty IPAddress -Unique
} catch { }

Write-Host ''
Write-Host 'Contoso demo server' -ForegroundColor Cyan
Write-Host "  Local:    http://127.0.0.1:$Port"
foreach ($ip in $addresses) {
    Write-Host "  Network:  http://${ip}:$Port"
}
Write-Host "  Tunnel:   cloudflared tunnel --url http://127.0.0.1:$Port"
Write-Host ''
Write-Host 'No real authentication: share only with your group or behind an access gate.' -ForegroundColor Yellow
Write-Host 'See docs/demo-deployment.md for LAN, tunnel, and cloud options.' -ForegroundColor DarkGray
Write-Host ''

& $python -m streamlit run app.py --server.address 0.0.0.0 --server.port $Port --server.headless true --browser.gatherUsageStats false
