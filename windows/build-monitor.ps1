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
    & gcc @flags -mwindows tray.c updates.c windows-sample.c sensors.c scheduler.c client.c $resource -lshell32 -ladvapi32 -lgdi32 -lwinhttp -lntdll -lpowrprof -o (Join-Path $build 'ThermalCore.exe')
    if ($LASTEXITCODE) { throw 'Tray compilation failed.' }
    & gcc @flags broker.c cpu-sensors.c sensors.c $resource -lshell32 -lole32 -ladvapi32 -o (Join-Path $build 'ThermalCoreTrace.exe')
    if ($LASTEXITCODE) { throw 'Trace service compilation failed.' }
    $moduleZip = Join-Path $build 'modules.zip'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/namazso/PawnIO.Modules/releases/download/0.2.12/release_0_2_12.zip' -OutFile $moduleZip
    if ((Get-FileHash $moduleZip).Hash -ne '09698897ce19b92f1043a2e322cfcf0b1fe823e0b576971b178a65244fb0af9d') { throw 'Sensor module checksum mismatch.' }
    Expand-Archive -LiteralPath $moduleZip -DestinationPath (Join-Path $build 'modules')
    Copy-Item (Join-Path $build 'modules/IntelMSR.bin') $build
    Copy-Item (Join-Path $build 'modules/AMDFamily17.bin') $build
    Copy-Item (Join-Path $PSScriptRoot '../LICENSE') (Join-Path $package 'ThermalCore-LICENSE.txt')
    Copy-Item -LiteralPath 'THIRD-PARTY.txt' -Destination $package
    $packHeader = (Get-Content -LiteralPath 'pack.h' -Raw).Trim()
    if ($packHeader -notmatch '(?m)^#define THERMALCORE_PACK ([1-9][0-9]*)\r?$' -or [int]$Matches[1] -gt 65535) {
        throw 'Invalid pack number.'
    }
    $packNumber = [int]$Matches[1]
    $productVersion = (Get-Item -LiteralPath (Join-Path $build 'ThermalCore.exe')).VersionInfo.ProductVersion
    if ($productVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid Windows product version.' }
    Set-Content -LiteralPath (Join-Path $package 'Version.txt') -Value $productVersion -Encoding ascii
    Set-Content -LiteralPath (Join-Path $package 'Pack.txt') -Value $packNumber -Encoding ascii
    Copy-Item (Join-Path $build 'modules/COPYING') (Join-Path $package 'PawnIO-Modules-LICENSE.txt')
    Invoke-WebRequest -UseBasicParsing -Uri 'https://codeload.github.com/namazso/PawnIO.Modules/zip/refs/tags/0.2.12' -OutFile (Join-Path $package 'PawnIO-Modules-source.zip')
    if ((Get-FileHash -LiteralPath (Join-Path $package 'PawnIO-Modules-source.zip')).Hash -ne '7ef5858098c1ff117319037401662182c3cc16d17cac900ede5370ed62fb64c6') {
        throw 'PawnIO module source checksum mismatch.'
    }
    & wix build package.wxs -arch x64 -d "Bin=$build" -d "Notices=$package" -d "ProductVersion=$productVersion" -intermediateFolder $build -pdbtype none -o (Join-Path $package 'ThermalCore.msi')
    if ($LASTEXITCODE) { throw 'MSI packaging failed.' }
    $digest = (Get-FileHash -LiteralPath (Join-Path $package 'ThermalCore.msi')).Hash
    $setup = (Get-Content -Raw -LiteralPath 'Setup.cmd').Replace('@MSI_SHA256@',$digest)
    if (!$setup.Contains("TC_EXPECTED_SHA256=$digest")) { throw 'Missing MSI verification step.' }
    Set-Content -LiteralPath (Join-Path $package 'Setup.cmd') -Value $setup -Encoding ascii -NoNewline
    Copy-Item -LiteralPath 'monitor-readme.txt' -Destination (Join-Path $package 'Read me.txt')
    Compress-Archive -Path (Join-Path $package '*') -DestinationPath (Join-Path $outputRoot 'ThermalCore-Windows.zip')
} finally {
    Pop-Location
}
