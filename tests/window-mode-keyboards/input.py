"""Guest-only keyboards. Capture the native event stream alongside injected events."""
import pathlib
import socketserver
import sys
import threading

from evdev import InputDevice, UInput, ecodes as e

path = pathlib.Path(sys.argv[1])
keys = [code for code in e.keys if isinstance(code, int) and e.KEY_ESC <= code < e.BTN_MISC]
devices = [
    UInput({e.EV_KEY: keys, e.EV_REP: []}, name=f"Scottland guest keyboard {index}", vendor=0x1234,
           product=index, bustype=e.BUS_USB)
    for index in (1, 2)
]
readers = [InputDevice(device.device.path) for device in devices]

def watch(index, reader):
    for event in reader.read_loop():
        if event.type == e.EV_KEY:
            print(f"evdev {index} {event.code} {event.value}", flush=True)

for index, reader in enumerate(readers):
    threading.Thread(target=watch, args=(index, reader), daemon=True).start()

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        index, code, value = map(int, self.rfile.readline().split())
        device = devices[index]
        if code < 0:
            readers[index].repeat = (400, 25)
        else:
            device.write(e.EV_KEY, code, value)
            device.syn()
        self.wfile.write(b"ok\n")

with socketserver.UnixStreamServer(path.as_posix(), Handler) as server:
    print("ready", *(reader.path for reader in readers), flush=True)
    server.serve_forever()
