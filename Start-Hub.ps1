param([switch]$Phone)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run Setup-Hub.ps1 first.' }
$env:GPT_HUB_HOST = '127.0.0.1'
$env:GPT_HUB_PORT = '8765'
if ($Phone) {
    $cli = (Get-Command tailscale.exe -ErrorAction SilentlyContinue).Source
    if (!$cli) { $cli = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe' }
    $state = & $cli status --json | ConvertFrom-Json
    if ($state.BackendState -ne 'Running') { throw 'Sign in to Tailscale first.' }
    $owner = [string]$state.Self.UserID
    $login = $state.User.$owner.LoginName
    if (!$login -or $state.Self.Tags) { throw 'Use a personal, untagged device.' }
    $env:GPT_HUB_TAILSCALE_LOGIN = $login
    $serve = & $cli serve status --json | ConvertFrom-Json
    if ($serve.TCP.'8770') { throw 'Port 8770 already has a Serve configuration. Review tailscale serve status before continuing.' }
    if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 8765 is occupied.' }
    & $cli serve --bg --https=8770 http://127.0.0.1:8765
    if ($LASTEXITCODE -ne 0) { throw 'Tailscale Serve failed.' }
}
try {
    & $python app.py
} finally {
    if ($Phone) { & $cli serve --https=8770 off }
}
