ThermalCore for Windows

Extract the entire folder and double-click ThermalCore.exe once. Open the
taskbar's hidden-icons arrow and click the thermometer-in-a-chip icon to
show the floating CPU monitor. Close the panel to return to the tray.
Right-click the icon and choose Quit ThermalCore to exit the application.

Click Run handoff demo in the floating panel to run a bounded SHA-256
workload. Watch the sensor calibration first, then the scheduler decision.
Orange marks the source, and teal marks the destination when the thread
arrives. The decision card shows the temperatures sampled with that event.
The table continues refreshing independently. The demo uses a 57 C trigger
and may hold the worker in place if no destination meets the safety limits.
It moves only between physical cores in the same Windows efficiency class.
If Windows reports three or more classes, the highest class is excluded.
Close the window to stop the demo and return to the lightweight tray.

Live readings require the 64-bit Core Temp sensor provider to be running
with absolute temperatures enabled. Download it from the developer at
https://www.alcpu.com/CoreTemp/ if it is not already installed. For a clean
tray, turn off per-core sensor icons in Core Temp's notification area
settings. ThermalCore itself creates a single icon and only reads sensors
while its panel is open.
