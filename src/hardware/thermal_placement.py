"""Temperature-aware placement for a bursty owned worker."""

import time


class ThermalPlacement:
    """Move a warm worker during an existing rest between bursts."""

    def __init__(self, topology, channels, source, hot_c, initial_temperatures, *, profiled=False):
        # Comparing equal-class cores avoids trading a cooler arrival for a
        # slower execution class. The chip peak still includes every channel.
        self.channels = {p.logical: channels[p.logical] for p in topology
                         if p.logical in channels and (profiled or p.efficiency == source.efficiency)}
        self.channels[source.logical] = channels[source.logical]
        # The profiled policy stays resident longer under sustained work and
        # requires a larger thermal gain before waking another core.
        self.move_interval = 2.0 if profiled else 1.0
        self.reuse_interval = 4.0 if profiled else 2.0
        self.minimum_gap = 6.0 if profiled else 4.0
        # Adapt to idle conditions on AC or battery while intervening earlier
        # than the guarded scheduler during a hot start.
        self.trigger_c = min(hot_c - 7, max(initial_temperatures) + 3)
        self.last_handoff_us = None
        self.last_decision_to_placement_us = None
        self.last_move_at = -float("inf")
        self.previous = None
        self.last_departure = {}

    def decide(self, now, owner, temperatures, loads, hardware):
        self.last_handoff_us = self.last_decision_to_placement_us = None
        started = time.perf_counter_ns()
        previous = self.previous
        self.previous = (now, temperatures)
        current = temperatures[self.channels[owner]]
        peak = max(temperatures)
        if now - self.last_move_at < self.move_interval:
            return "HOLD", "Migration cooldown"
        if owner not in loads or current < self.trigger_c or peak - current > 4:
            return "HOLD", "Worker does not account for the current thermal peak"

        def projected(channel):
            warming = 0
            if previous is not None and now > previous[0]:
                warming = max(0, temperatures[channel] - previous[1][channel]) / (now - previous[0])
            return temperatures[channel] + min(5, .5 * warming)

        candidates = [(projected(channel), loads[cpu], cpu) for cpu, channel in self.channels.items()
                      if cpu != owner and loads.get(cpu, 1) <= .30
                      and now - self.last_departure.get(cpu, -float("inf")) >= self.reuse_interval]
        if not candidates:
            return "HOLD", "No idle physical core with comparable throughput"
        thermal, _, destination = min(candidates)
        if current - thermal < self.minimum_gap:
            return "HOLD", f"Destination has less than {self.minimum_gap:g} C of projected headroom"
        if hardware.running_cpu() != owner:
            raise RuntimeError("Worker placement changed before scheduling.")
        requested = time.perf_counter_ns()
        hardware.move_to(destination)
        if hardware.running_cpu() != destination:
            raise RuntimeError("The operating system did not confirm the planned placement.")
        confirmed = time.perf_counter_ns()
        self.last_handoff_us = (confirmed - requested) / 1000
        self.last_decision_to_placement_us = (confirmed - started) / 1000
        self.last_departure[owner] = self.last_move_at = now
        return "MOVE", f"CPU {owner} at {current:g} C to CPU {destination} projected at {thermal:.2f} C"
