"""Temporary Windows placement hints for a worker on a warm physical core."""


class CoolerCoreHints:
    def __init__(self, processors, channels, hot_c, set_preferred):
        self.processors = {p.logical: p for p in processors}
        self.channels = channels
        self.hot_c = hot_c
        self.set_preferred = set_preferred
        self.destination = None
        self.next_hint = 0.0

    def observe(self, now, cpu):
        if self.destination is None:
            return "", ""
        if now >= self.next_hint:
            self.clear()
            return "EXPIRED", "Preferred core was not observed within the hint window"
        processor = self.processors.get(cpu)
        if processor and processor.physical == self.destination.physical:
            self.clear()
            return "OBSERVED", f"Worker observed on preferred physical core {processor.physical}"
        return "", ""

    def clear(self):
        self.set_preferred(None)
        self.destination = None

    def decide(self, now, cpu, temps, prior_temps, interval, loads):
        source = self.processors.get(cpu)
        if source is None or now < self.next_hint:
            return "", ""
        current = temps[self.channels[source.physical]]
        if current < self.hot_c:
            return "", ""
        candidates = []
        for candidate in self.processors.values():
            if (not candidate.eligible or candidate.parked or candidate.physical == source.physical
                    or candidate.efficiency != source.efficiency or loads.get(candidate.logical, 1.) > .25):
                continue
            channel = self.channels[candidate.physical]
            # Allow a small thermal observation error while avoiding cores already warming sharply.
            warming = max(0., temps[channel] - prior_temps[channel]) / interval
            projected = temps[channel] + .5 * warming
            if current - projected >= 2.5:
                candidates.append((projected, loads[candidate.logical], candidate.logical))
        if not candidates:
            return "HOLD", "No distinct same-class core with temperature and utilization headroom"
        projected, _, destination = min(candidates)
        self.set_preferred(destination)
        self.destination = self.processors[destination]
        self.next_hint = now + 2.2
        return "HINT", f"CPU {cpu} at {current:g} C; prefer CPU {destination}, projected {projected:.2f} C"
