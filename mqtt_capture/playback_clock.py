"""Controllable scheduler clock; source-time engines still use VirtualClock.

Pause and speed are Python controls for replay tools, not environmental write APIs.
"""
import threading
import time
from .replay import speed_ratio

class PlaybackClock:
    def __init__(self, speed=1, *, wall_ns=time.monotonic_ns):
        self.wall_ns = wall_ns
        self.lock = threading.Condition(threading.RLock())
        self.speed = speed_ratio(speed)
        self.anchor_ns = 0
        self.wall_anchor = wall_ns()
        self.paused = False

    def now_ns(self):
        with self.lock:
            elapsed = 0 if self.paused else self.wall_ns() - self.wall_anchor
            return self.anchor_ns + elapsed * self.speed.numerator // self.speed.denominator

    def set_speed(self, speed):
        ratio = speed_ratio(speed)
        with self.lock:
            self.anchor_ns = self.now_ns()
            self.wall_anchor = self.wall_ns()
            self.speed = ratio
            self.lock.notify_all()

    def pause(self):
        with self.lock:
            self.anchor_ns = self.now_ns()
            self.wall_anchor = self.wall_ns()
            self.paused = True
            self.lock.notify_all()

    def resume(self):
        with self.lock:
            if self.paused:
                self.wall_anchor = self.wall_ns()
                self.paused = False
                self.lock.notify_all()

    def wait_until(self, deadline_ns, stop):
        with self.lock:
            while not stop.is_set():
                remaining = deadline_ns - self.now_ns()
                if remaining <= 0 and not self.paused:
                    return
                delay = .05 if self.paused else min(.05, max(0, remaining/1e9/float(self.speed)))
                self.lock.wait(delay)
