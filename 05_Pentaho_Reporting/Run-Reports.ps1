[CmdletBinding()]
param(
    [ValidateSet('Export', 'Validate', 'Build')]
    [string]$Mode = 'Export',
    [ValidateNotNullOrEmpty()][string]$Annee = '*',
    [ValidateNotNullOrEmpty()][string]$Semestre = '*',
    [ValidateNotNullOrEmpty()][string]$Filiere = '*',
    [string]$PentahoRoot = $(if ($env:CAMPUSPULSE_PENTAHO_ROOT) { $env:CAMPUSPULSE_PENTAHO_ROOT } else { "$env:USERPROFILE\Downloads\Pentaho" }),
    [string]$JdbcRoot = $(if ($env:CAMPUSPULSE_JDBC_ROOT) { $env:CAMPUSPULSE_JDBC_ROOT } else { "$env:USERPROFILE\Downloads\sqljdbc_13.6.0.0_enu\sqljdbc_13.6\enu" })
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$javaBin = if ($env:CAMPUSPULSE_JAVA_HOME) { Join-Path $env:CAMPUSPULSE_JAVA_HOME 'bin' } else { Join-Path $PentahoRoot 'jdk-11.0.33.1+1\bin' }
$java = Join-Path $javaBin 'java.exe'
$javac = Join-Path $javaBin 'javac.exe'
$lib = Join-Path $PentahoRoot 'report-designer\lib'
$jar = Join-Path $JdbcRoot 'jars\mssql-jdbc-13.6.0.jre11.jar'
$nativeDir = Join-Path $JdbcRoot 'auth\x64'
$dll = Join-Path $nativeDir 'mssql-jdbc_auth-13.6.0.x64.dll'
$stamp = (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$log = Join-Path $logDir "$Mode-$stamp.log"
$work = Join-Path $root "validation\$stamp"
$pdf = Join-Path $work 'pdf'
$classes = Join-Path $work 'classes'
$localHome = Join-Path $work 'home'
$previousPath = $env:PATH
$previousEncoding = [Console]::OutputEncoding

function Invoke-LoggedNative {
    param([string]$Executable, [string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    & $Executable @Arguments 2>&1 | ForEach-Object { $_.ToString() } |
        Tee-Object -FilePath $log -Append | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Native command failed ($LASTEXITCODE): $Executable"
    }
}

try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    "CampusPulse / $Mode / $(Get-Date -Format o)" | Tee-Object -FilePath $log | Out-Host
    foreach ($dependency in @($java, $javac, $lib, $jar, $dll)) {
        if (-not (Test-Path -LiteralPath $dependency)) { throw "Missing dependency: $dependency" }
    }
    New-Item -ItemType Directory -Path $classes, $pdf, $localHome -Force | Out-Null
    $env:PATH = "$nativeDir;$previousPath"
    $classPath = "$classes;$lib\*;$jar"
    $sources = @(Get-ChildItem -LiteralPath (Join-Path $root 'src') -Filter '*.java' -File |
        ForEach-Object { $_.FullName })
    Invoke-LoggedNative -Executable $javac -Arguments (@('-encoding', 'UTF-8', '-cp', $classPath, '-d', $classes) + $sources)
    # java.exe (Windows) developpe un argument * non protege en liste de fichiers du dossier courant :
    # les filtres sont transmis entre guillemets (passage d'arguments natif "Legacy").
    $PSNativeCommandArgumentPassing = 'Legacy'
    $quotedFilters = @($Annee, $Semestre, $Filiere) | ForEach-Object { '"' + $_ + '"' }
    Invoke-LoggedNative -Executable $java -Arguments (@(
        '-Djava.awt.headless=true', '-Dfile.encoding=UTF-8', "-Duser.home=$localHome", "-Djava.library.path=$nativeDir",
        '-cp', $classPath, 'CampusPulseReports', $root, $pdf, $Mode) + $quotedFilters)
    if ($Mode -eq 'Validate') { Write-Host "Synthetic validation PDFs: $pdf" }
    Write-Host "Log: $log"
    exit 0
} catch {
    $_.ToString() | Tee-Object -FilePath $log -Append | Out-Host
    Write-Host "Log: $log"
    exit 1
} finally {
    $env:PATH = $previousPath
    [Console]::OutputEncoding = $previousEncoding
    # Remove only this invocation's compiler output and isolated Java home.
    $workPrefix = [IO.Path]::GetFullPath($work).TrimEnd('\') + '\'
    foreach ($transient in @($classes, $localHome)) {
        if (Test-Path -LiteralPath $transient) {
            $resolved = (Resolve-Path -LiteralPath $transient).ProviderPath
            if ($resolved.StartsWith($workPrefix, [StringComparison]::OrdinalIgnoreCase)) {
                Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    }
    if ((Test-Path -LiteralPath $pdf) -and -not (Get-ChildItem -LiteralPath $pdf -Force)) {
        Remove-Item -LiteralPath $pdf
    }
    if ((Test-Path -LiteralPath $work) -and -not (Get-ChildItem -LiteralPath $work -Force)) {
        Remove-Item -LiteralPath $work
    }
}
