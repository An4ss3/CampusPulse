[CmdletBinding()]
param(
    [string]$DesktopBin = 'C:\Program Files\Microsoft Power BI Desktop\bin',
    [string]$PythonPath,
    [string]$ScriptDomPath = 'C:\Program Files\Microsoft SQL Server Management Studio 22\Release\Common7\IDE\Extensions\Application\Microsoft.SqlServer.TransactSql.ScriptDom.dll',
    [switch]$Sql,
    [string]$Server = 'localhost,1433',
    [string]$Database = 'CampusPulseDW'
)

$ErrorActionPreference = 'Stop'
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)
if (-not $PythonPath) {
    $venvPython = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) { $PythonPath = $venvPython }
    else { $PythonPath = (Get-Command python -ErrorAction Stop).Source }
}

$inventory = @{ tom = $false; error = $null }
$assemblyPath = Join-Path $DesktopBin 'Microsoft.PowerBI.Tabular.dll'
if (Test-Path -LiteralPath $assemblyPath) {
    try {
        [void][Reflection.Assembly]::LoadFrom($assemblyPath)
        $definition = Join-Path $PSScriptRoot 'CampusPulse.SemanticModel\definition'
        $databaseModel = [Microsoft.AnalysisServices.Tabular.TmdlSerializer]::DeserializeDatabaseFromFolder($definition)
        $model = $databaseModel.Model
        $tables = @(
            foreach ($table in $model.Tables) {
                @{
                    name = $table.Name
                    tag = $table.LineageTag
                    columns = @(foreach ($column in $table.Columns) {
                        @{
                            name = $column.Name; type = "$($column.DataType)"; tag = $column.LineageTag
                            hidden = $column.IsHidden; key = $column.IsKey; source = $column.SourceColumn
                            sortBy = $column.SortByColumn.Name
                        }
                    })
                    measures = @(foreach ($measure in $table.Measures) {
                        @{
                            name = $measure.Name; expression = $measure.Expression; tag = $measure.LineageTag
                            folder = $measure.DisplayFolder; format = $measure.FormatString
                        }
                    })
                    hierarchies = @(foreach ($hierarchy in $table.Hierarchies) {
                        @{
                            name = $hierarchy.Name; tag = $hierarchy.LineageTag
                            levels = @(foreach ($level in ($hierarchy.Levels | Sort-Object Ordinal)) {
                                @{ name = $level.Name; column = $level.Column.Name; ordinal = $level.Ordinal; tag = $level.LineageTag }
                            })
                        }
                    })
                    partitions = @(foreach ($partition in $table.Partitions) {
                        @{ name = $partition.Name; mode = "$($partition.Mode)"; expression = $partition.Source.Expression }
                    })
                }
            }
        )
        $inventory = @{
            tom = $true; compatibility = $databaseModel.CompatibilityLevel; culture = $model.Culture
            desktop = (Get-Item (Join-Path $DesktopBin 'PBIDesktop.exe')).VersionInfo.FileVersion
            tables = $tables
            expressions = @(foreach ($expression in $model.Expressions) {
                @{ name = $expression.Name; expression = $expression.Expression; tag = $expression.LineageTag }
            })
            relationships = @(foreach ($relationship in $model.Relationships) {
                @{
                    name = $relationship.Name
                    fromTable = $relationship.FromColumn.Table.Name; from = $relationship.FromColumn.Name
                    toTable = $relationship.ToColumn.Table.Name; to = $relationship.ToColumn.Name
                    fromCardinality = "$($relationship.FromCardinality)"; toCardinality = "$($relationship.ToCardinality)"
                    crossFilter = "$($relationship.CrossFilteringBehavior)"; active = $relationship.IsActive
                }
            })
        }
    } catch {
        $inventory.error = $_.Exception.Message
    }
} else {
    $inventory.error = "DLL TOM introuvable dans $DesktopBin"
}

$inventory.sqlSyntax = @{ available = $false }
if (Test-Path -LiteralPath $ScriptDomPath) {
    try {
        [void][Reflection.Assembly]::LoadFrom($ScriptDomPath)
        $parser = [Microsoft.SqlServer.TransactSql.ScriptDom.TSql170Parser]::new($true)
        $sqlFile = Join-Path $PSScriptRoot 'verification_kpi.sql'
        $sqlReader = [IO.StringReader]::new([IO.File]::ReadAllText($sqlFile))
        $parseErrors = $null
        try { $tree = $parser.Parse($sqlReader, [ref]$parseErrors) }
        finally { $sqlReader.Dispose() }
        $inventory.sqlSyntax = @{
            available = $true; batches = $tree.Batches.Count
            errors = @(foreach ($item in $parseErrors) { "L$($item.Line), C$($item.Column) - $($item.Message)" })
        }
    } catch {
        $inventory.sqlSyntax = @{ available = $true; errors = @($_.Exception.Message) }
    }
}

$inventory | ConvertTo-Json -Depth 20 -Compress | & $PythonPath -B (Join-Path $PSScriptRoot 'validation\validate_project.py')
$validationExit = $LASTEXITCODE

if ($Sql) {
    $sqlcmd = (Get-Command sqlcmd -ErrorAction Stop).Source
    & $sqlcmd -S $Server -d $Database -E -l 5 -b -f 65001 -i (Join-Path $PSScriptRoot 'verification_kpi.sql')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
exit $validationExit
