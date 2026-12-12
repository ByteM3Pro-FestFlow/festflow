"""Driverele senzorilor: radarul HLK-LD2450 (UART) și laserul VL53L0X (I2C)."""
from __future__ import annotations

import threading
import time

NO_TARGET_MM = 9999   # laser sees nothing in range


QUIET = False          # reluările (--replay, testele) nu scriu fiecare trecere


def log(msg: str) -> None:
    if not QUIET:
        print(time.strftime("%H:%M:%S"), msg, flush=True)


# =============================================================================
# HLK-LD2450 radar (UART, 256000 baud)
# =============================================================================
class LD2450:
    DATA_HEADER = b"\xAA\xFF\x03\x00"
    CMD_HEADER = b"\xFD\xFC\xFB\xFA"
    CMD_FOOTER = b"\x04\x03\x02\x01"

    def __init__(self, on_frame, port: str | None = None, baud: int = 256000):
        self.on_frame = on_frame
        self.ser = None
        if port:
            import serial  # pyserial
            self.ser = serial.Serial(port, baud, timeout=0.05)
            self.ser.reset_input_buffer()
        self.buf = bytearray()
        self.acks: dict[int, tuple[int, bytes]] = {}
        self.cv = threading.Condition()
        self.bytes_in = 0
        self.frames = 0
        self.first_bytes = b""

    @staticmethod
    def _signmag(lo: int, hi: int) -> int:
        """X, Y and speed: bit 15 set = positive, clear = negative."""
        mag = ((hi & 0x7F) << 8) | lo
        return mag if hi & 0x80 else -mag

    def feed(self, data: bytes) -> None:
        """Parse raw bytes; data frames go to on_frame, command replies to self.acks."""
        if len(self.first_bytes) < 32:
            self.first_bytes += data[: 32 - len(self.first_bytes)]
        self.bytes_in += len(data)
        self.buf += data
        while True:
            starts = [i for i in (self.buf.find(self.DATA_HEADER), self.buf.find(self.CMD_HEADER)) if i >= 0]
            if not starts:
                if len(self.buf) > 3:
                    del self.buf[:-3]            # keep a possibly split header
                return
            del self.buf[:min(starts)]
            if self.buf.startswith(self.DATA_HEADER):
                if len(self.buf) < 30:
                    return
                frame = bytes(self.buf[:30])
                if frame[28:30] != b"\x55\xCC":
                    del self.buf[:4]             # corrupt: resync after this header
                    continue
                del self.buf[:30]
                self._data_frame(frame)
            else:
                if len(self.buf) < 6:
                    return
                n = int.from_bytes(self.buf[4:6], "little")
                if n < 4 or n > 64:
                    del self.buf[:4]
                    continue
                total = 10 + n
                if len(self.buf) < total:
                    return
                frame = bytes(self.buf[:total])
                del self.buf[:total]
                if frame[-4:] == self.CMD_FOOTER and frame[7] == 0x01:
                    with self.cv:
                        self.acks[frame[6]] = (int.from_bytes(frame[8:10], "little"), frame[10:-4])
                        self.cv.notify_all()

    def _data_frame(self, f: bytes) -> None:
        targets = []
        for i in range(3):
            p = f[4 + i * 8: 12 + i * 8]
            x, y = self._signmag(p[0], p[1]), self._signmag(p[2], p[3])
            if x or y:                           # an all-zero slot means "no target"
                targets.append({"i": i + 1, "x": x, "y": y,
                                "s": self._signmag(p[4], p[5]), "r": p[6] | (p[7] << 8)})
        self.frames += 1
        self.on_frame(targets)

    def run(self) -> None:
        while True:
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except Exception as e:  # unplugged, permissions, ...
                log(f"Radar read error: {e}")
                time.sleep(1)
                continue
            if data:
                self.feed(data)

    def command(self, cmd: int, value: bytes = b"", timeout: float = 1.0):
        frame = (self.CMD_HEADER + (2 + len(value)).to_bytes(2, "little") + bytes([cmd, 0])
                 + value + self.CMD_FOOTER)
        with self.cv:
            self.acks.pop(cmd, None)
        self.ser.write(frame)
        self.ser.flush()
        end = time.monotonic() + timeout
        with self.cv:
            while cmd not in self.acks:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.cv.wait(left)
            return self.acks.pop(cmd)

    def configure(self) -> str | None:
        """Read the firmware version and switch to multi-target tracking.
        Returns the version, or None if the radar did not answer."""
        ok = lambda a: a is not None and a[0] == 0
        if not any(ok(self.command(0xFF, b"\x01\x00")) for _ in range(3)):   # enter config mode
            return None
        fw = ""
        a = self.command(0xA0)                                               # firmware version
        if ok(a) and len(a[1]) >= 8:
            d = a[1]
            fw = "V%d.%02X.%02X%02X%02X%02X" % (d[3], d[2], d[7], d[6], d[5], d[4])
        self.command(0x90)                                                   # multi-target tracking
        self.command(0xFE)                                                   # leave config mode
        return fw


# =============================================================================
# VL53L0X laser (I2C)
# =============================================================================
class Laser:
    def __init__(self, on_reading):
        import board
        import busio
        import adafruit_vl53l0x
        self.on_reading = on_reading
        self.dev = adafruit_vl53l0x.VL53L0X(busio.I2C(board.SCL, board.SDA))
        self.dev.measurement_timing_budget = 33000
        self.dev.start_continuous()

    def read_mm(self) -> int:
        mm = self.dev.range                      # waits for the next reading (~33 ms)
        return mm if 0 < mm < 2000 else NO_TARGET_MM

    def run(self) -> None:
        while True:
            try:
                self.on_reading(self.read_mm())
            except Exception as e:
                log(f"Laser read error: {e}")
                time.sleep(0.5)


