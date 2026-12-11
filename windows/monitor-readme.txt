ThermalCore for Windows x64

1. Right-click the ZIP and choose Extract All. Quit any older portable ThermalCore tray app first.
2. Install 64-bit Core Temp 1.21 or newer from https://www.alcpu.com/CoreTemp/.
   Set it to start with Windows and display absolute per-core temperatures.
3. Double-click Setup.cmd in the extracted folder and approve Windows Installer.
   Setup starts ThermalCore in the tray and registers it to start at sign-in.
4. Click the thermometer-chip icon under the taskbar's hidden-icons arrow.
   The floating panel opens in the top-right corner. Close it to keep monitoring.

ThermalCore samples temperatures in the background while you are signed in
and your PC is awake. At 75 C or higher it looks for a busy app thread on the
hot core. It asks Windows to move the thread to a physical core of the same
class which is at least 6 C cooler, below 75 C and at most 45% loaded.
The panel records a handoff when Windows observes the thread on that CPU.
If there is no suitable destination or Windows declines, the app keeps watching.

Live scheduling requires one socket and processor group, matching per-core
sensors, and at least two available cores of the same class. The highest
tier on systems with three or more classes is excluded. ThermalCore respects
app affinity and explicit CPU sets. The Windows trace service captures short
samples in memory and returns observations for the calling user's session.

Right-click the tray icon and choose Quit ThermalCore to stop for this session.
To remove the app and trace service, quit the tray and uninstall ThermalCore
in Windows Settings under Apps > Installed apps.
