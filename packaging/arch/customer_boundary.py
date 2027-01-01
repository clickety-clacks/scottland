"""Inspect customer references in Arch release assets without running package code."""
from __future__ import annotations

from collections import defaultdict
from functools import cache
import gzip
from html.parser import HTMLParser
import hashlib
import io
import ipaddress
import json
from pathlib import Path
import posixpath
import re
import shlex
import socket
import subprocess
import tarfile
from tempfile import TemporaryFile
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

SCHEMA = "scottland.customer-references.v2"
PROJECT = "https://github.com/clickety-clacks/scottland"
RECORD = re.compile(r"\b(?:wi|asg|att|art|dr|s|w)_[0-9a-f]{8}(?:-[0-9a-f-]{27,})?\b", re.I)
URL = re.compile(r"""https?://[^\s<>"'`\])\\]+""")
LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)\)")
CODE = re.compile(r"`([^`\n]+)`")
SKILL = re.compile(r'''\bskill\s*[:=]?\s*[`"']([\w.-]+)[`"']|[`"']([\w.-]+)[`"']\s+skill\b''', re.I)
IDENTITY = re.compile(r"\b(?:ssh|scp|sftp)\s+(?:-[^\s]+\s+)*(?:[\w.-]+@)?([\w.-]+)|"
                      r"\b(?:sudo\s+-u|su)\s+([a-z_][\w.-]*)|"
                      r"\b[\w.-]+\.(?:ts\.net|internal|local)\b")
# SHA-256 digests of lowercase names from the shared release-check inventory.
PRIVATE_MACHINE_NAME_DIGESTS = frozenset({
    "2c8c4f00dee0bb25cb5cda2ef243456e7fa9a11dbb37a24b159d3c35177a0393",
    "34831eccb70007e3ed06bb8ba0e2c80e661c440d09fb6513c96cd1fdeb5c57cc",
    "425f582e5c8a6b5a980f2cfe36b5f057b8052c7ba70ff2c9802c8f5ccf2178af",
    "833dc869548f1c4cf789a9fed733def2aae92697070cb31066b883ea6f91d4aa",
    "8b3d8d8d557b66d3a2524117171e1ad4cb6affb18b29f5ef2196755736d649ef",
    "b6ff9914366deb5d4d4a43d7d44c85ec462977d28600694816168ff707ade897",
    "c0d93ea09e20eb4c5ca5b8f26dead01bd67c5599fadc8ceb44ba7e24d48722fc",
    "c6c2307ac025abfed680cb646bc38ca3c3d6e02662a0f2faa143dcff22268a49",
    "c9bc5884fe86a6255d97633cb65e61d4a73f7eca69206fdfdc692d5bc6c6ec67",
    "d2f447346a412ee95872a46a3e2fa1348d08af52ff6ab3edd4dc48ed30c8660a",
    "e5f3fb38acf855bcada5710aad0bb6ef29e18a4a71e646df138d4e0fa88c66c2",
    "fe05771a3d1c86c1f2849cb099d8f5377f65e461ba999dbacf8337cdd501743e",
})
RELATIVE_FILE = re.compile(r"(?:[\w.-]+/)*[\w.-]+\.(?:md|rst|ini|toml|ya?ml|conf|json|sh|py|lua|qml|service|socket|desktop|so)")
PROC = re.compile(r"/proc/(?:self|thread-self|[0-9]+|%[ds]|\{[^}]+\})/(?:stat|cmdline|comm|environ|cgroup|fd(?:/[0-9]+)?|net(?:/%s)?)$")

PATH = re.compile(
    r"""(?:(?<![\w/:.$}-])(?:~\/|\.{1,2}/|/(?!/))|\$(?:\{(?:HOME|XDG_\w+)(?::-[^}]+)?\}|(?:HOME|XDG_\w+))/)"""
    r"""[\w./@%+*?{}$~:-]+"""
)
LOGIN = re.compile(r"(?:^|[/.\-_])(?:login|sign[_-]?in|oauth2?|sso)(?:$|[/.\-_])", re.I)
FLAG = re.compile(r"(?<![\w-])(?:--[a-zA-Z][\w-]*|-[a-zA-Z]+)(?![\w-])")
COMMAND = re.compile(r"^(?:(?:\$ |sudo\s+|exec\s+)|[A-Z_]+=[^\s]+\s+)*((?:/?[\w.-]+/)*[a-zA-Z][\w.-]*|/[a-zA-Z][\w.-]*)(?=\s|$)(.*)$")
SHELL = {"sh", "bash", "zsh", "fish", "shell", "console"}
BUILTINS = frozenset((
    ":", ".", "alias", "break", "cd", "command", "continue", "declare", "echo", "eval",
    "exec", "exit", "export", "false", "local", "printf", "pwd", "read", "return", "set",
    "shift", "source", "test", "trap", "true", "type", "umask", "unset", "wait",
))
# Arch's base metapackage is part of the supported environment. Its package
# metadata supplies the dependencies, and the public files DB supplies paths.
ARCH = "https://geo.mirror.pkgbuild.com"
FS = "https://uapi-group.org/specifications/specs/linux_file_system_hierarchy/"
SYSTEM_PATHS = {
    "/bin", "/dev", "/dev/null", "/dev/tty", "/etc", "/home", "/lib", "/proc", "/run",
    "/sbin", "/sys", "/tmp", "/usr", "/usr/bin", "/usr/lib", "/usr/local", "/usr/share",
    "/var", "/var/cache", "/var/lib", "/var/log", "/var/tmp",
}
XDG = "https://specifications.freedesktop.org/basedir-spec/latest/"
HOME_ROOTS = {
    "XDG_CACHE_HOME": "~/.cache", "XDG_CONFIG_HOME": "~/.config",
    "XDG_DATA_HOME": "~/.local/share", "XDG_STATE_HOME": "~/.local/state",
    "XDG_RUNTIME_DIR": "$XDG_RUNTIME_DIR", "HOME": "~",
}
TB_TAG = "v0.1.18+8949"
TB_COMMIT = "0172016efcdf098b3ae0760a1cd4ace53e36329a"
TB_SHA = "a005d6ee8b65f5f721981c378e932b5cc402aad21eac238156d0404136ff70c1"


# Public vendor entry points for tools that are distributed outside Arch.
# The name selects a reference to check; entries here do not grant options,
# commands or config paths.
VENDOR_DOCS = {
    "claude": ("https://code.claude.com/docs/en/cli-reference.md",
               "https://code.claude.com/docs/en/settings.md"),
    "codex": ("https://developers.openai.com/codex/cli/reference.md",
              "https://developers.openai.com/codex/hooks.md"),
    "ghostty": ("https://ghostty.org/docs/config",
                "https://ghostty.org/docs/config/reference"),
}
CLAP_SOURCES = {
    "codex": ("https://raw.githubusercontent.com/openai/codex/rust-v0.149.1/codex-rs/cli/src/main.rs",
              "rust-v0.149.1"),
}
SHELL_EXPANSION = re.compile(r"""'[^']*'|\\.|\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)""")
NEGATED_PATH = re.compile(
    r"""\b(?:never\s+(?:reads?|writes?|uses?|opens?)(?:\s+or\s+(?:reads?|writes?|uses?|opens?))?"""
    r"""|not\s+(?:an?\s+)?(?:fixed|hard-coded))\s*[`"']?$""", re.I
)


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def public_address(url: str) -> None:
    parsed = urlsplit(url)
    host = parsed.hostname
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise ValueError("expected an anonymous HTTP(S) URL")
    if LOGIN.search(parsed.path) or LOGIN.search(host):
        raise ValueError("authentication URL")
    if ("." not in host and ":" not in host) or host.endswith((".local", ".internal", ".localhost", ".ts.net")):
        raise ValueError("non-public host")
    addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    if any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
        raise ValueError("non-public address")


class PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_address(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@cache
def fetch(url: str) -> bytes:
    public_address(url)
    opener = build_opener(ProxyHandler({}), PublicRedirect())
    with opener.open(Request(url, headers={"User-Agent": "Scottland-release-reference-check"}), timeout=30) as response:
        return response.read()


def normalize(path: str) -> str:
    return posixpath.normpath("/" + path.lstrip("/")).lstrip("/")


def installed_path(value: str) -> str:
    value = re.sub(r"\$\{(HOME|XDG_\w+)(?::-[^}]+)?\}|\$(HOME|XDG_\w+)",
                   lambda m: HOME_ROOTS.get(m[1] or m[2], m[0]), value)
    return value.rstrip(".,:;/")


class Anchors(HTMLParser):
    def __init__(self, document: str):
        super().__init__()
        self.ids = set()
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id" or (tag == "a" and key == "name"):
                self.ids.add(value)


def markdown_anchors(content: str) -> set[str]:
    headings = defaultdict(int)
    anchors = Anchors(content).ids
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", content, re.M):
        slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
        index = headings[slug]
        headings[slug] += 1
        anchors.add(slug if not index else f"{slug}-{index}")
    return anchors


def text_bytes(data: bytes) -> str:
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        if b"\0" not in data:
            return data.decode("utf-8-sig")
    except UnicodeError:
        pass
    return ""


def usage_text(text: str) -> str:
    return "\n".join(re.findall(
        r"(?im)usage(?: failed)?:.*(?:\n[ \t]+[^\n]*)*|"
        r"(?m:^[ \t]*[\w.-]+\.add_(?:argument|parser)\([^\n]+)", text))


def native_command_help(name: str, strings: str) -> tuple[set[str], str]:
    # A single usage error can describe just one subcommand. Read the command
    # tables under the program's own usage header for the advertised set.
    # Linkers can put the header immediately after another printable literal.
    heading = r"(?:[a-z][\w /-]* )?commands:[ \t]*\n"
    row = r"[ \t]+\S[^\n]*(?:\n|$)"
    blocks = re.findall(
        r"(?im)usage:[ \t]+" + re.escape(name) + r"(?=[ \t]|\n)[^\n]*\n"
        r"((?:[ \t]*\n|" + row + r"|" + heading + r")*)", strings)
    choices = set()
    tables = []
    for block in blocks:
        for table in re.findall(r"(?im)^" + heading + r"((?:" + row + r")+)", block):
            tables.append(table)
            indent = re.match(r"[ \t]+", table)[0]
            for names in re.findall(r"(?m)^" + indent + r"([a-z][\w-]*(?: / [a-z][\w-]*)*)\b", table):
                choices.update(names.split(" / "))
    return choices, "\n".join(tables)


class Package:
    def __init__(self, path: Path):
        self.filename = path.name
        self.texts = {}
        self.covered_paths = {}
        self.files = set()
        self.links = {}
        self.programs = {}
        self.native = {}
        with path.open("rb") as stream:
            self.sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        # Read members in a fresh anonymous file. Reading tar members directly
        # keeps absolute symlinks and the caller's filesystem out of resolution.
        with TemporaryFile() as raw:
            subprocess.run(["zstd", "-dc", "--", str(path)], stdout=raw, stderr=subprocess.PIPE, text=True, check=True)
            raw.seek(0)
            with tarfile.open(fileobj=raw) as archive:
                for member in archive:
                    name = normalize(member.name)
                    if member.issym() or member.islnk():
                        target = member.linkname
                        if member.issym() and not target.startswith("/"):
                            target = posixpath.join(posixpath.dirname(name), target)
                        self.links[name] = normalize(target)
                    elif member.isdir():
                        self.files.add(name)
                    elif member.isfile():
                        self.files.add(name)
                        data = archive.extractfile(member).read()
                        file_sha256 = digest_bytes(data)
                        if data.startswith(b"\x1f\x8b"):
                            data = gzip.decompress(data)
                        content = text_bytes(data)
                        if content and name not in {".BUILDINFO", ".MTREE"}:
                            self.texts[name] = content
                            self.covered_paths[name] = file_sha256
                        if member.mode & 0o111:
                            # Native CLI help is embedded in printable strings
                            # in the delivered executable, and can be read offline.
                            if data.startswith(b"\x7fELF"):
                                runs = [part.decode("ascii") for part in re.findall(rb"[ -~\t\n]{4,}", data)]
                                strings = "\n".join(runs)
                                filenames = {part for part in runs if re.fullmatch(r"[\w.+@-]+", part)}
                                self.native[name] = (strings, filenames)
                                self.covered_paths[name] = file_sha256
                                content = usage_text(strings)
                                if content:
                                    self.texts[name + " (embedded help)"] = content
                            self.programs[name] = content
        metadata = defaultdict(list)
        for line in self.texts[".PKGINFO"].splitlines():
            key, _, value = line.partition(" = ")
            metadata[key].append(value)
        self.name, = metadata["pkgname"]
        self.version, = metadata["pkgver"]
        self.project = next(iter(metadata["url"]), "").removesuffix(".git")
        # Package-manager metadata is resolution input. The displayed project
        # URL is the only customer reference from the metadata.
        if self.project:
            self.texts[".PKGINFO"] = "\n".join(
                line if line.startswith("url = ") else "" for line in self.texts[".PKGINFO"].splitlines()
            )
        else:
            del self.texts[".PKGINFO"]
            del self.covered_paths[".PKGINFO"]
        self.wayfire = next((value.split("=", 1)[1] for value in metadata["depend"]
                             if value.startswith("wayfire=")), "")
        # The install hook activates the delivered base tool set, with no
        # customer checkout required.
        base = "usr/lib/scottland/tools/base/"
        if f"/{base}scottland-source adopt" in self.texts.get(".INSTALL", ""):
            for member in sorted(self.programs):
                if member.startswith(base):
                    name = member.removeprefix(base)
                    self.links[f"usr/lib/scottland/tools/current/bin/{name}"] = member
                    self.links.setdefault(f"usr/bin/{name}", member)
        self.dependencies = set()
        for key in ("depend", "optdepend"):
            for dependency in metadata[key]:
                self.dependencies.add(re.split(r"[<>=:]|\s", dependency, maxsplit=1)[0])
        self.skills = set()
        for name, content in self.texts.items():
            if posixpath.basename(name) == "SKILL.md":
                self.skills.add(posixpath.basename(posixpath.dirname(name)))
                front = re.match(r"---\s*\n(.*?)\n---", content, re.S)
                declared = re.search(r"^name:\s*([\w.-]+)", front[1], re.M) if front else None
                if declared:
                    self.skills.add(declared[1])


@cache
def arch_index():
    packages = {}
    providers = {}
    evidence = {}
    for repository in ("core", "extra"):
        url = f"{ARCH}/{repository}/os/x86_64/{repository}.files"
        data = fetch(url)
        evidence[url] = digest_bytes(data)
        entries = defaultdict(dict)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in archive:
                if member.isfile():
                    directory, filename = member.name.split("/")
                    entries[directory][filename] = archive.extractfile(member).read().decode()
        for entry in entries.values():
            desc = {key: value.splitlines() for key, value in
                    re.findall(r"^%([A-Z]+)%\n(.*?)(?:\n\n|\Z)", entry["desc"], re.M | re.S)}
            name = desc["NAME"][0]
            packages[name] = (desc["VERSION"][0], desc.get("DEPENDS", []), set(entry["files"].splitlines()[1:]))
            for alias in desc.get("PROVIDES", []):
                providers.setdefault(re.split(r"[<>=]", alias)[0], name)
    return packages, providers, evidence


@cache
def arch_inventory(dependencies: frozenset):
    packages, providers, evidence = arch_index()
    remaining = sorted(dependencies | {"base"})
    versions = {}
    paths = {}
    while remaining:
        dependency = remaining.pop()
        name = dependency if dependency in packages else providers.get(dependency)
        if not name or name in versions:
            continue
        version, depends, files = packages[name]
        versions[name] = version
        remaining.extend(re.split(r"[<>=]", item)[0] for item in depends)
        for path in sorted(files):
            paths.setdefault(path.rstrip("/"), name)
    return paths, evidence, versions


@cache
def arch_command_provider(member):
    packages, _, _ = arch_index()
    return next((name for name in sorted(packages) if member in packages[name][2]), None)


def native_path(value, program, strings, filenames, source_paths):
    """Resolve complete path tokens, corroborating merged Rust literals with source."""
    def whole(literal):
        return bool(re.search(r"(?<![\w./+@-])" + re.escape(literal) + r"(?![\w./+@-])", strings))

    for root, marker in (
        ("$XDG_RUNTIME_DIR", "XDG_RUNTIME_DIR"),
        ("~/.local/state", ".local"),
        ("~/.config", "XDG_CONFIG_HOME"),
        ("/etc/xdg", "/etc/xdg"),
    ):
        if not value.startswith(root + "/") or marker not in strings:
            continue
        relative = value.removeprefix(root + "/")
        directory, _, leaf = relative.rpartition("/")

        def full_path(candidate):
            return (
                candidate in filenames
                or ("/" in candidate and whole(candidate))
                or whole(marker + "/" + candidate)
                or (root in {"~/.config", "/etc/xdg"} and whole("$XDG_CONFIG_HOME/" + candidate))
            )

        if leaf.startswith("$"):
            return whole(leaf[1:]) and full_path(directory + "/config")
        if full_path(relative):
            return True
        if directory == posixpath.basename(program) and leaf in filenames:
            return True
        # Rust can merge adjacent literals without a delimiter. A byte
        # substring is only a hint: the tagged source must join the complete
        # same filename and directory before it can resolve that reference.
        return leaf in strings and relative in source_paths()
    return False


def shell_text(lines):
    """Expand literal assignments inside shell examples without running them."""
    variables = {}
    expanded_lines = {}
    shell = False
    for number, line in enumerate(lines):
        marker = re.match(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)", line)
        if marker:
            shell = not shell and marker[2] in SHELL
            variables.clear()
            continue
        if not shell:
            continue
        expanded = SHELL_EXPANSION.sub(lambda match: variables.get(match[1] or match[2], match[0]), line)
        match = re.fullmatch(r"""\s*([A-Za-z_]\w*)=(?:"([^"]+)"|'([^']+)'|([^\s;]+))\s*""", expanded)
        if match:
            key, *values = match.groups()
            value = next(value for value in values if value is not None)
            variables.pop(key, None)
            if "$" not in value and "`" not in value:
                variables[key] = value
            if value.startswith(("https://", "http://")):
                expanded_lines[number] = (expanded, value)
        elif expanded != line:
            expanded_lines[number] = (expanded, None)
    return expanded_lines


@cache
def omarchy_inventory(version: str):
    url = f"https://codeload.github.com/basecamp/omarchy/tar.gz/refs/tags/v{version}"
    raw = fetch(url)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if member.isfile():
                name = member.name.split("/", 1)[1]
                files[name] = text_bytes(archive.extractfile(member).read())
    return files, {url: digest_bytes(raw)}


@cache
def tightbeam_help():
    repo = "clickety-clacks/tightbeam"
    root = f"https://api.github.com/repos/{repo}"
    release_url = f"{root}/releases/tags/{TB_TAG}"
    release = json.loads(fetch(release_url))
    if release.get("draft") or release["tag_name"] != TB_TAG:
        raise ValueError("Tightbeam integration pin must name a published release")
    ref = json.loads(fetch(f"{root}/git/ref/tags/{TB_TAG}"))["object"]
    while ref["type"] == "tag":
        ref = json.loads(fetch(f"{root}/git/tags/{ref['sha']}"))["object"]
    if (ref["type"], ref["sha"]) != ("commit", TB_COMMIT):
        raise ValueError("Tightbeam integration tag differs from the pinned commit")
    url = f"https://raw.githubusercontent.com/{repo}/{TB_COMMIT}/cli/src/args.rs"
    source = fetch(url)
    if digest_bytes(source) != TB_SHA:
        raise ValueError("Tightbeam integration help differs from the pinned digest")
    match = re.search(r'const HELP_TEMPLATE: &str = r#"(.*?)"#;', source.decode(), re.S)
    if not match:
        raise ValueError("cannot read pinned Tightbeam command help")
    return match[1], {url: TB_SHA, release_url: digest_bytes(fetch(release_url))}


def flags(arguments: str):
    # The caller's options end at the literal shell/CLI separator.
    try:
        words = shlex.split(arguments, comments=True)
    except ValueError:
        # Usage examples can open a quoted argument continued on the next line.
        words = arguments.split()
    result = set()
    for word in words:
        if word in {"--", "|", "||", "&&", ";", "#"}:
            break
        option = word.lstrip("[{").split("=", 1)[0].rstrip("]},")
        if FLAG.fullmatch(option):
            result.add(option)
    return result


def permits(option: str, options: set):
    return option in options or (
        not option.startswith("--") and all("-" + letter in options for letter in option[1:])
    )


def shell_segments(snippet: str):
    lexer = shlex.shlex(snippet, posix=True, punctuation_chars="|&;")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        yield snippet
        return
    if not any(token in {"|", "||", "&&", ";", "&"} for token in tokens):
        yield snippet
        return
    segment = []
    for token in [*tokens, ";"]:
        if token in {"|", "||", "&&", ";", "&"}:
            if segment:
                yield shlex.join(segment)
                segment = []
        else:
            segment.append(token)


def code_lines(file: str, content: str):
    """Yield command-shaped text from docs, help messages and launch config."""
    fence = None
    document = file.endswith((".md", ".rst", ".txt")) or " (embedded help)" in file
    continuation = ""
    for number, line in enumerate(content.splitlines(), 1):
        stripped = line.strip()
        marker = re.match(r"^(`{3,}|~{3,})\s*([\w+-]*)", stripped)
        if marker and document:
            fence = None if fence is not None else marker[2]
            continue
        for match in CODE.finditer(line):
            yield number, match[1], "example"
        message = re.search(r'''\b(?:run|invoke|execute)\s+['"]([^'"]+)['"]''', stripped, re.I)
        if message:
            yield number, message[1], "command"
        if fence in SHELL or stripped.startswith("$ "):
            statement = continuation + stripped.removeprefix("$ ")
            try:
                shlex.split(statement, comments=True)
            except ValueError:
                if not continuation:
                    yield number, stripped, "command"
                continuation = statement + "\n"
                continue
            if not continuation:
                yield number, statement, "command"
            continuation = ""
        elif document and (fence == "" or line.startswith("    ")):
            yield number, stripped, "example"
        launch = re.match(r"^(?:Exec(?:Start|Stop|Reload)?|command_[\w-]+)\s*=\s*(.*)", stripped)
        if launch:
            yield number, launch[1].lstrip("-+@:"), "command"
        usage = re.search(r"""\busage:\s*([^"'`]+)""", stripped, re.I)
        if usage and usage[1].split() and " (embedded help)" not in file:
            if usage[1].split()[0] != posixpath.basename(file):
                yield number, usage[1], "usage"


def path_words(line: str):
    line = re.sub(r"""(['"])(\$(?:\{(?:HOME|XDG_\w+)(?::-[^}]+)?\}|(?:HOME|XDG_\w+)))\1(?=/)""", r"\2", URL.sub("", line))
    line = re.sub(r"""<[^<>]+>/[^\s`'"]+""", "", line)
    line = line.replace(r"\-", "-").replace(r"\&", "")
    if re.match(r"\s*(?:export\s+)?PATH=", line):
        line = line.replace(":", " ")
    for match in PATH.finditer(line):
        value = installed_path(match[0])
        # Slash-delimited sed expressions, man macros and slash commands
        # are separate syntaxes. A quoted /name is still a file reference.
        if ("/" in value[1:] or "." in value or value in SYSTEM_PATHS) and not value.startswith("/org/"):
            yield value


class ReferenceCheck:
    def __init__(self, packages: list[Package], tag: str, assets: dict[str, str], get):
        self.packages = packages
        self.assets = assets
        self.tag = tag
        @cache
        def observation(url):
            try:
                return get(url)
            except (OSError, ValueError) as error:
                return error

        def observed(url):
            data = observation(url)
            if isinstance(data, Exception):
                raise data
            return data

        self.get = observed
        self.omarchy_versions = sorted({
            version["tested"].rsplit("-", 1)[0]
            for package in packages if "usr/lib/scottland/compat.json" in package.texts
            for version in json.loads(package.texts["usr/lib/scottland/compat.json"])["supported"]
        })

    def scan(self, package: Package | None, texts: dict[str, str]):
        relevant = self.packages.copy() if package is None else [package]
        dependencies = set()
        for item in relevant:
            dependencies.update(item.dependencies)
            relevant.extend(candidate for candidate in self.packages
                            if candidate.name in item.dependencies and candidate not in relevant)

        files = set().union(*(item.files for item in relevant))
        links = {name: target for item in relevant for name, target in item.links.items()}
        programs = {name: source for item in relevant for name, source in item.programs.items()}
        skills = set().union(*(item.skills for item in relevant))
        # A bare invocation uses the public entry point even if the package
        # also keeps a private implementation with the same basename.
        commands = {}
        command_paths = sorted(programs.keys() | links.keys())
        for directory in ("usr/bin/", "bin/", "usr/lib/scottland/libexec/"):
            for member in command_paths:
                if member.startswith(directory):
                    commands.setdefault(posixpath.basename(member), member)
        native = [(item, file, *evidence) for item in relevant for file, evidence in item.native.items()]
        native_strings = {file: strings for _, file, strings, _ in native}
        sources = {
            name: source for item in relevant for name, source in item.texts.items()
            if name in item.programs or name == ".INSTALL"
        }
        runtime_paths = defaultdict(set)
        search_directories = set()
        runtime_roots = ("~/", "$XDG_RUNTIME_DIR/", "/run/", "/var/lib/", "/var/cache/", "/var/log/")
        for name, source in sources.items():
            variables = {}
            for line in source.splitlines():
                if line.lstrip().startswith(("#", "//")):
                    continue
                for root, suffix in re.findall(
                    r"""os\.environ\.get\(["'](XDG_\w+)["'][^\n]*\)\s*\)*\s*/\s*["']([^"']+)""", line,
                ):
                    if root in HOME_ROOTS:
                        runtime_paths[HOME_ROOTS[root] + "/" + suffix].add(name)
                assignment = re.match(r"\s*(?:local )?([A-Za-z_]\w*)\s*=", line)
                if assignment:
                    variables.pop(assignment[1], None)
                    if assignment[1].endswith("_DIRS"):
                        search_directories.update(value for value in path_words(line)
                                                  if value.startswith("/usr/share/"))
                line = re.sub(r"\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)",
                              lambda match: variables.get(match[1] or match[2], match[0]), line)
                for value in path_words(line):
                    if value.startswith(runtime_roots):
                        runtime_paths[value.rstrip("}")].add(name)
                        if assignment:
                            variables[assignment[1]] = value.rstrip("}")
        report = {
            "files_read": sorted(texts),
            "resolution_context": {
                "bundled_dependencies": {
                    item.filename: {"version": item.version, "sha256": item.sha256}
                    for item in relevant if item is not package
                },
                "dependency_versions": {},
                "public_sources": {},
            },
            "findings": [],
            "resolved": [],
        }
        seen_references = set()
        context = report["resolution_context"]

        def proofs(evidence, tag=None):
            for url, sha256 in evidence.items():
                context["public_sources"][url] = {"sha256": sha256, **({"tag": tag} if tag else {})}

        def public(url, tag=None):
            data = self.get(url)
            proofs({url: digest_bytes(data)}, tag)
            return data

        @cache
        def native_source_paths(owner):
            if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", owner.project):
                return set()
            version = owner.version.rsplit("-", 1)[0]
            tag = "v" + version
            repo = urlsplit(owner.project).path
            url = f"https://codeload.github.com{repo}/tar.gz/refs/tags/{tag}"
            try:
                data = self.get(url)
                with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                    sources = [
                        archive.extractfile(member).read().decode(errors="replace")
                        for member in archive if member.isfile() and member.name.endswith(".rs")
                        and member.name.partition("/")[2].startswith("src/")
                    ]
            except (OSError, ValueError, tarfile.TarError):
                return set()
            proofs({url: digest_bytes(data)}, tag)
            join = r'\.join\(\s*"[^"\n]+"\s*\)'
            return {
                "/".join(re.findall(r'"([^"\n]+)"', chain))
                for source in sources for chain in re.findall(r"(?:" + join + r"\s*)+", source)
            }

        def arch(*additions):
            package_names = dependencies.union(additions)
            for tree in omarchy():
                for file, text in tree.items():
                    if re.fullmatch(r"install/omarchy-(?:base|other|x86_64-only)\.packages", file):
                        package_names.update(line.strip() for line in text.splitlines()
                                             if re.fullmatch(r"[\w.+-]+", line.strip()))
            paths, evidence, versions = arch_inventory(frozenset(package_names))
            proofs(evidence)
            context["dependency_versions"].update(versions)
            return paths

        def omarchy():
            if "omarchy" in dependencies:
                for version in self.omarchy_versions:
                    tree, evidence = omarchy_inventory(version)
                    proofs(evidence, "v" + version)
                    context["dependency_versions"]["omarchy"] = self.omarchy_versions
                    yield tree

        def installed(value):
            name = normalize(value)
            seen = set()
            while name not in seen:
                if name in files or any(member.startswith(name + "/") for member in files):
                    return name
                seen.add(name)
                parts = name.split("/")
                for end in range(len(parts), 0, -1):
                    prefix = "/".join(parts[:end])
                    if prefix in links:
                        name = normalize("/".join([links[prefix], *parts[end:]]))
                        break
                else:
                    return None
            return None

        def path(file, value, implementation=False, line="", optional=False):
            value, _, fragment = value.partition("#")
            value = installed_path(unquote(value))
            if fragment and not value:
                if unquote(fragment) not in markdown_anchors(texts[file]):
                    raise ValueError("fragment is absent from this document")
                return
            if "*" in value:
                value = value.split("*", 1)[0].rsplit("/", 1)[0]
            if not value:
                return
            if value in self.assets and package is None:
                return
            if value.startswith(("/home/", "/root/", "/Users/")):
                raise ValueError("absolute path to a specific user's home")
            if PROC.fullmatch(value) or value in {"/proc/sys/kernel/random/uuid", "/run/user"}:
                public("https://man.archlinux.org/man/proc.5.en" if value.startswith("/proc")
                       else "https://man.archlinux.org/man/pam_systemd.8.en")
                return
            if value in search_directories:
                return
            if value in HOME_ROOTS.values():
                public(XDG)
                return
            if value.startswith("~/"):
                folder = value.split("/", 2)[1]
                vendor = folder.removeprefix(".")
                if folder.startswith(".") and vendor in VENDOR_DOCS:
                    if any(value in public(doc).decode() for doc in reversed(VENDOR_DOCS[vendor])):
                        return
                config = re.fullmatch(r"~/.config/([\w.-]+)/(.+)", value)
                if config and "usr/bin/" + config[1] in arch(config[1]):
                    manual = f"https://man.archlinux.org/man/{config[1]}.1.en.txt"
                    if ("$XDG_CONFIG_HOME/" + "/".join(config.groups())).encode() in public(manual):
                        return
                # A value chosen by the caller resolves through the shipped
                # config reader for that key, if it accepts a home-relative path.
                if setting := re.match(r"\s*([\w.-]+)\s*=", line):
                    reader = re.compile(r"""expanduser\(\w+\.get\(['"]""" +
                                        re.escape(setting[1]) + r"""['"]""")
                    if any(reader.search(source) for source in sources.values()):
                        return
            if any(native_path(value, program, strings, filenames, lambda: native_source_paths(owner))
                   for owner, program, strings, filenames in native):
                return
            if value.startswith(runtime_roots):
                if any(source != file or implementation for source in runtime_paths.get(value, ())):
                    return
                parent, basename = posixpath.split(value)
                if any(re.search(r"""['"](?:[^'"\n]*/)?""" + re.escape(basename) + r"""['"]""", source)
                       and (parent in source or parent in runtime_paths)
                       for source in sources.values()):
                    return
                if any(candidate.startswith(value + "/") for candidate in runtime_paths):
                    return
                if any(candidate.removesuffix("/*") == value for candidate in runtime_paths):
                    return
                if value.startswith("~/.local/share/scottland/dev/") and any(
                    candidate.startswith("~/.local/share/scottland/dev") for candidate in runtime_paths
                ) and installed("/usr/lib/scottland/" + value.removeprefix("~/.local/share/scottland/dev/")):
                    return
            if value.startswith(("/", "~/", "$")):
                if value.startswith(("~/", "$XDG_RUNTIME_DIR/")):
                    for prefix, root, proof in (
                        ("~/.config/systemd/user", "usr/lib/systemd/user", "https://man.archlinux.org/man/systemd.unit.5.en"),
                        ("~/.local/bin", "usr/bin", XDG),
                    ):
                        if value == prefix or value.startswith(prefix + "/") and installed(root + value.removeprefix(prefix)):
                            public(proof)
                            return
                    for tree in omarchy():
                        for prefix, root in (("~/.local/share/omarchy/", ""), ("~/.config/", "config/")):
                            if value.startswith(prefix):
                                name = root + value.removeprefix(prefix)
                                if name in tree or any(p.startswith(name + "/") for p in tree):
                                    return
                elif installed(value):
                    return
                elif value.startswith("/usr/share/omarchy/") or value == "/usr/share/omarchy":
                    name = value.removeprefix("/usr/share/omarchy").lstrip("/")
                    if any(not name or name in tree or any(p.startswith(name + "/") for p in tree)
                           for tree in omarchy()):
                        return
                elif value in SYSTEM_PATHS:
                    public(FS)
                    return
                elif normalize(value) in arch() or (value.startswith("/bin/") and "usr" + value in arch()):
                    return
            elif target := installed(posixpath.join(posixpath.dirname(file), value)) or installed(value):
                if fragment:
                    source = next((item.texts[target] for item in relevant if target in item.texts), "")
                    if unquote(fragment) not in markdown_anchors(source):
                        raise ValueError("fragment is absent from the packaged document")
                return
            elif "/" not in value:
                if re.fullmatch(r"[\w@.:-]+\.(?:service|socket|target|timer|path|scope|slice|mount|automount|swap)", value):
                    # systemd units are named by filename and searched in
                    # unit directories. A companion can provide an optional
                    # unit without being a required dependency.
                    locations = {f"{root}/systemd/{scope}/{value}"
                                 for root in ("usr/lib", "etc") for scope in ("user", "system")}
                    for owner in self.packages:
                        if locations & (owner.files | owner.links.keys()):
                            if owner is not package:
                                context["bundled_dependencies"][owner.filename] = {
                                    "version": owner.version, "sha256": owner.sha256,
                                }
                            return
                folder = posixpath.dirname(file)
                examples = f"{folder}/examples/"
                if any(candidate.startswith(examples) and posixpath.basename(candidate) == value
                       for candidate in files):
                    return
                if any(posixpath.basename(candidate) == value for candidate in runtime_paths):
                    return
            if not value.startswith(("/", "~/", "$")) and package and re.fullmatch(
                r"https://github\.com/[\w.-]+/[\w.-]+", package.project,
            ):
                repo = urlsplit(package.project).path
                version = package.version.rsplit("-", 1)[0]
                tag = "v" + version
                try:
                    release = json.loads(public(f"https://api.github.com/repos{repo}/releases/tags/{tag}", tag))
                except (OSError, ValueError):
                    release = {}
                for asset in release.get("assets", ()):
                    if not asset["name"].endswith((".tar.gz", ".tgz", ".tar.xz")):
                        continue
                    data = public(asset["browser_download_url"], tag)
                    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                        if any(value in {member, member.partition("/")[2]} for member in archive.getnames()):
                            return
            if optional:
                return "path explicitly described as unused"
            raise ValueError("path is absent from the package and its public runtime")

        def command(file, executable, arguments, *, usage=False):
            name = posixpath.basename(executable)
            if name == "make":
                targets = [word for word in arguments.split() if re.fullmatch(r"[a-zA-Z][\w.-]*", word)]
                recipes = "\n".join(item.texts.get("Makefile", "") for item in relevant)
                if not recipes or any(not re.search(r"^" + re.escape(target) + r"\s*:", recipes, re.M)
                                      for target in targets):
                    raise ValueError("make target is absent from the packaged Makefile")
            if name in BUILTINS and not executable.startswith("/"):
                if flags(arguments):
                    manual = "https://man.archlinux.org/man/bash.1.en.txt"
                    check_flags(name, arguments, self.get(manual).decode())
                    public(manual)
                return
            member = None
            if "/" in executable:
                path(file, executable)
                member = installed(executable) or installed(posixpath.join(posixpath.dirname(file), executable))
            else:
                sibling = posixpath.join(posixpath.dirname(file), name)
                if usage and package is not None and sibling in package.programs:
                    member = sibling
                elif name in commands:
                    member = installed(commands[name])
            if name == "scottland" and (tool := re.match(r"\s+([a-z][\w-]*)(.*)", arguments)):
                routed = "scottland-" + tool[1]
                if routed in commands:
                    command(file, routed, tool[2])
                    return
            if name in commands or member in programs:
                if member not in programs:
                    raise ValueError("packaged command target does not resolve")
                script = programs[member]
                surface = usage_text(script)
                # Executable scripts may parse options directly instead of
                # exposing a help entry. Ignore options passed to other tools.
                surface += "\n" + "\n".join(re.findall(
                    r"""(?:^\s*[-\w|]+\)|["']--?[\w-]+["']\s*(?::|,|\)|\]|in\b)|"""
                    r"""\b(?:command|cmd|args?\[0\])\s*==\s*["'][\w-]+["'])""", script, re.M))
                forward = re.search(r'exec "\$(\w+)" "\$@" -- "\$0"', script)
                if forward:
                    candidates = re.search(r"\bfor " + forward[1] + r" in ([^;\n]+)", script)
                    if candidates:
                        for candidate in shlex.split(candidates[1]):
                            if candidate.startswith("/"):
                                surface += programs.get(normalize(candidate), "")
                sub = re.match(r"\s+([a-z][\w-]*)\b", arguments)
                subcommands = set(re.findall(
                    r"""\b(?:command|cmd|args?\[0\])\s*==\s*["']([\w-]+)["']|"""
                    r"""\.add_parser\(["']([\w-]+)["']""", script))
                choices = {option for pair in subcommands for option in pair if option}
                if script.lstrip().startswith("#!"):
                    choices.update(re.findall(r"(?:^|[ \t])" + re.escape(name) +
                                              r" +([a-z][\w-]*)\b", surface, re.M))
                if member in native_strings:
                    native_choices, native_help = native_command_help(posixpath.basename(member), native_strings[member])
                    choices.update(native_choices)
                    surface += "\n" + native_help
                if sub and choices and sub[1] not in choices:
                    raise ValueError(f"subcommand {sub[1]} is absent from packaged command dispatch")
                check_flags(name, arguments, surface)
                return
            if name == "tightbeam":
                surface, evidence = tightbeam_help()
                proofs(evidence, TB_TAG)
                entries = re.findall(r"^  (\S[^\n]*)(\n(?:[^\n]*\n)*?)(?=^  \S|\Z)", surface, re.M)
                words = arguments.split()
                if words and not words[0].startswith("-"):
                    for header, help_text in entries:
                        literal = re.match(r"[a-z][\w-]*(?: [a-z][\w-]*)*", header)
                        if literal and words[:len(literal[0].split())] == literal[0].split():
                            check_flags(name, arguments, header + help_text)
                            return
                    raise ValueError("command is absent from the pinned public Tightbeam help")
                check_flags(name, arguments, surface)
                return
            if name == "wayfire" and (version := next((item.wayfire for item in relevant if item.wayfire), "")):
                proof = f"https://raw.githubusercontent.com/WayfireWM/wayfire/v{version}/src/main.cpp"
                check_flags(name, arguments, public(proof, "v" + version).decode())
                context["dependency_versions"]["wayfire"] = version
                return
            for tree in omarchy():
                words = arguments.split()
                member = "bin/" + name
                for count in range(len(words), 0, -1):
                    candidate = member + "-" + "-".join(words[:count])
                    if candidate in tree:
                        check_flags(name, arguments, tree[candidate])
                        return
                if name != "omarchy" and member in tree:
                    check_flags(name, arguments, tree[member])
                    return
            if name in VENDOR_DOCS and not executable.startswith("/"):
                documents = VENDOR_DOCS[name]
                help_text = public(documents[0]).decode()
                words = arguments.split()
                if words and not words[0].startswith("-"):
                    if not re.search(r"\b" + re.escape(name + " " + words[0]) + r"\b", help_text):
                        raise ValueError("command is absent from the public CLI reference")
                options = set(FLAG.findall(help_text))
                requested = flags(arguments)
                if "--version" in requested - options and name in CLAP_SOURCES:
                    source, version = CLAP_SOURCES[name]
                    launcher = public(source, version).decode()
                    if re.search(r"#\[(?:clap|command)\([^]]*\bversion\s*[,)]", launcher, re.S):
                        options.add("--version")
                # The usage guide can establish that all config keys are
                # CLI options. Require the key's anchor in that reference.
                if requested - options and "valid CLI flag" in help_text:
                    settings = Anchors(public(documents[1]).decode()).ids
                    options.update("--" + item for item in settings if item)
                check_flags(name, arguments, " ".join(sorted(options)))
                return
            binary = normalize(executable) if executable.startswith("/") else "usr/bin/" + name
            provider = arch().get(binary)
            if not provider and not executable.startswith("/"):
                provider = arch_command_provider(binary)
                if provider:
                    arch(provider)
            if provider:
                if flags(arguments):
                    section = 8 if name == "pacman" else 1
                    manual_name = "bash" if name == "sh" else name
                    words = arguments.split()
                    if words and re.fullmatch(r"[a-z][\w-]*", words[0]):
                        try:
                            manual = public(f"https://man.archlinux.org/man/{manual_name}-{words[0]}.{section}.en.txt")
                        except OSError:
                            manual = None
                        if manual is not None:
                            check_flags(name, arguments, manual.decode())
                            return
                    manual = public(f"https://man.archlinux.org/man/{manual_name}.{section}.en.txt")
                    check_flags(name, arguments, manual.decode())
                return
            if not executable.startswith("/") and not flags(arguments):
                for dependency in sorted(dependencies - context["dependency_versions"].keys()):
                    if not re.fullmatch(r"[\w.+-]+", dependency):
                        continue
                    recipe = f"https://aur.archlinux.org/cgit/aur.git/plain/PKGBUILD?h={dependency}"
                    try:
                        code = self.get(recipe).decode()
                    except (OSError, UnicodeError):
                        continue
                    installed_binary = r"""\$\{?pkgdir\}?/usr/bin/""" + re.escape(name) + r"""(?=['"\s]|$)"""
                    if re.search(installed_binary, re.sub(r"^\s*#.*$", "", code, flags=re.M)):
                        version = re.search(r"^pkgver=([\w.+-]+)\npkgrel=([\w.+-]+)", code, re.M)
                        if version:
                            context["dependency_versions"][dependency] = "-".join(version.groups())
                            public(recipe)
                            return
            raise ValueError("command is absent from the package and its public runtime")

        def url(value):
            if "${" in value or re.search(r"\$[A-Za-z_]", value):
                raise ValueError("public URL depends on an unexpanded template")
            without_fragment, _, fragment = value.partition("#")
            if self.tag and without_fragment.startswith(f"{PROJECT}/releases/download/{self.tag}/"):
                if unquote(without_fragment.rsplit("/", 1)[-1]) in self.assets:
                    return
            public(without_fragment)
            if fragment and urlsplit(value).hostname == "github.com":
                # GitHub blob/README section links carry real anchors.
                document = self.get(without_fragment).decode(errors="replace")
                anchors = Anchors(document).ids
                if not {unquote(fragment), "user-content-" + unquote(fragment)} & anchors:
                    raise ValueError("fragment is absent from the public page")

        def check(reference, line, file, resolve):
            key = (file, line, reference)
            # A Markdown link can expose both a path and a label at the
            # same location. Keep one result for the same outcome.
            row = {"file": file, "line": line, "reference": reference}
            try:
                explanation = resolve()
            except (OSError, ValueError) as error:
                row["reason"] = str(error)
                key += (row["reason"],)
                section = "findings"
            else:
                if explanation:
                    row["reason"] = explanation
                section = "resolved"
            if key not in seen_references:
                seen_references.add(key)
                report[section].append(row)

        def unknown(reason):
            raise ValueError(reason)

        for file, content in sorted(texts.items()):
            lines = content.splitlines()
            expansions = shell_text(lines)
            in_doctype = False
            for number, line in enumerate(lines, 1):
                declaration = in_doctype or line.lstrip().startswith("<!DOCTYPE")
                in_doctype = declaration and ">" not in line
                matches = list(RECORD.finditer(line))
                for match in matches:
                    check(match[0], number, file, lambda: unknown("internal record identifier"))
                for token in re.findall(r"\b[A-Za-z]+\b", line):
                    if digest_bytes(token.lower().encode()) in PRIVATE_MACHINE_NAME_DIGESTS:
                        check(token, number, file, lambda: unknown("internal machine name in customer text"))
                url_line, assigned_url = expansions.get(number - 1, (line, None))
                for match in URL.finditer(url_line):
                    value = match[0].rstrip(".,;:")
                    if assigned_url and any(assigned_url + "/" in expanded for expanded, _ in expansions.values()):
                        continue
                    if declaration or re.search(
                        r'(?:xmlns(?::[\w-]+)?|xsi:schemaLocation)=["\']$', line[:match.start()]
                    ):
                        continue
                    if value.endswith("?") and re.match(r"""['"]\s*\+""", line[match.end():]):
                        continue  # Incomplete request expression, rather than a navigable URL.
                    assigned = re.match(r"^([a-zA-Z_]\w*)=$", line[:match.start()].strip())
                    catalog = re.match(r"""\w+=\(\n((?:[ \t]+['"][^\n]+\n)+)\)""", "\n".join(lines[number:])) if assigned else None
                    if assigned and catalog and f'${assigned[1]}/$' in content:
                        children = re.findall(r"""['"]([\w.-]+) ([0-9a-f]{64})['"]""", catalog[1])
                        for child, sha256 in children:
                            destination = value + "/" + child
                            def pinned():
                                if digest_bytes(public(destination)) != sha256:
                                    raise ValueError("public source differs from the packaged checksum")
                            check(destination, number, file, pinned)
                        if children:
                            continue
                    check(value, number, file, lambda: url(value))
                for match in SKILL.finditer(line):
                    name = match[1] or match[2]

                    def skill():
                        if name in skills:
                            return
                        for tree in omarchy():
                            if any(member.endswith(f"/{name}/SKILL.md") for member in tree):
                                return
                        raise ValueError("skill is absent from the unpacked packages and declared Omarchy release")

                    check(name, number, file, skill)
                without_urls = URL.sub("", line)
                for match in IDENTITY.finditer(without_urls if " (embedded help)" not in file else ""):
                    target = match[1] or match[2] or match[0]
                    if match[1] and not without_urls[:match.start()].rstrip().endswith(("`", "'", '"', "$")) and (
                        "@" not in match[0] and "." not in target
                    ):
                        continue
                    if target in {"root", "nobody"} or target.startswith("-"):
                        continue
                    check(match[0], number, file,
                          lambda: unknown("specific user or machine in customer instructions"))
                for match in LINK.finditer(line):
                    value = match[1]
                    if not value.startswith(("http://", "https://")):
                        check(value, number, file, lambda: path(file, value))
                # Code contains runtime construction and syntax tokens. For
                # files run by an interpreter, check paths in human-facing
                # comments, messages, usage, and literal absolute locations.
                values = set(path_words(line))
                if " (embedded help)" in file:
                    values = {value for value in values if re.search(r"\s" + re.escape(value), line)}
                source = file in sources or file.endswith((".py", ".lua", ".qml", ".sh"))
                comment = line.lstrip().startswith(("#", "//", "/*"))
                if not source and " (embedded help)" not in file:
                    link_labels = set(re.findall(r"\[(`[^`]+`)\]\(", line))
                    values.update(match[1] for match in CODE.finditer(line)
                                  if match[0] not in link_labels
                                  and RELATIVE_FILE.fullmatch(match[1]))
                if source and not (comment or re.search(r"\b(?:echo|printf|print|throw|error|warn|usage)\b", line)):
                    values = {value for value in values if value.startswith(("/home/", "/root/", "/Users/"))}
                for value in sorted(values):
                    if value.endswith(("/{sys.argv", "/$")):
                        continue  # Interpolated process ID in shell/Python snippets.
                    mentions = tuple(re.finditer(re.escape(value), line))
                    optional = bool(mentions) and all(NEGATED_PATH.search(line[:match.start()]) for match in mentions)
                    check(value, number, file,
                          lambda: path(file, value, implementation=source and not comment, line=line, optional=optional))
            if file == ".PKGINFO":
                continue
            fragments = [
                (number, segment, kind)
                for number, snippet, kind in code_lines(file, content)
                for segment in ((snippet,) if kind == "example" else shell_segments(snippet))
            ]
            for number, snippet, kind in fragments:
                explicit = kind != "example"
                match = COMMAND.match(snippet.strip())
                if not match:
                    continue
                executable, arguments = match.groups()
                name = posixpath.basename(executable)
                if name == "scottland-exec":
                    nested = re.search(r"(?:^|\s)--\s+(.+)$", arguments)
                    if nested and re.match(r"(?:[a-z][\w.-]*|/[\w./-]+)(?:\s|$)", nested[1]):
                        fragments.append((number, nested[1], "command"))
                if not explicit and name not in commands and name not in {"tightbeam", "make"} and not (
                    arguments.lstrip().startswith("-") or (name.startswith(("scottland-", "omarchy-")) and
                    not posixpath.basename(file).startswith(name))
                ):
                    continue
                if arguments.startswith((".", "/", "://", "=")) or re.match(r"^\s*\(", arguments) or (
                    not explicit and not arguments and name in skills
                ):
                    continue
                if "/" in executable and not executable.startswith("/"):
                    check(executable, number, file, lambda: command(file, executable, arguments))
                else:
                    check((executable + arguments).rstrip(), number, file,
                          lambda: command(file, executable, arguments, usage=kind == "usage"))
        report["findings"].sort(key=lambda row: (row["file"], row["line"], row["reference"], row["reason"]))
        report["status"] = "fail" if report["findings"] else "pass"
        return report


def check_flags(name: str, arguments: str, surface: str) -> None:
    options = set(FLAG.findall(surface))
    for option in sorted(flags(arguments)):
        if not permits(option, options):
            raise ValueError(f"flag {option} is absent from command help for {name}")


def inspect(archives: list[Path], body: str, *, tag="", source_commit="", assets=None, get=None) -> dict:
    packages = [Package(path) for path in sorted(archives)]
    check = ReferenceCheck(packages, tag, assets or {}, get or fetch)
    receipts = {}
    for package in packages:
        expected = check.assets.get(package.filename)
        if expected is not None and expected != package.sha256:
            raise ValueError(f"Check A archive differs from verified bytes: {package.filename}")
        receipts[package.sha256] = {
            "filename": package.filename,
            "package": package.name,
            "version": package.version,
            "archive_sha256": package.sha256,
            "covered_paths": package.covered_paths,
            **check.scan(package, package.texts),
        }
    release = check.scan(None, {"release body": body})
    reports = [*receipts.values(), release]
    return {
        "schema": SCHEMA, "tag": tag, "source_commit": source_commit,
        "checker": {
            "repository": PROJECT,
            "file": "packaging/arch/customer_boundary.py",
            "commit": subprocess.check_output(["git", "-C", str(Path(__file__).resolve().parent),
                                               "rev-parse", "HEAD"], text=True).strip(),
            "sha256": digest_bytes(Path(__file__).read_bytes()),
        },
        "status": "fail" if any(row["status"] == "fail" for row in reports) else "pass",
        "archives": receipts,
        "release_body": {"sha256": digest_bytes(body.encode()), "reusable": False, **release},
    }


def write_receipt(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
