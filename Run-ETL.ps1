param(
    [string]$SourceDirectory = (Join-Path $PSScriptRoot '00_sources'),
    [switch]$SimulateFailure,
    [switch]$SkipValidation
)
# Lanceur du job maitre Pentaho natif (Kitchen) : staging, controles, nettoyage, dimensions,
# faits, reconciliation et cloture. Les ecritures DW sont faites uniquement par Pentaho.
$ErrorActionPreference = 'Stop'
$job = Join-Path $PSScriptRoot '03_Pentaho_ETL\jobs\JB_00_CampusPulse_ETL.kjb'
$work = Join-Path $PSScriptRoot '03_Pentaho_ETL\work'
$logDirectory = Join-Path $PSScriptRoot '03_Pentaho_ETL\logs'
$run = 'ETL-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + $(if ($SimulateFailure) { '-incident' } else { '' })
$log = Join-Path $logDirectory "$run.log"
[void][IO.Directory]::CreateDirectory($logDirectory)
[void][IO.Directory]::CreateDirectory($work)
$lock = [IO.File]::Open((Join-Path $logDirectory 'ETL.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $source = (Resolve-Path -LiteralPath $SourceDirectory).Path
    $kitchenArgs = @(
        "/file:$job", '/level:Basic', "/logfile:$log",
        "/param:SRC_DIR=$source", "/param:WORK_DIR=$work",
        "/param:SIMULATE_FAILURE=$(if ($SimulateFailure) { 'Y' } else { 'N' })"
    )
    Write-Host "Kitchen JB_00_CampusPulse_ETL -> $log"
    $ErrorActionPreference = 'Continue'
    & (Join-Path $PSScriptRoot 'Run-Kitchen.bat') @kitchenArgs *> $null
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = if (Test-Path $log) { Get-Content -LiteralPath $log -Raw -Encoding UTF8 } else { '' }
    foreach ($m in [regex]::Matches($text, '(STG_RESOLVED|DW_RESULT)=[^\r\n]*')) { Write-Host $m.Value }
    $fails = [regex]::Matches($text, 'CTRL=[^|\r\n]+\|FAIL[^\r\n]*') | ForEach-Object Value
    if ($fails) { Write-Warning ("Controles en echec : " + ($fails -join '; ')) }
    if ($code -ne 0) {
        Write-Output "FAIL Kitchen exit code $code. Log: $log"
        exit 1
    }
    if (-not $SkipValidation) {
        $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
        & $python (Join-Path $PSScriptRoot '03_Pentaho_ETL\validation\run_validation.py') --kitchen-log $log
        if ($LASTEXITCODE -ne 0) { Write-Output "FAIL validation. Log: $log"; exit 1 }
    }
    Write-Output "PASS $run"
    exit 0
} finally {
    $lock.Dispose()
}
