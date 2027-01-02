#!/usr/bin/env python3
"""Run on the VM test host, with no host installation or workflow changes.

Contract: --candidate-dir contains source/ (the exact git checkout) and manifest.json;
--fixtures-dir contains manifest.json and the signed baseline dependency archives.
Each manifest has files {relative_path: sha256}, urls {original_url: relative_path},
and packages [relative_path]. Candidate additionally has database, core_package,
adapter_package, package_source_sha and script_url. Database and all package .sig files must
be in files. URLs are fixture transport only: undeclared downloads fail, and real
pacman still requires signatures. The source checkout is independently bound by
--source-sha. The image directory contains the official build 518 base.qcow2,
vmlinuz, initrd, cmdline and SHA256SUMS. Optional --route is a smoke selection;
its successful result is INCOMPLETE, never a passing four-route release check.

Publication identity additionally supplies scottland_tag, release_id, payloads
(channel -> archive rows), manifest_file and signature_receipt_file. The latter
two paths must be in files; their observed hashes become the transfer identity.

result.json records exact input digests, per-route evidence and overall status.
Exit 0 means all four routes passed; 1 failed; 2 incomplete. Guest defaults are
the public image's omarchy account. Consent automation is visible and guest-only.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import tarfile
import tempfile
import time
import uuid

BASE_SHA = "5875bf5ec03e3e5b87f2d2b57364c4b562382f9f95f52297d32ee80a96b63c3f"
ROUTES = ("readme", "script", "github", "plugin")
RECEIPT_ROUTES = dict(zip(ROUTES, ('readme', 'one_line_installer', 'github_pacman_u', 'add_plugin')))
HERE = Path(__file__).resolve().parent


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args, **kw):
    return subprocess.run(args, check=True, **kw)


def manifest(root):
    data = json.loads((root / "manifest.json").read_text())
    for name, expected in data["files"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or digest(path) != expected:
            raise ValueError(f"input digest mismatch: {name}")
    for name in [*data["packages"], *data["urls"].values()]:
        if name not in data["files"]:
            raise ValueError(f"unbound input: {name}")
    for name in data["packages"]:
        if name + ".sig" not in data["files"]:
            raise ValueError(f"missing detached signature: {name}")
    return data


def overall(routes):
    if any(row["status"] == "fail" for row in routes):
        return "fail"
    if {row["route"] for row in routes} != set(ROUTES):
        return "incomplete"
    return "pass" if all(row["status"] == "pass" for row in routes) else "fail"


def receipt(report, out):
    cm = report.get('inputs', {}).get('candidate', {})
    routes = {}
    for row in report['routes']:
        evidence = {'path': row['route'] + '.log', 'sha256': row.get('log_sha256')}
        routes[RECEIPT_ROUTES[row['route']]] = {
            'result': row['status'], 'install_evidence': evidence,
            'desktop_evidence': {'path': row['route'] + '-desktop.json', 'sha256': row.get('desktop_evidence_sha256')},
            'installed_packages': row.get('installed_packages', []),
            'loaded_core_sha256': row.get('mapped_plugin_sha256'),
            'adapter_version': row.get('adapter_version'),
            'fresh_overlay': row['fresh_overlay'], 'error': row.get('error')}
    observed = next((r for r in report['routes'] if r.get('omarchy_version')), {})
    bound = bool(cm.get('payloads') and cm.get('scottland_tag') and cm.get('release_id'))
    if 'gooarchy-signed-repo' in cm.get('payloads', {}):
        bound = bound and bool(cm.get('manifest_file') and cm.get('signature_receipt_file'))
    return {'schema': 'scottland.omarchy-install.v1', 'status': report['status'] if bound else 'incomplete',
            'publication_identity_bound': bound,
            'candidate': {'scottland_commit': cm.get('package_source_sha'),
                          'installer_commit': report['source_sha'],
                          'scottland_tag': cm.get('scottland_tag'), 'release_id': cm.get('release_id'),
                          'package_source_sha': cm.get('package_source_sha')},
            'vm': {'architecture': 'x86_64', 'image_sha256': BASE_SHA,
                   'omarchy_version': observed.get('omarchy_version'),
                   'wayfire_version': observed.get('wayfire_version')},
            'payloads': cm.get('payloads', {}),
            'routes': routes, 'run_evidence': {'path': 'result.json', 'sha256': digest(out / 'result.json')}}


class Guest:
    def __init__(self, image, state):
        self.image, self.state = image, state
        self.process = None

    def ssh(self, command, **kw):
        # -F /dev/null skips the host's system ssh_config, which a user
        # namespace (bwrap --unshare-user) shows with an owner ssh rejects.
        return run(["ssh", "-F", "/dev/null", "-i", str(self.state / "key"), "-p", str(self.port),
                    "-oBatchMode=yes", "-oStrictHostKeyChecking=no",
                    "-oUserKnownHostsFile=/dev/null", "-oLogLevel=ERROR",
                    "-oConnectTimeout=2", "omarchy@127.0.0.1", command], **kw)

    def __enter__(self):
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.state / "key")])
        import base64
        public = (self.state / "key.pub").read_text().strip()
        credential = base64.b64encode(("d /home/omarchy/.ssh 0700 omarchy omarchy -\n"
                     f"f+ /home/omarchy/.ssh/authorized_keys 0600 omarchy omarchy - {public}\n").encode()).decode()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b",
             str(self.image / "base.qcow2"), str(self.state / "overlay.qcow2")])
        self.log = open(self.state / "qemu.log", "wb")
        self.process = subprocess.Popen([
            "qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-machine", "q35",
            "-smp", "4", "-m", "4G", "-uuid", str(uuid.uuid4()),
            "-kernel", str(self.image / "vmlinuz"), "-initrd", str(self.image / "initrd"),
            # Mirror the boot console to a file so a guest that never reaches
            # SSH still leaves evidence of how far it booted.
            "-append", (self.image / "cmdline").read_text().strip() + " console=tty0 console=ttyS0,115200",
            "-serial", f"file:{self.state}/serial.log",
            "-drive", f"file={self.state}/overlay.qcow2,format=qcow2,if=virtio",
            "-smbios", f"type=11,value=io.systemd.credential.binary:tmpfiles.extra={credential}",
            "-device", "virtio-vga", "-device", "virtio-rng-pci", "-display", "none",
            "-netdev", f"user,id=n0,restrict=on,hostfwd=tcp:127.0.0.1:{self.port}-:22",
            "-device", "virtio-net-pci,netdev=n0"], stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 180
        last = b""
        try:
            while time.monotonic() < deadline:
                try:
                    self.ssh("true", stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                    return self
                except subprocess.CalledProcessError as error:
                    last = error.stderr or b""
                    if self.process.poll() is not None:
                        break
                    time.sleep(.5)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        self.__exit__(None, None, None)
        detail = last.decode(errors="replace").strip().splitlines()[-1:] or ["no ssh output"]
        raise RuntimeError("guest did not reach SSH: " + detail[0])

    def __exit__(self, *_):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if hasattr(self, "log"):
            self.log.close()


def payload(candidate, fixtures, output, source_sha):
    """Make a shallow, self-contained git fixture retaining the real commit ID."""
    source = output / "source"
    run(["git", "init", "-q", str(source)])
    run(["git", "-C", str(source), "fetch", "-q", "--depth=1",
         (candidate / "source").as_uri(), source_sha])
    run(["git", "-C", str(source), "checkout", "-q", "--detach", "FETCH_HEAD"])
    for label, root in [("candidate", candidate), ("fixtures", fixtures)]:
        data = manifest(root)
        for name in data["files"]:
            target = output / label / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, target)
        shutil.copyfile(root / "manifest.json", output / label / "manifest.json")
    shutil.copyfile(HERE / "omarchy-vm-guest.py", output / "guest.py")
    return output


def execute(args):
    candidate, fixtures, image = map(lambda p: Path(p).resolve(),
                                    [args.candidate_dir, args.fixtures_dir, args.image_dir])
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = {"schema": 1, "status": "fail", "source_sha": args.source_sha, "routes": [],
              "harness": {"controller_sha256": digest(Path(__file__)),
                          "guest_sha256": digest(HERE / 'omarchy-vm-guest.py')}}
    try:
        cm, fm = manifest(candidate), manifest(fixtures)
        for field, hash_field in [('manifest_file', 'manifest_sha256'),
                                  ('signature_receipt_file', 'signature_receipt_sha256')]:
            if field in cm:
                if cm[field] not in cm['files']:
                    raise ValueError('unbound transfer identity file: ' + field)
                cm[hash_field] = digest(candidate / cm[field])
        signed_payload = cm.get('payloads', {}).get('gooarchy-signed-repo')
        if signed_payload is not None:
            signed_payload['manifest_sha256'] = cm.get('manifest_sha256')
            signed_payload['signature_receipt_sha256'] = cm.get('signature_receipt_sha256')
        actual = subprocess.check_output(["git", "-C", str(candidate / "source"), "rev-parse", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(["git", "-C", str(candidate / "source"), "status", "--porcelain", "--untracked-files=all"], text=True)
        if actual != args.source_sha or dirty:
            raise ValueError("candidate checkout is not the exact clean source SHA")
        for key in ("database", "core_package", "adapter_package"):
            if cm[key] not in cm["files"]:
                raise ValueError(f"unbound candidate {key}")
        if cm["database"] + ".sig" not in cm["files"]:
            raise ValueError("candidate database must have a detached signature")
        # A publisher's declared channel identities must refer to bytes actually
        # staged here; channel equivalence is never inferred from version strings.
        for channel, rows in cm.get('payloads', {}).items():
            if channel == 'gooarchy-signed-repo':
                rows = rows['archives']
            for row in rows:
                signature = row.get('signature_sha256')
                if row['archive_sha256'] not in cm['files'].values() or (
                    signature is not None and signature not in cm['files'].values()
                ) or (channel == 'gooarchy-signed-repo' and signature is None):
                    raise ValueError('unbound channel archive/signature: ' + channel)
        if any(cm[key] not in cm['packages'] for key in ('core_package', 'adapter_package')):
            raise ValueError('candidate package list must contain the core and adapter inputs')
        script = cm['urls'][cm['script_url']]
        if cm['files'][script] != digest(candidate / 'source/omarchy/install/stock-4.5.sh'):
            raise ValueError('script URL does not resolve to the exact checkout installer')
        report["inputs"] = {"candidate": cm, "fixtures": fm,
                            "base_sha256": digest(image / "base.qcow2"),
                            "boot": {n: digest(image / n) for n in ("vmlinuz", "initrd", "cmdline")}}
        if report["inputs"]["base_sha256"] != BASE_SHA:
            raise ValueError("base image does not match official stable build 518")
        run(["sha256sum", "-c", "SHA256SUMS"], cwd=image, stdout=subprocess.DEVNULL)
        with tempfile.TemporaryDirectory(prefix="scottland-release-") as temp:
            root = Path(temp)
            staged = payload(candidate, fixtures, root / "payload", args.source_sha)
            archive = root / "payload.tar"
            with tarfile.open(archive, "w") as tar:
                tar.add(staged, arcname="release")
            for route in args.route or ROUTES:
                row = {"route": route, "status": "fail", "fresh_overlay": True}
                report["routes"].append(row)
                state = root / route
                state.mkdir()
                try:
                    with Guest(image, state) as guest:
                        with open(archive, "rb") as stream:
                            guest.ssh("tar -xf - -C /home/omarchy", stdin=stream, stdout=subprocess.DEVNULL)
                        with open(out / f"{route}.log", "wb") as log:
                            result = guest.ssh(f"python3 /home/omarchy/release/guest.py {shlex.quote(route)}",
                                               stdout=log, stderr=subprocess.STDOUT, timeout=600)
                        row["exit_code"] = result.returncode
                        raw = guest.ssh("cat /home/omarchy/release/result.json", capture_output=True).stdout
                        evidence = json.loads(raw)
                        row.update(evidence)
                        for name in ('terminal.transcript', f'{route}.transcript', 'terminal-invocations.jsonl',
                                     'downloads.jsonl', 'pacman.jsonl'):
                            audit = guest.ssh(f'if test -f /home/omarchy/release/{name}; then cat /home/omarchy/release/{name}; fi', capture_output=True).stdout
                            if audit:
                                target = out / f'{route}-{name}'
                                target.write_bytes(audit)
                                row[name + '_sha256'] = digest(target)
                        shot = guest.ssh('if test -f /home/omarchy/release/desktop.png; then cat /home/omarchy/release/desktop.png; fi',
                                         capture_output=True).stdout
                        if shot:
                            (out / f"{route}.png").write_bytes(shot)
                            row["screenshot_sha256"] = digest(out / f"{route}.png")
                            desktop = {key: row.get(key) for key in ('desktop', 'mapped_plugin_sha256',
                                       'mapped_plugin_paths', 'wayfire_pid', 'screenshot_sha256', 'rendered_capture')}
                            path = out / f'{route}-desktop.json'
                            path.write_text(json.dumps(desktop, indent=2) + '\n')
                            row['desktop_evidence_sha256'] = digest(path)
                        if evidence["status"] != "pass":
                            raise RuntimeError(evidence.get("error", "guest route failed"))
                        if not shot or evidence.get('rendered_capture', {}).get('capture_sha256') != row['screenshot_sha256']:
                            raise RuntimeError('final screenshot lacks matching rendered proof pixels')
                        row["status"] = "pass"
                except Exception as error:
                    row.update(status="fail", error=str(error))
                finally:
                    for name in ("qemu", "serial"):
                        if (state / f"{name}.log").exists():
                            shutil.copyfile(state / f"{name}.log", out / f"{route}-{name}.log")
                    row["log_sha256"] = digest(out / f"{route}.log") if (out / f"{route}.log").exists() else None
        report["base_unchanged"] = digest(image / "base.qcow2") == BASE_SHA
        report["status"] = overall(report["routes"]) if report["base_unchanged"] else "fail"
    except Exception as error:
        report["error"] = str(error)
    finally:
        (out / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        (out / 'receipt.json').write_text(json.dumps(receipt(report, out), indent=2) + '\n')
    return {"pass": 0, "fail": 1, "incomplete": 2}[report["status"]]


def main():
    def terminate(_signum, _frame):
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, terminate)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate-dir", "source-sha", "fixtures-dir", "image-dir", "output-dir"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--route", action="append", choices=ROUTES)
    args = parser.parse_args()
    # This lock is local to the test host, never on a shared workspace.
    with open(Path(tempfile.gettempdir()) / "scottland-omarchy-release-vm.lock", "w") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX)
        return execute(args)


if __name__ == "__main__":
    raise SystemExit(main())
