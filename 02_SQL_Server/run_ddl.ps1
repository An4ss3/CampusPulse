<#
.SYNOPSIS  Runs the CampusPulseDW DDL scripts with sqlcmd (Windows authentication, no password stored).
.PARAMETER Server     SQL Server instance (default localhost).
.PARAMETER AllowData  Do not require empty tables in 09 (use after Pentaho loading).
.PARAMETER ChecksOnly Run only 08 (reconciliation) and 09 (schema validation).
Safe to run several times: scripts only create missing objects, never drop or truncate.
#>
param(
    [string]$Server = 'localhost',
    [switch]$AllowData,
    [switch]$ChecksOnly
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$db = 'CampusPulseDW'
$expectEmpty = if ($AllowData) { 0 } else { 1 }

function Invoke-Script([string]$File, [string]$Database) {
    Write-Host "==> $File (database $Database)"
    & sqlcmd -S $Server -d $Database -E -C -b -I -v ExpectEmpty=$expectEmpty -i (Join-Path $here $File)
    if ($LASTEXITCODE -ne 0) { throw "sqlcmd failed on $File (exit $LASTEXITCODE)" }
}

if (-not (Get-Command sqlcmd -ErrorAction SilentlyContinue)) { throw 'sqlcmd not found in PATH.' }
if (-not $ChecksOnly) {
    Invoke-Script '01_create_database.sql' 'master'
    foreach ($f in '02_create_schemas.sql','03_create_staging.sql','04_create_dimensions.sql','05_create_facts.sql',
                   '06_create_etl_metadata.sql','07_create_views.sql') { Invoke-Script $f $db }
}
Invoke-Script '08_quality_checks.sql' $db
Invoke-Script '09_validation_schema.sql' $db
Write-Host 'DDL run finished without error.'

