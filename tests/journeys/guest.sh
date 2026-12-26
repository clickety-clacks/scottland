#!/bin/sh
# The standard Linux guest runs the portable Sunlight suites.
set -eu
cd "$ORG_E2E_WORK"
tar -xzf "$ORG_E2E_INPUTS/source.tar.gz"
cd scottland
printf 'Revision: %s\nCommand: tests/journeys/run sunlight\n' "$(cat "$ORG_E2E_INPUTS/revision")"
exec tests/journeys/run sunlight
