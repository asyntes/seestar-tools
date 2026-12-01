# Usage: .\send.ps1 "ping"
# Uses Siril's venv Python and siril_send.py in this script's directory.
param(
    [Parameter(Mandatory = $true)]
    [string]$Cmd
)

$python = Join-Path $env:LOCALAPPDATA "siril\venv\Scripts\python.exe"
$client = Join-Path $PSScriptRoot "siril_send.py"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Error "Siril venv Python not found: $python"
    exit 1
}
if (-not (Test-Path -LiteralPath $client)) {
    Write-Error "Client not found: $client"
    exit 1
}

& $python $client $Cmd
exit $LASTEXITCODE
