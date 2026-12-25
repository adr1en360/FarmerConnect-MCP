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
