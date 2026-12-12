ThermalCore for Windows x64

Extract the entire ZIP. Quit an older ThermalCore tray instance before upgrading.
Run Setup.cmd. On a first installation, setup offers to download the official
signed PawnIO driver for CPU temperature access. Approve Windows installation.

At sign-in ThermalCore shows its logo. Click it and approve Start monitoring.
The panel shows temperature, load and clock speed. Close the panel to continue
monitoring, or choose Stop monitoring to end the session. Starting again asks
for consent. Check for updates compares the installed pack with the public site.

Temperature monitoring uses the signed IntelMSR module on supported Intel CPUs.
Windows counters remain available if temperature access is unavailable. Automatic
placement requires valid per-core temperatures and loads in one processor group
and socket. The service exits after one minute without requests.

Quit from the tray menu. Uninstall ThermalCore in Windows Settings under Apps.
PawnIO is a shared driver with its own uninstall entry.
