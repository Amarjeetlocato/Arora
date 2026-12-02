import datetime
import threading

class EventBus:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if not cls._instance:
                cls._instance = super(EventBus, cls).__new__(cls)
                cls._instance.subscribers = []
        return cls._instance

    def subscribe(self, callback):
        """Subscribes a listener callback function to receive all system events."""
        with self._lock:
            if callback not in self.subscribers:
                self.subscribers.append(callback)

    def unsubscribe(self, callback):
        with self._lock:
            if callback in self.subscribers:
                self.subscribers.remove(callback)

    def emit(self, event_type, source, message):
        """Emits a system-wide event, mimicking a Linux kernel syslog event."""
        timestamp = datetime.datetime.now().strftime("%b %d %H:%M:%S.%f")[:-3]
        pid = threading.get_ident()
        syslog_entry = f"{timestamp} arora-kernel[{pid}]: [{event_type}] ({source}) {message}"

        with self._lock:
            for callback in self.subscribers:
                try:
                    callback(syslog_entry)
                except Exception:
                    pass
