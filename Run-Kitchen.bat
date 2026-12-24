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
set "PDI_DIR=%PENTAHO_ROOT%\data-integration"
set "INITIAL_DIR=%CD%"
pushd "%PDI_DIR%" || exit /b 5
"%PENTAHO_JAVA_HOME%\bin\java.exe" --add-opens java.base/java.net=ALL-UNNAMED --add-opens java.base/java.lang=ALL-UNNAMED --add-opens java.base/sun.net.www.protocol.jar=ALL-UNNAMED -Xms1024m -Xmx2048m "-Duser.home=%KETTLE_HOME%" "-DKETTLE_HOME=%KETTLE_HOME%" "-Djava.library.path=%JDBC_NATIVE%;%PDI_DIR%\libswt\win64" -Djava.locale.providers=COMPAT,SPI -cp "launcher\launcher.jar;%JDBC_JAR%" org.pentaho.commons.launcher.Launcher -lib ..\libswt\win64 -main org.pentaho.di.kitchen.Kitchen -initialDir "%INITIAL_DIR%"\ %*
set "KITCHEN_EXIT=%errorlevel%"
popd
exit /b %KITCHEN_EXIT%
