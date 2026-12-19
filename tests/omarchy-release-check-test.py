#!/usr/bin/env python3
"""Exercise scheduled release pass/fail decisions without GitHub mutations."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tests/omarchy-release-check.sh"


def exercise(audit_passes, release, existing_issue=False):
    with tempfile.TemporaryDirectory(prefix="scottland-release-check-") as tmp:
        work = Path(tmp)
        (work / "omarchy").mkdir()
        compat = json.dumps({"supported": [{"series": "4.5", "tested": "4.5.0-3"},
                                           {"series": "4.0", "tested": "4.0.6-1"}]})
        (work / "omarchy/compat.json").write_text(compat)
        (work / "packaging/arch").mkdir(parents=True)
        (work / "packaging/arch/PKGBUILD").write_text("pkgver=0.4.5\npkgrel=1\n")
        bin_dir = work / "bin"
        bin_dir.mkdir()
        log = work / "calls"

        def command(name, body):
            path = bin_dir / name
            path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
            path.chmod(0o755)

        command("gh", r'''
printf 'gh %s\n' "$*" >>"$CALLS"
if [[ $1 == api ]]; then printf 'v4.5.0\n%s\n' "$NEW_RELEASE"; exit 0; fi
if [[ $1 == issue && $2 == list ]]; then
  if [[ $ISSUE_EXISTS == 1 ]]; then
    printf '[{"number":42,"title":"Omarchy %s adapter binding audit failed","state":"CLOSED"}]\n' "$NEW_RELEASE"
  else
    printf '[]\n'
  fi
  exit 0
fi
''')
        command("git", r'''
printf 'git %s\n' "$*" >>"$CALLS"
if [[ $1 == clone ]]; then mkdir -p "${@: -1}"; fi
if [[ $1 == -C ]]; then printf '0123456789abcdef0123456789abcdef01234567\n'; fi
''')
        command("docker", '''
printf 'docker %s\n' "$*" >>"$CALLS"
if [[ $AUDIT_STATUS == 1 ]]; then
  printf 'keys\tdescription\tsource\tstatus\tclassification\nSUPER + F\tFind\tOmarchy default\tbroken\tmissing action\n' \
    >"build/omarchy-release-check/$NEW_RELEASE.tsv"
fi
exit "${AUDIT_STATUS:?}"
''')
        env = dict(os.environ, PATH=f"{bin_dir}:/usr/bin:/bin", CALLS=str(log),
                   AUDIT_STATUS="0" if audit_passes else "1",
                   ISSUE_EXISTS="1" if existing_issue else "0",
                   NEW_RELEASE=release,
                   GITHUB_REPOSITORY="example/scottland", GITHUB_SERVER_URL="https://github.com",
                   GITHUB_RUN_ID="12345")
        result = subprocess.run(["bash", str(SCRIPT)], cwd=work, env=env,
                                text=True, capture_output=True, timeout=15)
        calls = log.read_text()
        assert (work / "omarchy/compat.json").read_text() == compat
        assert "pkgrel=1\n" in (work / "packaging/arch/PKGBUILD").read_text()
        assert "gh pr" not in calls and "git push" not in calls, calls
        if audit_passes:
            assert result.returncode == 0, result.stderr
            if release == "v4.5.0":
                assert "No new Omarchy release to audit" in result.stdout
                assert "docker " not in calls, calls
            else:
                assert "Audited 1 newer Omarchy release(s)" in result.stdout
            assert "gh issue" not in calls, calls
        else:
            assert result.returncode == 1, result.stderr
            assert ("gh issue edit 42" if existing_issue else "gh issue create") in calls, calls
            if existing_issue:
                assert "gh issue reopen 42" in calls, calls
                assert "gh issue create" not in calls, calls
            issue = (work / "build/omarchy-release-check/issue.md").read_text()
            assert "compatibility failure" in issue and "SUPER + F: missing action" in issue
            assert "https://github.com/example/scottland/actions/runs/12345" in issue


exercise(True, "v4.5.0")
exercise(True, "v4.5.1")
exercise(True, "v4.6.0")
exercise(False, "v4.6.0")
exercise(False, "v4.6.0", existing_issue=True)
print("new release pass records audit without source writes; failure files one version issue")
