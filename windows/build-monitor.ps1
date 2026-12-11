param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $outputRoot) { throw "Choose a new output directory." }
$package = Join-Path $outputRoot 'ThermalCore'
$build = Join-Path $outputRoot 'build'
New-Item -ItemType Directory -Path $package,$build | Out-Null
Push-Location $PSScriptRoot
try {
    if ((& gcc -dumpmachine) -notmatch 'x86_64') { throw 'An x64 MinGW-w64 compiler is required.' }
    $resource = Join-Path $build 'icon.o'
    & windres thermalcore.rc -o $resource
    if ($LASTEXITCODE) { throw 'Icon compilation failed.' }
    $flags = @('-std=c11','-Os','-Wall','-Wextra','-Werror','-static','-s')
    & gcc @flags -mwindows tray.c sensors.c scheduler.c client.c $resource -lshell32 -ladvapi32 -lgdi32 -o (Join-Path $build 'ThermalCore.exe')
    if ($LASTEXITCODE) { throw 'Tray compilation failed.' }
    & gcc @flags broker.c -lole32 -ladvapi32 -o (Join-Path $build 'ThermalCoreTrace.exe')
    if ($LASTEXITCODE) { throw 'Trace service compilation failed.' }
    & wix build package.wxs -arch x64 -d "Bin=$build" -intermediateFolder $build -pdbtype none -o (Join-Path $package 'ThermalCore.msi')
    if ($LASTEXITCODE) { throw 'MSI packaging failed.' }
    Copy-Item -LiteralPath 'Setup.cmd' -Destination $package
    Copy-Item -LiteralPath 'monitor-readme.txt' -Destination (Join-Path $package 'Read me.txt')
    Compress-Archive -Path (Join-Path $package '*') -DestinationPath (Join-Path $outputRoot 'ThermalCore-Windows.zip')
} finally {
    Pop-Location
}
