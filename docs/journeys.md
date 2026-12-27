# Running Scottland journeys

Use a fresh checkout on an isolated Linux test machine. Run
`tests/journeys/run setup` during checkout setup to build the Wayfire plugin,
command tools and checkout-local hooks with `make test-hooks`. The headless CI
job does this automatically and then runs `tests/journeys/run clipboard`.
Use the Arch packages listed in that job for the same build and runtime dependencies.

Run `tests/journeys/run --help` to list the journeys. For example,
`tests/journeys/run output-reload` checks the private compositor's behavior
across output power changes and reloads. Its evidence is under the unique
`build/output-power-reload.*` directory printed by the test. The clipboard
suite puts its evidence in `build/clipboard-paste-fallback-evidence` and
requires a fresh evidence path for each run. The window-tint journey keeps
its evidence in `build/item2-tint.*/evidence-*` and window-hints uses
`build/item2-acceptance.*/evidence-*`. Keep separate checkouts per job.

Run `tests/journeys/run sunlight` for the standalone solar rows in the test
manifest. The VM journeys take the native suite's arguments and return its
exit status. Use `tests/journeys/run omarchy-version --help` or
`tests/journeys/run omarchy-release --help` for the required images, packages
and output paths. Supply a fresh disposable output directory for each run;
the version suite replaces that directory. Both suites write `result.json`.
The release suite also writes `receipt.json` and returns 2 for an incomplete
run. Invoke them on a provisioned VM test runner.

On a fleet submission client, put the shared `org-e2e` controller on `PATH`
or set `ORG_E2E_RUNNER` to its path. With the controller available,
`tests/journeys/run setup` prepares the Core, Omarchy and declared component
harnesses through `make test-hooks`. From the checkout root, run
`sh core/org-e2e/run linux` for the staged Core Sunlight journey.

Use `tests/journeys/run stage` to prepare a separate portable Sunlight
submission under `build/` without building Wayfire. Run the command it prints.
The shared runner prints the staged revision in the guest log. The compositor
journeys require the Wayfire test environment.
