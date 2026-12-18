ThermalCore for Windows x64
See Version.txt for the installer version and Pack.txt for the update number.

Extract the entire ZIP. Quit an older ThermalCore tray instance before upgrading.
Run Setup.cmd. On a first installation, setup offers to download the official
signed PawnIO driver for CPU temperature access. Approve Windows installation.

At sign-in ThermalCore shows its logo. Click it and approve Start monitoring.
The panel shows temperature, load and clock speed. Close the panel to continue
monitoring, or choose Stop monitoring to end the session. Starting again asks
for consent. Check for updates compares the installed pack with the public site.

ThermalCore supports one x64 CPU socket and one Windows processor
group (up to 64 logical CPUs). Setup installs both CPU sensor modules.
Intel digital sensors can supply per-core readings or a package temperature.
Supported AMD Ryzen Zen CPUs report one CPU control temperature (Tctl).
Windows supplies per-core load and clock estimates. A dash marks missing data.

Placement requires sustained heat and a lighter receiver of the same class.
With a CPU-wide sensor the source must reach 70% load and both cores must
share a last-level cache. ThermalCore confirms the thread on the receiver
before reporting a handoff. The service exits after a minute without requests.

Source and setup guide: https://pranavprasad25.github.io/ThermalCore/

Quit from the tray menu. Uninstall ThermalCore in Windows Settings under Apps.
PawnIO is a shared driver with its own uninstall entry.
