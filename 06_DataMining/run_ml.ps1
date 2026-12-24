param(
    [ValidateSet('local', 'sql')][string]$Mode = 'local',
    [string]$Server = 'tcp:localhost,1433'
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'src\run.py'
if (-not (Test-Path -LiteralPath $python)) { throw "Python .venv not found: $python" }
& $python -B $script --mode $Mode --server $Server
exit $LASTEXITCODE
