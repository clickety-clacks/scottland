#!/usr/bin/env python3
"""Drive the attention helper over its IPC socket, including out-of-order snapshots."""
import json
import os
from pathlib import Path
import shlex
import socket
import struct
import subprocess
import tempfile

HELPER = Path(__file__).resolve().parents[1] / 'core/libexec/scottland-attention-sources'


def send(stream, message):
    data = json.dumps(message).encode()
    stream.sendall(struct.pack('<I', len(data)) + data)


def receive(stream):
    with stream.makefile('rb', buffering=0) as reader:
        def exact(size):
            data = bytearray()
            while len(data) < size:
                chunk = reader.read(size - len(data))
                assert chunk, 'helper disconnected'
                data.extend(chunk)
            return data

        size, = struct.unpack('<I', exact(4))
        return json.loads(exact(size))


def window(view, pid, marked=False):
    return {'id': view, 'pid': pid, 'attention': ['fixture'] if marked else []}


def snapshot(session, version, *windows):
    return {'session': session, 'version': version, 'windows': windows}


def journey(directory):
    listing = directory / 'listing'
    receipt = directory / 'answers'
    listing.write_text('[{"window": 200, "tag": "first"}]')
    config = directory / 'scottland/attention.d'
    config.mkdir(parents=True)
    # The answered program records its input and changes what the next poll lists.
    callback = directory / 'answered.py'
    callback.write_text(
        'import sys\nfrom pathlib import Path\n'
        'with Path(sys.argv[1]).open("a") as log: print(sys.argv[3], file=log)\n'
        'Path(sys.argv[2]).write_text(\'[{"window": 300, "tag": "next"}]\')\n'
    )
    answered = shlex.join(['python3', str(callback), str(receipt), str(listing), '{tag}'])
    (config / 'fixture.ini').write_text(
        f'[source]\nlist = {shlex.join(["cat", str(listing)])}\nformat = pid\n'
        f'interval = 0.5\nanswered = {answered}\n'
    )
    address = str(directory / 'socket')
    env = dict(os.environ, WAYFIRE_SOCKET=address, XDG_CONFIG_HOME=str(directory),
               XDG_STATE_HOME=str(directory / "state"), SCOTTLAND_HOOKS=str(directory),
               SCOTTLAND_SESSION_DIR=str(directory))
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(address)
        server.listen()
        server.settimeout(10)
        proc = subprocess.Popen([HELPER], env=env)
        try:
            actions, _ = server.accept()
            with actions:
                events, _ = server.accept()
                with events:
                    actions.settimeout(10)
                    events.settimeout(10)
                    assert receive(events)['method'] == 'scottland/subscribe'
                    send(events, dict(snapshot('one', 8, window(11, 200)), result='ok'))

                    def expect_mark(view):
                        request = receive(actions)
                        assert request == {'method': 'scottland/attention', 'data': {
                            'source': 'fixture', 'attention': True, 'window': view}}, request

                    expect_mark(11)
                    send(actions, snapshot('one', 9, window(11, 200, True)))
                    # Neither a stale clear nor a malformed newer clear answers this entry.
                    for update in [snapshot('one', 8, window(11, 200)),
                                   snapshot('one', 10, window(11, 200), {'id': 99}),
                                   snapshot('two', 1, window(11, 999), window(22, 200),
                                            window(33, 300))]:
                        send(events, dict(update, event='scottland-attention#'))
                    # Session two reused id 11. PID 200 now belongs to id 22.
                    expect_mark(22)
                    assert not receipt.exists()
                    send(actions, dict(snapshot('two', 1, window(11, 999), window(22, 200),
                                                window(33, 300)), in_front=True))
                    expect_mark(33)
                    assert receipt.read_text().splitlines() == ['first']
                    send(actions, snapshot('two', 2, window(33, 300, True)))
                    send(events, dict(snapshot('two', 3, window(33, 300)),
                                      event='scottland-attention#'))
                    expect_mark(33)
                    assert receipt.read_text().splitlines() == ['first', 'next']
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        journey(Path(tmp))
    print('PASS  snapshot ordering, session identity, PID retargeting and answered callbacks')
