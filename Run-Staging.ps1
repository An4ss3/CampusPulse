param(
    [string]$SourceDirectory = (Join-Path $PSScriptRoot '00_sources')
)

$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot 'Run-Pan.bat'
$transformations = Join-Path $PSScriptRoot '03_Pentaho_ETL\transformations'
$logDirectory = Join-Path $PSScriptRoot '03_Pentaho_ETL\logs'
$run = 'P3.2-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + $PID
$sources = @(
    @{ Number = '01'; Name = 'Filieres'; Expected = 4 }
    @{ Number = '02'; Name = 'Etudiants'; Expected = 240 }
    @{ Number = '03'; Name = 'Modules'; Expected = 80 }
    @{ Number = '04'; Name = 'Periodes'; Expected = 5 }
    @{ Number = '05'; Name = 'Inscriptions'; Expected = 1206 }
    @{ Number = '06'; Name = 'Notes_CC_TP'; Expected = 4805 }
    @{ Number = '07'; Name = 'Assiduite'; Expected = 4803 }
    @{ Number = '08'; Name = 'Examens_Finaux'; Expected = 3842 }
)

function Invoke-StagingPan([string]$Transformation, [string[]]$Parameters, [string]$Phase) {
    $file = Join-Path $transformations ($Transformation + '.ktr')
    $log = Join-Path $logDirectory ("$run-$Phase-$Transformation.log")
    Write-Host "Pan $Transformation ($Phase) -> $log"
    $lines = [Collections.Generic.List[string]]::new()
    $ErrorActionPreference = 'Continue'
    & $launcher "/file:$file" '/norep' '/level:Basic' @Parameters 2>&1 | ForEach-Object {
        $line = $_.ToString()
        $lines.Add($line)
        Add-Content -LiteralPath $log -Value $line -Encoding UTF8 -ErrorAction Stop
    }
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "Pan exit code $code ($Transformation). Log: $log" }
    return ($lines -join [Environment]::NewLine)
}

function Read-StagingResult([string]$Output) {
    $result = [regex]::Matches($Output, '\bSTAGING_RESULT=(RUNNING|SUCCESS|FAILED|SKIPPED|INVALID)\|([1-9][0-9]*)\b')
    if ($result.Count -ne 1) { throw 'Missing or ambiguous BatchID or status in Pan log.' }
    return [pscustomobject]@{
        Status = $result[0].Groups[1].Value
        BatchID = [int]$result[0].Groups[2].Value
    }
}

function Show-StagingCounts([string]$Output) {
    $counts = @{}
    foreach ($match in [regex]::Matches($Output, '\bSTAGING_COUNT=(\w+)\|(\d+)\|(\d+)\b')) {
        $name = $match.Groups[1].Value
        if ($counts.ContainsKey($name)) { throw "Duplicate count for $name." }
        $counts[$name] = $match
    }
    if ($counts.Count -ne $sources.Count) { throw 'Incomplete SQL row counts.' }
    $rows = foreach ($source in $sources) {
        $entry = $counts[$source.Name]
        if ($null -eq $entry -or [int]$entry.Groups[2].Value -ne $source.Expected) {
            throw "Invalid expected count for $($source.Name)."
        }
        [pscustomobject]@{ Source = $source.Name; Attendu = $source.Expected; Reel = [int]$entry.Groups[3].Value }
    }
    $expected = ($rows | Measure-Object Attendu -Sum).Sum
    $actual = ($rows | Measure-Object Reel -Sum).Sum
    @($rows) + [pscustomobject]@{ Source = 'TOTAL'; Attendu = $expected; Reel = $actual } |
        Format-Table -AutoSize | Out-Host
    return (@($rows | Where-Object { $_.Attendu -ne $_.Reel }).Count -eq 0)
}

$lock = $null
$runningBatch = $null
$batchTransform = 'TR_00_STG_Lot_Complet'
try {
    [void][IO.Directory]::CreateDirectory($logDirectory)
    $lock = [IO.File]::Open((Join-Path $logDirectory 'P3.2.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    $hashParameters = foreach ($source in $sources) {
        $file = Join-Path $SourceDirectory "$($source.Number)_$($source.Name).xlsx"
        $source.Path = (Get-Item -LiteralPath $file).FullName
        $source.Hash = (Get-FileHash -LiteralPath $source.Path -Algorithm SHA256).Hash.ToLowerInvariant()
        "/param:HASH_$($source.Number)=$($source.Hash)"
    }

    $output = Invoke-StagingPan $batchTransform (@('/param:ACTION=INIT') + $hashParameters) 'init'
    $result = Read-StagingResult $output
    $batch = $result.BatchID
    if ($result.Status -eq 'RUNNING') {
        $runningBatch = $batch
        foreach ($source in $sources) {
            $transformation = "TR_$($source.Number)_STG_$($source.Name)"
            $null = Invoke-StagingPan $transformation @("/param:BATCH_ID=$batch", "/param:SOURCE_XLSX=$($source.Path)") 'load'
        }
        foreach ($source in $sources) {
            if ((Get-FileHash -LiteralPath $source.Path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $source.Hash) {
                throw "Source changed during staging: $($source.Path)"
            }
        }
        $output = Invoke-StagingPan $batchTransform (@('/param:ACTION=COMPLETE', "/param:BATCH_ID=$batch") + $hashParameters) 'complete'
        $result = Read-StagingResult $output
        if ($result.BatchID -ne $batch) { throw 'Unexpected BatchID after closure.' }
        if ($result.Status -in 'FAILED', 'SUCCESS') { $runningBatch = $null }
    }

    $countsMatch = Show-StagingCounts $output
    if (-not $countsMatch -or $result.Status -notin 'SUCCESS', 'SKIPPED') {
        throw "Staging checks failed for BatchID=$batch ($($result.Status))."
    }
    Write-Output "PASS BatchID=$batch $($result.Status)"
    exit 0
} catch {
    $failure = $_
    if ($null -ne $runningBatch) {
        try {
            $output = Invoke-StagingPan $batchTransform (@('/param:ACTION=FAILED', "/param:BATCH_ID=$runningBatch") + $hashParameters) 'failed'
            $result = Read-StagingResult $output
            if ($result.Status -ne 'FAILED' -or $result.BatchID -ne $runningBatch) { throw 'Failure status unconfirmed.' }
            $null = Show-StagingCounts $output
        } catch {
            Write-Warning "Closure of BatchID=$runningBatch could not be confirmed: $_"
        }
    }
    Write-Output "FAIL $failure"
    exit 1
} finally {
    if ($null -ne $lock) { $lock.Dispose() }
}
