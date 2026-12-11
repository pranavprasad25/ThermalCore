param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $outputRoot) { throw "Choose a new output directory." }
$package = Join-Path $outputRoot 'ThermalCore'
$build = Join-Path $outputRoot 'build'
New-Item -ItemType Directory -Path $package,$build | Out-Null
Push-Location $PSScriptRoot
try {
    $resource = Join-Path $build 'icon.o'
    & windres thermalcore.rc -o $resource
    if ($LASTEXITCODE) { throw "Icon compilation failed." }
    & gcc -std=c11 -Os -Wall -Wextra -mwindows -s tray.c $resource -o (Join-Path $package 'ThermalCore.exe')
    if ($LASTEXITCODE) { throw "Tray launcher compilation failed." }
    $root = (Resolve-Path '..').Path
    $ico = Join-Path $PSScriptRoot 'thermalcore.ico'
    python -m PyInstaller --noconfirm --onedir --windowed --name ThermalCorePanel --noupx --paths $root --paths (Join-Path $root 'src') --exclude-module matplotlib --exclude-module numpy --icon $ico --add-data "${ico}:." --workpath $build --specpath $build --distpath (Join-Path $build 'dist') (Join-Path $root 'examples/live_temperature_panel.py')
    if ($LASTEXITCODE) { throw "Monitor build failed." }
    Move-Item -LiteralPath (Join-Path $build 'dist/ThermalCorePanel') -Destination (Join-Path $package 'monitor')
    Copy-Item -LiteralPath 'monitor-readme.txt' -Destination (Join-Path $package 'Read me.txt')
    Compress-Archive -LiteralPath $package -DestinationPath (Join-Path $outputRoot 'ThermalCore-Windows.zip')
} finally {
    Pop-Location
}
