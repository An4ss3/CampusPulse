param(
    [string]$SourceXlsx = (Join-Path $PSScriptRoot '00_sources\01_Filieres.xlsx')
)
$ErrorActionPreference = 'Stop'
$source = (Get-Item -LiteralPath $SourceXlsx).FullName
if ([IO.Path]::GetFileName($source) -cne '01_Filieres.xlsx') {
    throw 'Expected a file named 01_Filieres.xlsx.'
}
$launcher = Join-Path $PSScriptRoot 'Run-Pan.bat'
$transforms = Join-Path $PSScriptRoot '03_Pentaho_ETL\transformations'
$logDir = Join-Path $PSScriptRoot '03_Pentaho_ETL\logs'
[void][IO.Directory]::CreateDirectory($logDir)
$logPath = Join-Path $logDir ('P3.1-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + $PID + '.log')

function Invoke-PilotPan([string]$Transformation, [string[]]$Parameters) {
    $ErrorActionPreference = 'Continue'
    $file = Join-Path $transforms ($Transformation + '.ktr')
    $lines = [Collections.Generic.List[string]]::new()
    & $launcher "/file:$file" '/norep' '/level:Basic' @Parameters 2>&1 | ForEach-Object {
        $line = $_.ToString()
        $lines.Add($line)
        Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8 -ErrorAction Stop
    }
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "Pan exit code $code ($Transformation). Log: $logPath" }
    return ($lines -join [Environment]::NewLine)
}

$lock = [IO.File]::Open((Join-Path $logDir 'P3.1.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $hash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
    $batchTransform = 'TR_00_Pilot_Batch_Filieres'
    $output = Invoke-PilotPan $batchTransform @('/param:ACTION=INIT', "/param:FILE_HASH=$hash")
    if ($output -match '\bCAMPUSPULSE_PILOT_SKIP\b') {
        Write-Host "Pilot already successful. Skipped. Log: $logPath"
        return
    }
    if ($output -notmatch '\bCAMPUSPULSE_PILOT_BATCH=([1-9][0-9]*)\b') {
        throw "Batch identifier missing from Pan output. Log: $logPath"
    }
    $batch = $Matches[1]
    try {
        $null = Invoke-PilotPan 'TR_01_STG_Filieres' @("/param:BATCH_ID=$batch", "/param:SOURCE_XLSX=$source")
        if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() -ne $hash) {
            throw 'The source changed during the pilot.'
        }
        $output = Invoke-PilotPan $batchTransform @('/param:ACTION=SUCCESS', "/param:BATCH_ID=$batch", "/param:FILE_HASH=$hash")
        if ($output -notmatch '\bCAMPUSPULSE_PILOT_SUCCESS\b') { throw "Batch closure unconfirmed. Log: $logPath" }
    } catch {
        try {
            $null = Invoke-PilotPan $batchTransform @('/param:ACTION=FAILED', "/param:BATCH_ID=$batch", "/param:FILE_HASH=$hash")
        } catch {
            Write-Warning "Could not mark batch $batch FAILED. Log: $logPath"
        }
        throw
    }
    Write-Host "Pilot batch $batch validated. Log: $logPath"
} finally {
    $lock.Dispose()
}
