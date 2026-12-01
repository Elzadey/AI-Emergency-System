"""
Pub-Sub Event Bus and event logging feed for Honeywell Industrial Twin.
"""
import time

class Event:
    def __init__(self, event_type, data=None):
        self.type = event_type
        self.data = data or {}
        self.timestamp = time.strftime("%H:%M:%S")

class EventBus:
    def __init__(self):
        self.listeners = {}
        self.history = []
        self.max_history = 100

    def subscribe(self, event_type, callback):
        if event_type not in self.listeners:
            self.listeners[event_type] = []
        self.listeners[event_type].append(callback)

    def dispatch(self, event_type, data=None):
        event = Event(event_type, data)
        self.history.append(event)
        if len(self.history) > self.max_history:
            self.history.pop(0)

        # Stream live simulation update to terminal console
        data_str = f" - {data}" if data else ""
        print(f"[{event.timestamp}] [EVENT] {event_type}{data_str}")

        if event_type in self.listeners:
            for callback in self.listeners[event_type]:
                callback(event)

    def get_recent(self, count=10):
        return self.history[-count:]
