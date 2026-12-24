param(
    [Parameter(Mandatory)] [string]$Transformation,
    [string[]]$Param = @()
)
# Outil de developpement : execute une transformation avec Pan, journalise dans logs/ et
# n'affiche que les lignes utiles (erreurs, resultats, compteurs de fin d'etape).
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$file = Join-Path $root "03_Pentaho_ETL\transformations\$Transformation.ktr"
$log = Join-Path $root ("03_Pentaho_ETL\logs\dev-{0}-{1}.log" -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $Transformation)
$args2 = @("/file:$file", '/level:Basic') + ($Param | ForEach-Object { "/param:$_" })
$ErrorActionPreference = 'Continue'
& (Join-Path $root 'Run-Pan.bat') @args2 *> $log
$code = $LASTEXITCODE
Get-Content $log | Where-Object { $_ -match 'ERROR|Exception|DW_RESULT|STG_RESOLVED|CTRL=.*FAIL|Finished processing \(I=\d+, O=\d+, R=\d+, W=\d+, U=\d+, E=[1-9]' } |
    Select-Object -First 25 | ForEach-Object { $_.Substring(0, [Math]::Min(400, $_.Length)) }
Get-Content $log | Where-Object { $_ -match '(Écrire|Insérer|Ecrire).*Finished processing' } | ForEach-Object { $_ -replace '^.* - ', '' }
"EXIT=$code LOG=$log"
