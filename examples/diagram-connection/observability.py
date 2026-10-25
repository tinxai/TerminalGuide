"""Local observability sink used by the architecture demonstration."""


class TraceSink:
    def __init__(self):
        self.events = []

    def record(self, component, status):
        event = {"component": component, "status": status}
        self.events.append(event)
        return event
