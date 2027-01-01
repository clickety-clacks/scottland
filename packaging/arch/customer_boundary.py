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

SCHEMA = "scottland.customer-references.v1"
PROJECT = "https://github.com/clickety-clacks/scottland"
RECORD = re.compile(r"\b(?:wi|asg|att|art|dr|s|w)_[0-9a-f]{8}(?:-[0-9a-f-]{27,})?\b", re.I)
URL = re.compile(r"""https?://[^\s<>"'`\])\\]+""")
LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)\)")
CODE = re.compile(r"`([^`\n]+)`")
SKILL = re.compile(r'''\bskill\s*[:=]?\s*[`"']([\w.-]+)[`"']|[`"']([\w.-]+)[`"']\s+skill\b''', re.I)
IDENTITY = re.compile(r"\b(?:ssh|scp|sftp)\s+(?:-[^\s]+\s+)*(?:[\w.-]+@)?([\w.-]+)|"
                      r"\b(?:sudo\s+-u|su)\s+([a-z_][\w.-]*)|"
                      r"\b[\w.-]+\.(?:ts\.net|internal|local)\b")
RELATIVE_FILE = re.compile(r"(?:[\w.-]+/)*[\w.-]+\.(?:md|rst|ini|toml|ya?ml|conf|json|sh|py|lua|qml|service|socket|desktop|so)")
PROC = re.compile(r"/proc/(?:self|thread-self|[0-9]+|%[ds]|\{[^}]+\})/(?:stat|cmdline|comm|environ|cgroup|fd(?:/[0-9]+)?|net(?:/%s)?)$")

PATH = re.compile(
    r"""(?:(?<![\w/:.$}-])(?:~\/|\.{1,2}/|/(?!/))|\$(?:\{(?:HOME|XDG_\w+)(?::-[^}]+)?\}|(?:HOME|XDG_\w+))/)"""
    r"""[\w./@%+*?{}$~:-]+"""
)
LOGIN = re.compile(r"(?:^|[/.\-_])(?:login|sign[_-]?in|oauth2?|sso)(?:$|[/.\-_])", re.I)
FLAG = re.compile(r"(?<![\w-])(?:--[a-zA-Z][\w-]*|-[a-zA-Z]+)(?![\w-])")
COMMAND = re.compile(r"^(?:(?:\$ |sudo\s+|exec\s+)|[A-Z_]+=[^\s]+\s+)*((?:/[\w.-]+)*/?[a-zA-Z][\w.-]*)(?=\s|$)(.*)$")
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
# Same public help pin used by surf-ace's customer reference checker.
TB_TAG = "v0.1.18+8949"
TB_COMMIT = "0172016efcdf098b3ae0760a1cd4ace53e36329a"
TB_SHA = "a005d6ee8b65f5f721981c378e932b5cc402aad21eac238156d0404136ff70c1"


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
        r"(?im)^.*\busage(?: failed)?:.*(?:\n[ \t]+[^\n]*)*|"
        r"(?m:^[ \t]*[\w.-]+\.add_(?:argument|parser)\([^\n]+)", text))


class Package:
    def __init__(self, path: Path):
        self.filename = path.name
        self.texts = {}
        self.files = set()
        self.links = {}
        self.programs = {}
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
                        if data.startswith(b"\x1f\x8b"):
                            data = gzip.decompress(data)
                        content = text_bytes(data)
                        if content:
                            self.texts[name] = content
                        if member.mode & 0o111:
                            # Native CLI help is embedded in printable strings
                            # in the delivered executable, and can be read offline.
                            if not content:
                                strings = "\n".join(
                                    part.decode("ascii") for part in re.findall(rb"[ -~\t\n]{4,}", data)
                                )
                                content = usage_text(strings)
                                if content:
                                    self.texts[name + " (embedded help)"] = content
                            self.programs[name] = content
        metadata = defaultdict(list)
        for line in self.texts[".PKGINFO"].splitlines():
            key, _, value = line.partition(" = ")
            metadata[key].append(value)
        self.name, = metadata["pkgname"]
        self.version = metadata["pkgver"][0].rsplit("-", 1)[0]
        url = next(iter(metadata["url"]), "") or (PROJECT if self.name.startswith("scottland") else "")
        self.repository = url.removesuffix(".git") if re.fullmatch(
            r"https://github\.com/[\w.-]+/[\w.-]+", url
        ) else ""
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
            packages[name] = (desc.get("DEPENDS", []), set(entry["files"].splitlines()[1:]))
            for alias in desc.get("PROVIDES", []):
                providers.setdefault(re.split(r"[<>=]", alias)[0], name)
    return packages, providers, evidence


@cache
def arch_inventory(dependencies: frozenset):
    packages, providers, evidence = arch_index()
    remaining = sorted(dependencies | {"base"})
    visited = set()
    paths = {}
    while remaining:
        dependency = remaining.pop()
        name = dependency if dependency in packages else providers.get(dependency)
        if not name or name in visited:
            continue
        visited.add(name)
        depends, files = packages[name]
        remaining.extend(re.split(r"[<>=]", item)[0] for item in depends)
        for path in sorted(files):
            paths.setdefault(path.rstrip("/"), name)
    return paths, evidence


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
            yield number, match[1], False
        message = re.search(r'''\b(?:run|invoke|execute)\s+['"]([^'"]+)['"]''', stripped, re.I)
        if message:
            yield number, message[1], True
        if fence in SHELL or stripped.startswith("$ "):
            statement = continuation + stripped.removeprefix("$ ")
            try:
                shlex.split(statement, comments=True)
            except ValueError:
                if not continuation:
                    yield number, stripped, True
                continuation = statement + "\n"
                continue
            if not continuation:
                yield number, statement, True
            continuation = ""
        elif document and (fence == "" or line.startswith("    ")):
            yield number, stripped, False
        launch = re.match(r"^(?:Exec(?:Start|Stop|Reload)?|command_[\w-]+)\s*=\s*(.*)", stripped)
        if launch:
            yield number, launch[1].lstrip("-+@:"), True
        usage = re.search(r"""\busage:\s*([^"'`]+)""", stripped, re.I)
        if usage and usage[1].split() and " (embedded help)" not in file:
            if usage[1].split()[0] != posixpath.basename(file):
                yield number, usage[1], True


def path_words(line: str):
    line = URL.sub("", line).replace(r"\-", "-").replace(r"\&", "")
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
        commands = {
            posixpath.basename(name): name for name in sorted(programs.keys() | links.keys())
            if name.startswith(("usr/bin/", "bin/", "usr/lib/scottland/libexec/"))
        }
        sources = {
            name: source for item in relevant for name, source in item.texts.items()
            if name in item.programs or name == ".INSTALL"
        }
        runtime_paths = defaultdict(set)
        runtime_roots = ("~/", "$XDG_RUNTIME_DIR/", "/run/", "/var/lib/", "/var/cache/", "/var/log/")
        for name, source in sources.items():
            variables = {}
            for line in source.splitlines():
                if line.lstrip().startswith(("#", "//")):
                    continue
                assignment = re.match(r"\s*(?:local )?([A-Za-z_]\w*)=", line)
                if assignment:
                    variables.pop(assignment[1], None)
                line = re.sub(r"\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)",
                              lambda match: variables.get(match[1] or match[2], match[0]), line)
                for value in path_words(line):
                    if value.startswith(runtime_roots):
                        runtime_paths[value.rstrip("}")].add(name)
                        if assignment:
                            variables[assignment[1]] = value.rstrip("}")
        report = {
            "files_read": sorted(texts),
            "package_dependencies": {item.filename: item.sha256 for item in relevant if item is not package},
            "public_evidence": {},
            "findings": [],
            "resolved": [],
        }
        seen_references = set()

        def public(url):
            if url not in report["public_evidence"]:
                report["public_evidence"][url] = digest_bytes(self.get(url))

        def arch():
            paths, evidence = arch_inventory(frozenset(dependencies))
            report["public_evidence"].update(evidence)
            return paths

        def omarchy():
            if "omarchy" in dependencies:
                for version in self.omarchy_versions:
                    tree, evidence = omarchy_inventory(version)
                    report["public_evidence"].update(evidence)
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

        def path(file, value, implementation=False):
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
                    if value in HOME_ROOTS.values():
                        public(XDG)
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
            elif not value.startswith("../"):
                repo = package.repository if package else PROJECT
                ref = self.tag if repo == PROJECT else f"v{package.version}"
                if repo and ref:
                    public_url = f"{repo}/blob/{ref}/{value.removeprefix('./')}"
                    url(public_url + ("#" + fragment if fragment else ""))
                    return
            raise ValueError("path is absent from the package and its public runtime")

        def command(executable, arguments):
            name = posixpath.basename(executable)
            if name in BUILTINS and not executable.startswith("/"):
                if flags(arguments):
                    manual = "https://man.archlinux.org/man/bash.1.en.txt"
                    check_flags(name, arguments, self.get(manual).decode())
                    public(manual)
                return
            member = installed(executable) if executable.startswith("/") else installed(commands[name]) if name in commands else None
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
                if name == "scottland-reload" and 'exec "$exe" "$@" -- "$0"' in script:
                    surface += programs.get("usr/lib/scottland/libexec/scottland-exec", "")
                sub = re.match(r"\s+([a-z][\w-]*)\b", arguments)
                subcommands = set(re.findall(
                    r"""\b(?:command|cmd|args?\[0\])\s*==\s*["']([\w-]+)["']|"""
                    r"""\.add_parser\(["']([\w-]+)["']""", script))
                choices = {option for pair in subcommands for option in pair if option}
                if sub and choices and sub[1] not in choices:
                    raise ValueError(f"subcommand {sub[1]} is absent from packaged command dispatch")
                check_flags(name, arguments, surface)
                return
            if name == "tightbeam":
                surface, evidence = tightbeam_help()
                report["public_evidence"].update(evidence)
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
                check_flags(name, arguments, self.get(proof).decode())
                public(proof)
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
            if "usr/bin/" + name in arch() or (executable.startswith("/") and normalize(executable) in arch()):
                if flags(arguments):
                    section = 8 if name == "pacman" else 1
                    manual_name = "bash" if name == "sh" else name
                    manual = f"https://man.archlinux.org/man/{manual_name}.{section}.en.txt"
                    check_flags(name, arguments, self.get(manual).decode())
                    public(manual)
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
                resolve()
            except (OSError, ValueError) as error:
                row["reason"] = str(error)
                key += (row["reason"],)
                section = "findings"
            else:
                section = "resolved"
            if key not in seen_references:
                seen_references.add(key)
                report[section].append(row)

        def unknown(reason):
            raise ValueError(reason)

        for file, content in sorted(texts.items()):
            for number, line in enumerate(content.splitlines(), 1):
                matches = list(RECORD.finditer(line))
                for match in matches:
                    check(match[0], number, file, lambda: unknown("internal record identifier"))
                for match in URL.finditer(line):
                    value = match[0].rstrip(".,;:")
                    if not re.search(r'(?:xmlns(?::[\w-]+)?|xsi:schemaLocation)=["\']$', line[:match.start()]):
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
                for match in IDENTITY.finditer(without_urls):
                    target = match[1] or match[2] or match[0]
                    if match[1] and not without_urls[:match.start()].rstrip().endswith(("`", "'", '"', "$")) and (
                        "@" not in match[0] and "." not in target
                    ):
                        continue
                    if target in {"root", "nobody"} or target.startswith("-"):
                        continue
                    check(match[0], number, file,
                          lambda: unknown("specific user or machine in customer instructions"))
                if file == ".MTREE":
                    continue
                for match in LINK.finditer(line):
                    value = match[1]
                    if not value.startswith(("http://", "https://")):
                        check(value, number, file, lambda: path(file, value))
                # Code contains runtime construction and syntax tokens. For
                # files run by an interpreter, check paths in human-facing
                # comments, messages, usage, and literal absolute locations.
                values = set(path_words(line))
                source = file in sources or file.endswith((".py", ".lua", ".qml", ".sh"))
                comment = line.lstrip().startswith(("#", "//", "/*"))
                if not source and " (embedded help)" not in file:
                    link_labels = set(re.findall(r"\[(`[^`]+`)\]\(", line))
                    values.update(match[1] for match in CODE.finditer(line)
                                  if match[0] not in link_labels and "/" in match[1]
                                  and RELATIVE_FILE.fullmatch(match[1]))
                if source and not (comment or re.search(r"\b(?:echo|printf|print|throw|error|warn|usage)\b", line)):
                    values = {value for value in values if value.startswith(("/home/", "/root/", "/Users/"))}
                for value in sorted(values):
                    if value.endswith(("/{sys.argv", "/$")):
                        continue  # Interpolated process ID in shell/Python snippets.
                    check(value, number, file, lambda: path(file, value, implementation=source and not comment))
            if file.startswith((".BUILDINFO", ".MTREE", ".PKGINFO")):
                continue
            fragments = [
                (number, segment, explicit)
                for number, snippet, explicit in code_lines(file, content)
                for segment in (shell_segments(snippet) if explicit else (snippet,))
            ]
            for number, snippet, explicit in fragments:
                match = COMMAND.match(snippet.strip())
                if not match:
                    continue
                executable, arguments = match.groups()
                name = posixpath.basename(executable)
                if name == "scottland-exec":
                    nested = re.search(r"(?:^|\s)--\s+(.+)$", arguments)
                    if nested and re.match(r"(?:[a-z][\w.-]*|/[\w./-]+)(?:\s|$)", nested[1]):
                        fragments.append((number, nested[1], True))
                if not explicit and name not in commands and name != "tightbeam" and not (
                    arguments.lstrip().startswith("-") or (name.startswith(("scottland-", "omarchy-")) and
                    not posixpath.basename(file).startswith(name))
                ):
                    continue
                if arguments.startswith((".", "/", "://", "=")) or re.match(r"^\s*\(", arguments) or (
                    not explicit and not arguments and name in skills
                ):
                    continue
                if executable.startswith("/"):
                    check(executable, number, file, lambda: path(file, executable))
                check((executable + arguments).rstrip(), number, file, lambda: command(executable, arguments))
        report["findings"].sort(key=lambda row: (row["file"], row["line"], row["reference"], row["reason"]))
        report["status"] = "fail" if report["findings"] else "pass"
        return report


def check_flags(name: str, arguments: str, surface: str) -> None:
    options = set(FLAG.findall(surface))
    for option in sorted(flags(arguments)):
        if not permits(option, options):
            raise ValueError(f"flag {option} is absent from command help for {name}")


def inspect(archives: list[Path], body: str, *, tag="", assets=None, get=None) -> dict:
    packages = [Package(path) for path in sorted(archives)]
    check = ReferenceCheck(packages, tag, assets or {}, get or fetch)
    receipts = {}
    for package in packages:
        expected = check.assets.get(package.filename)
        if expected is not None and expected != package.sha256:
            raise ValueError(f"Check A archive differs from verified bytes: {package.filename}")
        receipts[package.sha256] = {
            "archive": package.filename,
            "package": package.name,
            **check.scan(package, package.texts),
        }
    release = check.scan(None, {"release body": body})
    reports = [*receipts.values(), release]
    return {
        "schema": SCHEMA, "tag": tag,
        "status": "fail" if any(row["status"] == "fail" for row in reports) else "pass",
        "archives": receipts,
        "release_body": {"sha256": digest_bytes(body.encode()), **release},
    }


def write_receipt(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
