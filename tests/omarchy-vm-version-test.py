#!/usr/bin/env python3
"""Test Scottland with one Omarchy release or release candidate in a stock Omarchy virtual machine.

usage: tests/omarchy-vm-version-test.py clean|upgrade VERSION [options]

  clean     install Scottland on Omarchy VERSION, switch desktops both ways, reboot, log out
  upgrade   run the released Scottland on the previous Omarchy series, omarchy update to VERSION from
            inside it, switch, reboot, switch again

  VERSION          for example 4.6.1 or 4.7.0-rc1; it must be what Omarchy's stable or rc channel offers now
  --from SERIES    upgrade: the Omarchy series to start from (default: the one before VERSION's)
  --packages DIR   Scottland packages to test. Needed when the released Scottland does not list VERSION's
                   series: build them from a checkout whose omarchy/compat.json does.
                   Default: the released packages from the signed repository.
  --images DIR     where the Omarchy images are kept (default ~/.cache/scottland-omarchy-images; about 5 GB
                   each, downloaded when missing)
  --output DIR     log, screenshots and result.json (default build/omarchy-vm-version/PATH-VERSION)

Run it on an isolated x86_64 test host with KVM, qemu, ssh and curl, never on a machine in use. It needs
4 GB of memory, 15 GB of disk and network access. Switches use real key presses in Omarchy's menu. The
machine is a throwaway copy of the image. Exit status: 0 passed, 1 failed.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
# Omarchy's own published images (https://nightly.omarchy.org/stable/latest.json names the newest).
# Keep the series in omarchy/compat.json, and add each new stable release here.
IMAGES = {
    "4.5": ("https://nightly.omarchy.org/stable/4.5.0/518", "omarchy-4.5.0.qcow2",
            "5875bf5ec03e3e5b87f2d2b57364c4b562382f9f95f52297d32ee80a96b63c3f"),
    "4.6": ("https://nightly.omarchy.org/stable/4.6.3/554", "omarchy-4.6.3.qcow2",
            "77aa820d09ee8538bcd3e1c71c5db80ab9f9e8d3c5ada9aa2e82676305cbe5d7"),
}
KEY = "F56B5368815D6C607C41265A69FCC98C28CD08EC"
KEY_URL = ("https://raw.githubusercontent.com/clickety-clacks/gooarchy/"
           "85d94e7d426fe96b169a217805511080f6ad7b4b/packaging/keys/gooarchy.asc")
# Runs a command as a terminal in the live desktop session would.
IN_SESSION = r"""
pid=$(pgrep -u "$USER" -n -x quickshell || pgrep -u "$USER" -n -x Hyprland) || exit 97
while IFS= read -r -d '' item; do
  case $item in WAYLAND_DISPLAY=*|HYPRLAND_INSTANCE_SIGNATURE=*|XDG_*|WAYFIRE_SOCKET=*|OMARCHY_PATH=*|PATH=*|\
    SCOTTLAND_*|DBUS_SESSION_BUS_ADDRESS=*|LANG=*) export "$item" ;; esac
done <"/proc/$pid/environ"
export TERM=xterm-256color
"""
PROCESS = {"Scottland": "wayfire", "Omarchy": "Hyprland"}


def series(version):
    return tuple(map(int, version.split(".")[:2]))


def fetch_image(name, folder):
    url, disk, checksum = IMAGES[name]
    image = folder / disk.removesuffix(".qcow2")
    if not (image / "verified").exists():
        image.mkdir(parents=True, exist_ok=True)
        print(f"Downloading the Omarchy image {disk}", flush=True)
        for source, target in [(f"{url}/{disk}", "base.qcow2"),
                               *((f"{url}/unpacked/{part}", part) for part in ("vmlinuz", "initrd", "cmdline"))]:
            subprocess.run(["curl", "-fsS", "--retry", "3", "-o", str(image / "download"), source], check=True)
            (image / "download").replace(image / target)  # never write through a link to somebody's image
        with open(image / "base.qcow2", "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                raise RuntimeError(f"{disk} does not match its checksum")
        (image / "verified").touch()
    return image


class Machine:
    def __init__(self, image, state, output, *, tablet=False):
        self.tablet = tablet
        self.image, self.state, self.output, self.shots = image, state, output, 0
        self.kernel, self.initrd = image / "vmlinuz", image / "initrd"
        self.process = None
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(state / "key")], check=True)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2",
                        "-b", str((image / "base.qcow2").resolve()), str(state / "disk.qcow2")], check=True)

    def start(self):
        public = (self.state / "key.pub").read_text().strip()
        credential = base64.b64encode(
            ("d /home/omarchy/.ssh 0700 omarchy omarchy -\n"
             f"f+ /home/omarchy/.ssh/authorized_keys 0600 omarchy omarchy - {public}\n").encode()).decode()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        devices = ["-device", "qemu-xhci,id=test-usb", "-device", "usb-tablet,bus=test-usb.0"] if self.tablet else []
        with open(self.output / "qemu.log", "ab") as log:
            self.process = subprocess.Popen([
                "qemu-system-x86_64", *devices, "-enable-kvm", "-cpu", "host", "-machine", "q35", "-smp", "4", "-m", "4G",
                "-uuid", str(uuid.uuid4()), "-kernel", str(self.kernel), "-initrd", str(self.initrd),
                "-append", (self.image / "cmdline").read_text().strip(),
                "-drive", f"file={self.state}/disk.qcow2,format=qcow2,if=virtio",
                "-smbios", f"type=11,value=io.systemd.credential.binary:tmpfiles.extra={credential}",
                "-device", "virtio-vga", "-device", "virtio-rng-pci", "-display", "none",
                "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{self.port}-:22", "-device", "virtio-net-pci,netdev=n0",
                "-qmp", f"unix:{self.state}/qmp.sock,server,nowait"], stdout=log, stderr=log)
        self.wait("the machine to start", "true", 240)

    def command(self, *rest):
        # -F /dev/null skips the host's system ssh_config, which a user
        # namespace (bwrap --unshare-user) shows with an owner ssh rejects.
        return ["ssh", "-F", "/dev/null", "-i", str(self.state / "key"), "-p", str(self.port), "-oBatchMode=yes",
                "-oStrictHostKeyChecking=no", "-oUserKnownHostsFile=/dev/null", "-oLogLevel=ERROR",
                "-oConnectTimeout=5", "-oServerAliveInterval=15", "omarchy@127.0.0.1", *rest]

    def run(self, script, session=False, check=True, timeout=900):
        """Run a script in the machine, inside its desktop session if asked; returns its output."""
        script = (IN_SESSION if session else "") + script
        result = subprocess.run(self.command("bash -c " + shlex.quote(script)), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                timeout=timeout)
        with open(self.output / "guest.log", "a") as log:
            log.write(f"$ {script.removeprefix(IN_SESSION).strip()}\n{result.stdout}[exit {result.returncode}]\n\n")
        if check and result.returncode:
            raise RuntimeError(f"failed in the machine: {script.removeprefix(IN_SESSION).strip()[:200]}\n"
                               + "\n".join(result.stdout.splitlines()[-15:]))
        return result.stdout.strip()

    def wait(self, what, condition, seconds, session=False):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("the virtual machine stopped")
            probe = (IN_SESSION if session else "") + condition
            try:
                if subprocess.run(self.command("bash -c " + shlex.quote(probe)), stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=30).returncode == 0:
                    return
            except subprocess.TimeoutExpired:
                pass
            time.sleep(1)
        self.shot("stuck")
        raise RuntimeError(f"waited {seconds} seconds for {what}")

    def send(self, files, target):
        names = [part for path in files for part in ("-C", str(Path(path).resolve().parent), Path(path).name)]
        with subprocess.Popen(["tar", "-chf", "-", *names], stdout=subprocess.PIPE) as tar:
            subprocess.run(self.command(f"mkdir -p {target} && tar -xf - -C {target}"), stdin=tar.stdout, check=True)

    def qmp(self, *commands):
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(self.state / "qmp.sock"))
            stream = connection.makefile("rw")
            stream.readline()
            for name, arguments in [("qmp_capabilities", {}), *commands]:
                stream.write(json.dumps({"execute": name, "arguments": arguments}) + "\n")
                stream.flush()
                while "return" not in (reply := json.loads(stream.readline())):
                    if "error" in reply:
                        raise RuntimeError(f"{name}: {reply['error']}")
                time.sleep(.2)

    def keys(self, *names):
        self.qmp(*(("send-key", {"keys": [{"type": "qcode", "data": key} for key in name.split("+")]})
                   for name in names))

    def shot(self, name):
        self.shots += 1
        self.qmp(("screendump", {"filename": str(self.output / f"{self.shots:02}-{name}.png"), "format": "png"}))

    def reboot(self):
        """Power off and start again with the newest installed kernel, as the machine's own boot loader would."""
        kernel = self.run("ls -d /usr/lib/modules/*/vmlinuz | sort -V | tail -1").split("/")[4]
        if kernel != self.run("uname -r"):
            self.run(f"sudo mkinitcpio -k {kernel} -g ~/initrd >/dev/null 2>&1; "
                     f"sudo cp /usr/lib/modules/{kernel}/vmlinuz ~/vmlinuz; sudo chown omarchy ~/vmlinuz ~/initrd")
            for name in ("vmlinuz", "initrd"):
                with open(self.state / name, "wb") as target:
                    subprocess.run(self.command(f"cat {name}"), stdout=target, check=True)
            self.kernel, self.initrd = self.state / "vmlinuz", self.state / "initrd"
        self.run("sudo systemctl poweroff", check=False)
        self.process.wait(timeout=120)
        self.start()

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=30)


class Test:
    def __init__(self, machine, args):
        self.machine, self.args, self.steps = machine, args, []

    def step(self, name, action, *arguments):
        print(f"-- {name}", flush=True)
        self.steps.append({"step": name, "status": "fail"})
        started = time.monotonic()
        detail = action(*arguments)
        self.steps[-1].update(status="pass", seconds=round(time.monotonic() - started))
        if detail:
            self.steps[-1]["detail"] = detail
            print(f"   {detail}", flush=True)

    def boot(self):
        self.machine.start()
        # The published image's documented test password.
        self.machine.run("echo omarchy | sudo -S sh -c 'echo \"omarchy ALL=(ALL) NOPASSWD: ALL\" "
                         ">/etc/sudoers.d/zz-test; chmod 440 /etc/sudoers.d/zz-test'")
        self.in_desktop("Omarchy")
        return self.machine.run("pacman -Q omarchy")

    def in_desktop(self, desktop):
        """The user is signed in to this desktop on the screen, and its shell answers."""
        self.machine.wait(f"{desktop} on the screen", f"""
            session=$(loginctl show-seat seat0 -p ActiveSession --value)
            [[ $(loginctl show-session "$session" -p Name --value) == omarchy ]] && pgrep -u omarchy -x {PROCESS[desktop]}
            """, 150)
        self.machine.wait("the Omarchy shell", "omarchy-shell shell ping", 90, session=True)
        time.sleep(5)
        self.machine.shot(desktop.lower())

    def switch(self, desktop):
        """Omarchy menu > System > Switch Desktop, with the keyboard."""
        machine = self.machine
        for _ in range(3):
            machine.keys("meta_l+esc")
            time.sleep(3)
            machine.keys(*"switch")
            time.sleep(2)
            machine.keys("ret")
            time.sleep(4)
            if machine.run("pgrep -f '[/]switch-dialog'", check=False):
                break
            machine.keys("esc")
        else:
            machine.shot("no-switch-dialog")
            raise RuntimeError("the switch dialog did not open")
        machine.keys("ret")
        self.in_desktop(desktop)

    def reboot(self, desktop):
        self.machine.reboot()
        self.in_desktop(desktop)

    def log_out(self):
        self.machine.run("scottland-omarchy-logout", session=True, check=False)
        self.machine.wait("the login screen", """
            session=$(loginctl show-seat seat0 -p ActiveSession --value)
            ! pgrep -u omarchy -x wayfire && [[ $(loginctl show-session "$session" -p Class --value) == greeter ]]
            """, 90)
        time.sleep(3)
        self.machine.shot("logged-out")

    def use_channel(self):
        if "-rc" in self.args.version:
            self.machine.run("sudo sed -i 's#omarchy.org/stable/#omarchy.org/rc/#' /etc/pacman.conf; "
                             "sudo sed -i 's#stable-mirror#rc-mirror#' /etc/pacman.d/mirrorlist")

    def offer_packages(self):
        """Put the packages under test in a repository ahead of the others."""
        packages = sorted(self.args.packages.glob("*.pkg.tar.zst"))
        self.machine.send(packages, "candidate")
        self.machine.run(r"""set -e
            sudo cp -r ~/candidate /srv/candidate; cd /srv/candidate
            sudo repo-add -q candidate.db.tar.gz *.pkg.tar.zst; sudo chmod -R a+rX .
            sudo sed -i '0,/^\[\(core\|omarchy\)\]/s##[candidate]\nSigLevel = Never\nServer = file:///srv/candidate\n\n[\1]#' /etc/pacman.conf
            sudo pacman -Sy""")
        return ", ".join(package.name for package in packages)

    def install_released(self):
        """The README's steps for this Omarchy version."""
        if self.machine.run("pacman -Q omarchy") == "omarchy 4.5.0-3":
            self.machine.send([ROOT / "omarchy/install/stock-4.5.sh"], ".")
            self.machine.run("set -o pipefail; { echo yes; yes; } | bash ~/stock-4.5.sh", session=True)
        else:
            self.machine.run(f"""set -e
                curl -fsSL -o ~/gooarchy.asc {KEY_URL}
                gpg --batch --show-keys --with-colons ~/gooarchy.asc | grep -q '^fpr:*{KEY}:'
                sudo pacman-key --add ~/gooarchy.asc; sudo pacman-key --lsign-key {KEY}
                printf '\\n[gooarchy]\\nServer = https://gooarchy.com\\nSigLevel = PackageRequired DatabaseOptional\\n' |
                  sudo tee -a /etc/pacman.conf >/dev/null
                sudo pacman -Sy --noconfirm scottland scottland-omarchy gooarchy-flavorings
                scottland-omarchy-setup""", session=True)
        return self.scottland()

    def install_candidate(self):
        self.offer_packages()
        self.machine.run("sudo pacman -S --noconfirm scottland scottland-omarchy && scottland-omarchy-setup", session=True)
        return self.scottland()

    def scottland(self):
        return self.machine.run("pacman -Q scottland-omarchy")

    def update(self):
        self.machine.run("omarchy update -y", session=True, timeout=3600)
        return self.machine.run("pacman -Q omarchy")

    def check_version(self):
        installed = self.machine.run("pacman -Q omarchy").split()[1]
        if installed.rsplit("-", 1)[0].replace("-", "") != self.args.version.replace("-", ""):
            raise RuntimeError(f"Omarchy {self.args.version} was asked for, and its channel gave {installed}")
        return installed

    def supported(self):
        return self.machine.run("scottland-compat", session=True)

    def clean(self):
        self.step("Start stock Omarchy", self.boot)
        if not self.machine.run("pacman -Q omarchy").startswith(f"omarchy {self.args.version}-"):
            self.use_channel()
            self.step("Update Omarchy, without Scottland", self.update)
            self.step("Reboot", self.reboot, "Omarchy")
        self.step("Omarchy is the version asked for", self.check_version)
        self.step("Install Scottland", self.install_candidate if self.args.packages else self.install_released)
        self.step("Scottland supports this version", self.supported)
        self.step("Switch to Scottland", self.switch, "Scottland")
        self.step("Switch to Omarchy", self.switch, "Omarchy")
        self.step("Switch to Scottland again", self.switch, "Scottland")
        self.step("Reboot returns to Scottland", self.reboot, "Scottland")
        self.step("Log out", self.log_out)

    def upgrade(self):
        self.step("Start the previous stock Omarchy", self.boot)
        self.step("Install the released Scottland", self.install_released)
        self.step("Switch to Scottland", self.switch, "Scottland")
        self.use_channel()
        if self.args.packages:
            self.step("Offer the Scottland packages under test", self.offer_packages)
        self.step("omarchy update, from inside Scottland", self.update)
        self.step("Omarchy is the version asked for", self.check_version)
        self.step("Scottland is still installed", self.scottland)
        self.step("Switch to Omarchy before rebooting", self.switch, "Omarchy")
        self.step("Switch to Scottland before rebooting", self.switch, "Scottland")
        self.step("Reboot returns to Scottland", self.reboot, "Scottland")
        self.step("Scottland supports this version", self.supported)
        self.step("Switch to Omarchy", self.switch, "Omarchy")
        self.step("Switch to Scottland again", self.switch, "Scottland")


def main():
    parser = argparse.ArgumentParser(usage=argparse.SUPPRESS, add_help=False)
    parser.add_argument("path", choices=("clean", "upgrade"))
    parser.add_argument("version")
    parser.add_argument("--from", dest="start")
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--images", type=Path, default=Path.home() / ".cache/scottland-omarchy-images")
    parser.add_argument("--output", type=Path)
    if {"-h", "--help"} & set(os.sys.argv[1:]):
        print(__doc__.strip())
        return 0
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+(-rc\d+)?", args.version):
        parser.error("VERSION looks like 4.6.1 or 4.7.0-rc1")
    if args.packages and not list(args.packages.glob("*.pkg.tar.zst")):
        parser.error(f"no packages in {args.packages}")
    wanted = series(args.version)
    start = args.start or max((name for name in IMAGES if series(name) <= wanted and
                               (args.path == "clean" or series(name) < wanted)), key=series, default=None)
    if start not in IMAGES:
        parser.error(f"no Omarchy image to start from; known: {', '.join(IMAGES)}")
    output = args.output or ROOT / "build/omarchy-vm-version" / f"{args.path}-{args.version}"
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir(parents=True)
    output = output.resolve()
    result = {"path": args.path, "omarchy": args.version, "from_image": IMAGES[start][1], "status": "fail",
              "packages": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(args.packages.glob("*.pkg.tar.zst"))} if args.packages else "released"}
    image = fetch_image(start, args.images)
    with tempfile.TemporaryDirectory(prefix="scottland-omarchy-vm-", dir="/var/tmp") as state:
        machine = Machine(image, Path(state), output)
        test = Test(machine, args)
        result["steps"] = test.steps
        try:
            getattr(test, args.path)()
            result["status"] = "pass"
        except (RuntimeError, subprocess.SubprocessError, OSError) as error:
            result["error"] = str(error)
            print(f"FAILED: {error}", flush=True)
            try:
                machine.shot("failed")
                machine.run("journalctl -b --no-pager | tail -400", check=False, timeout=60)
            except (RuntimeError, subprocess.SubprocessError, OSError):
                pass
        finally:
            machine.stop()
            (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['status'].upper()}: {args.path} {args.version}; evidence in {output}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
