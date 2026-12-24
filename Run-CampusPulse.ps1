param(
    [ValidateSet('auto', 'retrain', 'reuse')][string]$MLMode = 'auto',
    [string]$Tag = (Get-Date -Format 'yyyyMMdd-HHmmss')
)
# Chaine complete CampusPulse en une commande : job Pentaho JB_99 (prerequis, ETL JB_00, controle DW,
# pipeline ML en mode SQL, controle du CSV, reintegration JB_20, validation), puis validations finales
# lisant le journal Kitchen (tests de rejeu B1 et predictions, non-regression).
#   -MLMode auto    : reentraine seulement si les extractions du DW different de l'export existant (defaut)
#   -MLMode retrain : reentraine toujours (nouveau RunID -> nouvelle version de predictions)
#   -MLMode reuse   : n'entraine jamais ; echoue si l'export existant n'est pas coherent avec le DW
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$logs = Join-Path $root '07_Integration\logs'
[void][IO.Directory]::CreateDirectory($logs)
$log = Join-Path $logs "CampusPulse-$Tag.log"
$python = Join-Path $root '.venv\Scripts\python.exe'
$lock = [IO.File]::Open((Join-Path $logs 'CampusPulse.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $kitchenArgs = @(
        "/file:$(Join-Path $root '07_Integration\JB_99_CampusPulse_Complete.kjb')", '/level:Basic', "/logfile:$log",
        "/param:PROJECT_DIR=$root", "/param:SRC_DIR=$(Join-Path $root '00_sources')",
        "/param:WORK_DIR=$(Join-Path $root '03_Pentaho_ETL\work')", "/param:ML_MODE=$MLMode", "/param:RUN_TAG=$Tag"
    )
    Write-Host "Kitchen JB_99_CampusPulse_Complete (ML_MODE=$MLMode) -> $log"
    $ErrorActionPreference = 'Continue'
    & (Join-Path $root 'Run-Kitchen.bat') @kitchenArgs *> $null
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = if (Test-Path $log) { Get-Content -LiteralPath $log -Raw -Encoding UTF8 } else { '' }
    foreach ($m in [regex]::Matches($text, '(STG_RESOLVED|DW_RESULT|PRED_RESULT|PRED_GATE)=[^\r\n\]]*|ML: [^\r\n]*|ML auto: [^\r\n]*')) { Write-Host $m.Value }
    if ($code -ne 0) { Write-Output "FAIL Kitchen exit code $code. Log: $log"; exit 1 }
    & $python -B (Join-Path $root '03_Pentaho_ETL\validation\run_validation.py') --kitchen-log $log
    if ($LASTEXITCODE -ne 0) { Write-Output "FAIL validation ETL. Log: $log"; exit 1 }
    & $python -B (Join-Path $root '07_Integration\validation\run_integration_validation.py') --kitchen-log $log --tag $Tag
    if ($LASTEXITCODE -ne 0) { Write-Output "FAIL validation integration. Log: $log"; exit 1 }
    Write-Output "PASS CampusPulse $Tag"
    exit 0
} finally {
    $lock.Dispose()
}
