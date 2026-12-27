# Contributing

Follow the README setup and branch from main. For a bug, include Python and
MCP versions, a minimal input, expected output and the actual result.
Remove credentials and exact farm locations from examples.

Add a regression test in test_contract.py or test_server.py. Mock external services so tests work
offline. Run `python -m unittest discover -v` and include the result in your
pull request. Explain changes to tool names, arguments or return fields.
For crop data include a source, region and units.

## End-to-end checks before merge

Install the candidate in a fresh, activated virtual environment. From the repository
root, run the full suite and both client scripts. For example, on Linux or macOS use

```sh
python -m pip install .
python -m unittest discover -v
root="$PWD"
(cd "$(mktemp -d)" && python -I "$root/usage_example.py" && python -I "$root/live_check.py" --installed)
```

The offline client must discover the server over stdio, reject zero area, recover
in the same session, read bundled maize data, return 600 square metres for a
20-by-30 plot and render the Ikorodu prompt. Extend it for changed user journeys.
The separate online probe sends public samples to Open-Meteo and Wikipedia.
It does not verify a Smithery deployment or credentialed LocationIQ access.

Link the results for the exact candidate revision in the PR. Wait for the offline
matrix (Python 3.11–3.14), the live provider run and required reviews before
merging. If a provider fails, investigate and rerun the live job. Report the
blocker while it remains unresolved. Verify both workflows again on main.

## Check release artifacts

Use a clean checkout and a fresh activated virtual environment. On Linux
or macOS, run the following from the repository root. The default build
creates the source distribution first and builds the wheel from it.

```sh
set -e
work=$(mktemp -d)
python -m pip install build
python -m build --outdir "$work"
python -m pip install "$work"/*.whl
mkdir "$work/source"
tar -xzf "$work"/*.tar.gz -C "$work/source" --strip-components=1
for file in main.py usage_example.py live_check.py test_*.py; do
  cmp "$file" "$work/source/$file"
done
(cd "$work/source" && python -m unittest discover -v)
(cd "$work" && python -I source/usage_example.py && python -I source/live_check.py --installed)
```

Verify that the suite actually discovers tests. The offline client carries
the measured hectares into a temporary profile, restarts the server and
checks density from the restored value. Keep live probes separate in CI.

Run the README Docker example on Linux. Wait for the Docker job and
verify the restart and isolation checks pass before merging.
