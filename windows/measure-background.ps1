param(
    [Parameter(Mandatory)][int]$TrayProcessId,
    [ValidateRange(2,3600)][int]$Samples = 60,
    [ValidateRange(1,60)][int]$IntervalSeconds = 2
)
$ErrorActionPreference = 'Stop'
$tray = Get-Process -Id $TrayProcessId
$targets = @($tray) + @(Get-Process -Name 'Core Temp' -ErrorAction SilentlyContinue)
$rows = foreach ($i in 1..$Samples) {
    foreach ($p in $targets) {
        $p.Refresh()
        if ($p.HasExited) { throw "$($p.ProcessName) exited during measurement." }
        [pscustomobject]@{
            Name = $p.ProcessName
            Working = $p.WorkingSet64 / 1MB
            Private = $p.PrivateMemorySize64 / 1MB
            CPU = $p.CPU
            Time = [Diagnostics.Stopwatch]::GetTimestamp()
        }
    }
    $broker = Get-Process -Name ThermalCoreTrace -ErrorAction SilentlyContinue
    if ($broker) { throw 'Broker is active. This measurement requires the ordinary monitoring state.' }
    if ($i -lt $Samples) { Start-Sleep -Seconds $IntervalSeconds }
}
foreach ($group in $rows | Group-Object Name) {
    $values = $group.Group
    $elapsed = ($values[-1].Time - $values[0].Time) / [Diagnostics.Stopwatch]::Frequency
    $sorted = @($values.Working | Sort-Object)
    $cpuSeconds = $values[-1].CPU - $values[0].CPU
    [pscustomobject]@{
        Process = $group.Name
        Samples = $values.Count
        Seconds = [math]::Round($elapsed,2)
        MeanWorkingMiB = [math]::Round(($sorted | Measure-Object -Average).Average,3)
        P95WorkingMiB = [math]::Round($sorted[[math]::Ceiling(0.95*$sorted.Count)-1],3)
        MaxWorkingMiB = [math]::Round($sorted[-1],3)
        MeanPrivateMiB = [math]::Round(($values.Private | Measure-Object -Average).Average,3)
        CPUSeconds = $cpuSeconds
        MachineCPUPercent = [math]::Round(100*$cpuSeconds/$elapsed/[Environment]::ProcessorCount,4)
    }
}
