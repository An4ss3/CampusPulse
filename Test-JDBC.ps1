$ErrorActionPreference = 'Stop'
# Chemins configurables : variables d'environnement CAMPUSPULSE_PENTAHO_ROOT, CAMPUSPULSE_JAVA_HOME, CAMPUSPULSE_JDBC_ROOT.
$pentahoRoot = if ($env:CAMPUSPULSE_PENTAHO_ROOT) { $env:CAMPUSPULSE_PENTAHO_ROOT } else { "$env:USERPROFILE\Downloads\Pentaho" }
$driverRoot = if ($env:CAMPUSPULSE_JDBC_ROOT) { $env:CAMPUSPULSE_JDBC_ROOT } else { "$env:USERPROFILE\Downloads\sqljdbc_13.6.0.0_enu\sqljdbc_13.6\enu" }
$java = Join-Path $pentahoRoot 'jdk-11.0.33.1+1\bin\java.exe'
$jar = Join-Path $driverRoot 'jars\mssql-jdbc-13.6.0.jre11.jar'
$nativeDir = Join-Path $driverRoot 'auth\x64'
$dll = Join-Path $nativeDir 'mssql-jdbc_auth-13.6.0.x64.dll'
foreach ($file in @($java, $jar, $dll)) {
    if (-not (Test-Path -LiteralPath $file)) { throw "Fichier introuvable : $file" }
}
$source = Join-Path $env:TEMP ('CampusPulseJdbc_' + [guid]::NewGuid().ToString('N') + '.java')
$previousPath = $env:PATH
try {
    $env:PATH = "$nativeDir;$previousPath"
    @'
import java.sql.*;
class CampusPulseJdbcCheck {
  public static void main(String[] args) throws Exception {
    Class.forName("com.microsoft.sqlserver.jdbc.SQLServerDriver");
    String url = "jdbc:sqlserver://localhost:1433;databaseName=CampusPulseDW;encrypt=true;trustServerCertificate=true;integratedSecurity=true;authenticationScheme=NativeAuthentication";
    try (Connection c = DriverManager.getConnection(url);
         Statement s = c.createStatement();
         ResultSet r = s.executeQuery("SELECT DB_NAME(), @@SERVERNAME")) {
      r.next();
      System.out.println("JDBC OK: database=" + r.getString(1) + ", server=" + r.getString(2));
    }
  }
}
'@ | Set-Content -LiteralPath $source -Encoding Ascii
    & $java "-Djava.library.path=$nativeDir" -cp $jar $source
    if ($LASTEXITCODE -ne 0) { throw "Test JDBC échoué (code $LASTEXITCODE)." }
}
finally {
    $env:PATH = $previousPath
    Remove-Item -LiteralPath $source -ErrorAction SilentlyContinue
}
