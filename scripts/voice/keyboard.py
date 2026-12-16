"""Push-to-talk hotkey via evdev."""
import evdev
from evdev import InputDevice, categorize, ecodes
from PyQt6.QtCore import QThread, pyqtSignal

from . import config


def find_keyboards():
    devices = []
    for path in evdev.list_devices():
        try:
            dev = InputDevice(path)
            caps = dev.capabilities()
            if ecodes.EV_KEY in caps and config.HOTKEY in caps[ecodes.EV_KEY]:
                devices.append(dev)
        except Exception:
            pass
    return devices


class KeyboardListenerThread(QThread):
    key_pressed = pyqtSignal()

    def __init__(self, keyboards):
        super().__init__()
        self.keyboards = keyboards
        self.running = True

    def run(self):
        import selectors
        
        sel = selectors.DefaultSelector()
        for dev in self.keyboards:
            sel.register(dev, selectors.EVENT_READ)
            
        while self.running:
            events = sel.select(timeout=0.1)
            for key, _ in events:
                dev = key.fileobj
                try:
                    for event in dev.read():
                        if event.type == ecodes.EV_KEY:
                            kev = categorize(event)
                            if kev.scancode == config.HOTKEY and kev.keystate == kev.key_up:
                                self.key_pressed.emit()
                except OSError:
                    pass

    def stop(self):
        self.running = False
