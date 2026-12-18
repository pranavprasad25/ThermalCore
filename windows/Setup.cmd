@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "TC_MSI=%~dp0ThermalCore.msi"
set "TC_EXPECTED_SHA256=@MSI_SHA256@"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; if ((Get-FileHash -LiteralPath $env:TC_MSI -Algorithm SHA256).Hash -ne $env:TC_EXPECTED_SHA256) {throw 'Installer verification failed. Download the complete ZIP again.'}"
if errorlevel 1 exit /b 1
if exist "%~dp0Version.txt" (
    echo ThermalCore for Windows
    type "%~dp0Version.txt"
)
set "quiet="
if /i "%~1"=="/quiet" set "quiet=1"
"%SystemRoot%\System32\sc.exe" query PawnIO >nul 2>&1
if errorlevel 1 goto driver
if exist "%ProgramW6432%\PawnIO\PawnIOLib.dll" goto install
if exist "%ProgramFiles%\PawnIO\PawnIOLib.dll" goto install
:driver
if defined quiet goto fetch
"%SystemRoot%\System32\choice.exe" /M "Install the signed PawnIO sensor driver for AMD and Intel CPU temperatures through setup"
if not "%errorlevel%"=="1" exit /b 1
:fetch
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -Command ^
  "$ErrorActionPreference='Stop'; $file=Join-Path $env:TEMP ('PawnIO-'+[guid]::NewGuid()+'.exe');" ^
  "Invoke-WebRequest -UseBasicParsing 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe' -OutFile $file;" ^
  "$digest=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($file))).Replace('-',''); if ($digest -ne '1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032' -or (Get-AuthenticodeSignature -LiteralPath $file).Status -ne 'Valid') { throw 'Driver verification failed.' };" ^
  "$p=Start-Process -FilePath $file -ArgumentList '-install','-silent' -Verb RunAs -PassThru -Wait; if ($p.ExitCode -eq 3010) { Write-Output 'Restart Windows to enable CPU sensors.' } else { exit $p.ExitCode }"
if errorlevel 1 exit /b %errorlevel%
:install
set "display=/qb"
if defined quiet set "display=/qn"
"%SystemRoot%\System32\msiexec.exe" /i "%~dp0ThermalCore.msi" %display% /norestart
if errorlevel 1 exit /b %errorlevel%
if defined quiet exit /b 0
if defined ProgramW6432 (
    start "" "%ProgramW6432%\ThermalCore\ThermalCore.exe"
) else (
    start "" "%ProgramFiles%\ThermalCore\ThermalCore.exe"
)
