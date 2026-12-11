@echo off
setlocal
"%SystemRoot%\System32\msiexec.exe" /i "%~dp0ThermalCore.msi" /qb
if errorlevel 1 exit /b %errorlevel%
if defined ProgramW6432 (
    start "" "%ProgramW6432%\ThermalCore\ThermalCore.exe"
) else (
    start "" "%ProgramFiles%\ThermalCore\ThermalCore.exe"
)
