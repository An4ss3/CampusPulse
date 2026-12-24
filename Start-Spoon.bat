@echo off
setlocal
rem Chemins configurables : definir CAMPUSPULSE_PENTAHO_ROOT, CAMPUSPULSE_JAVA_HOME, CAMPUSPULSE_JDBC_ROOT pour un autre poste.
if not defined CAMPUSPULSE_PENTAHO_ROOT set "CAMPUSPULSE_PENTAHO_ROOT=%USERPROFILE%\Downloads\Pentaho"
if not defined CAMPUSPULSE_JDBC_ROOT set "CAMPUSPULSE_JDBC_ROOT=%USERPROFILE%\Downloads\sqljdbc_13.6.0.0_enu\sqljdbc_13.6\enu"
set "PENTAHO_ROOT=%CAMPUSPULSE_PENTAHO_ROOT%"
if not defined CAMPUSPULSE_JAVA_HOME set "CAMPUSPULSE_JAVA_HOME=%PENTAHO_ROOT%\jdk-11.0.33.1+1"
set "PENTAHO_JAVA_HOME=%CAMPUSPULSE_JAVA_HOME%"
set "JAVA_HOME=%PENTAHO_JAVA_HOME%"
set "JDBC_ROOT=%CAMPUSPULSE_JDBC_ROOT%"
set "JDBC_JAR=%JDBC_ROOT%\jars\mssql-jdbc-13.6.0.jre11.jar"
set "JDBC_NATIVE=%JDBC_ROOT%\auth\x64"
if not exist "%PENTAHO_JAVA_HOME%\bin\java.exe" exit /b 2
if not exist "%JDBC_JAR%" exit /b 3
if not exist "%JDBC_NATIVE%\mssql-jdbc_auth-13.6.0.x64.dll" exit /b 4
set "PATH=%PENTAHO_JAVA_HOME%\bin;%JDBC_NATIVE%;%PATH%"
set "KETTLE_HOME=%~dp0pentaho-home"
if not exist "%KETTLE_HOME%" mkdir "%KETTLE_HOME%"
set "PENTAHO_DI_JAVA_OPTIONS=-Xms1024m -Xmx2048m -Xbootclasspath/a:%JDBC_JAR% -Duser.home=%KETTLE_HOME%"
call "%PENTAHO_ROOT%\data-integration\Spoon.bat" %*
exit /b %errorlevel%
