# ThermalCore

ThermalCore is a native Windows x64 tray monitor and thermal scheduler. Its panel shows temperature, load and clock speed for each physical CPU core. Click the ThermalCore logo and approve monitoring for the session. Closing the panel keeps monitoring active. **Stop monitoring** releases the sensors. [Windows packs and setup guide](https://pranavprasad25.github.io/ThermalCore/)

## How it works

Windows supplies processor topology and performance counters. On supported Intel CPUs the ThermalCore service reads the digital temperature sensors through the signed PawnIO driver. Where per-core temperatures are unavailable, the panel can still show Windows counters. Automatic placement requires valid temperature and load readings.

When a busy core stays above 85 °C for seven seconds, ThermalCore looks for a cooler physical core in the same performance class. A core above 80 °C can also qualify when its load and clock speed meet the early-intervention thresholds. The receiver must be below 80 °C, at least 6 °C cooler and at least 25 percentage points less loaded. ThermalCore asks Windows to give one busy application thread a temporary preference for that receiver. A handoff appears in the panel once Windows observes the thread there.

## Who it helps

Laptop users running long builds, renders or other sustained CPU work can see whether heat is concentrated on one core while another has capacity. Developers and hardware testers can use the live readings and confirmed handoffs to study a workload on their own machine. Cooling and completion time depend on the hardware, workload and Windows scheduling decisions.
