ThermalCore for Windows x64

The tray app and trace service are native Windows executables. Python and .NET
are not required. Core Temp supplies the per-core temperatures.

1. Right-click the ZIP and choose Extract All. Quit any older portable ThermalCore tray app first.
2. Install 64-bit Core Temp 1.21 or newer from https://www.alcpu.com/CoreTemp/.
   Enable "Start Core Temp with Windows" and turn off "Show Delta to Tj.Max."
3. Double-click Setup.cmd in the extracted folder and approve Windows Installer.
   Setup starts ThermalCore in the tray and registers it to start at sign-in.
4. Click the thermometer-chip icon under the taskbar's hidden-icons arrow.
   The floating panel opens in the top-right corner. Close it to keep monitoring.

ThermalCore samples temperatures in the background while you are signed in
and your PC is awake. It samples every 2 seconds, switching to 1 second during a
hot streak. For seven seconds, the source must exceed 85 C at 45% load or more,
or exceed 80 C at 70% load (45% on SMT cores) with a clock at least 20%
faster than a same-class peer. The chosen receiver must meet the same clock
gap for an early move. Missing clock data disables the earlier trigger.
The tray identifies one busy thread on the hottest eligible source. Its
same-class receiver must be below 80 C, at least 6 C cooler, at most 40%
loaded and at least 25 percentage points less loaded. The panel shows a
confirmed arrival and tracks both cores' temperatures. The preference is
temporary and is released early if the receiver warms by 6 C or reaches 80 C.
The pair stays reserved until both cores are at or below 80 C for 7 seconds.

Live scheduling requires one socket and processor group, matching per-core
sensors, and at least two available cores of the same class. The highest
tier on systems with three or more classes is excluded. ThermalCore respects
app affinity and explicit CPU sets. The Windows trace service starts on demand,
captures short samples in memory and exits after 60 idle seconds. Placement
attempts are at least 30 seconds apart.

Right-click the tray icon and choose Quit ThermalCore to stop for this session.
To remove the app and trace service, quit the tray and uninstall ThermalCore
in Windows Settings under Apps > Installed apps.
