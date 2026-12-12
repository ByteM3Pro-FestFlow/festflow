"""Fake LD2450 on a pseudo-terminal: streams one moving target at 10 Hz and answers
config commands (0xFF, 0xA0, 0xFE, ...). start() returns the serial device path."""
import os, threading, time, math, sys, tty
def sm(v): raw = (v | 0x8000) if v >= 0 else -v; return bytes([raw & 0xFF, raw >> 8])
def start():
    master, slave = os.openpty(); tty.setraw(slave); name = os.ttyname(slave)
    state = {'config': False}
    def ack(cmd, data=b''): body = bytes([cmd, 1, 0, 0]) + data; return b'\xFD\xFC\xFB\xFA' + len(body).to_bytes(2, 'little') + body + b'\x04\x03\x02\x01'
    def reader():
        buf = b''
        while True:
            buf += os.read(master, 256)
            while b'\xFD\xFC\xFB\xFA' in buf and b'\x04\x03\x02\x01' in buf:
                i = buf.index(b'\xFD\xFC\xFB\xFA'); j = buf.index(b'\x04\x03\x02\x01', i) + 4
                f = buf[i:j]; buf = buf[j:]; cmd = f[6]
                if cmd == 0xFF: state['config'] = True; os.write(master, ack(cmd, b'\x01\x00\x40\x00'))
                elif cmd == 0xA0: os.write(master, ack(cmd, bytes([0,1,0x07,0x01,0x16,0x15,0x09,0x22])))
                elif cmd == 0xFE: state['config'] = False; os.write(master, ack(cmd))
                else: os.write(master, ack(cmd))
    def writer():
        t0 = time.time()
        while True:
            if not state['config']:
                t = time.time() - t0
                f = b'\xAA\xFF\x03\x00' + sm(int(800*math.sin(t))) + sm(2500) + sm(-12) + b'\x68\x01' + b'\x00'*16 + b'\x55\xCC'
                os.write(master, f)
            time.sleep(0.1)
    threading.Thread(target=reader, daemon=True).start(); threading.Thread(target=writer, daemon=True).start()
    return name
