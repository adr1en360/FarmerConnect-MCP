# Contributing

Follow the README setup and branch from main. For a bug, include Python and
MCP versions, a minimal input, expected output and the actual result.
Remove credentials and exact farm locations from examples.

Add a regression test in test_contract.py or test_server.py. Mock external services so tests work
offline. Run `python -m unittest discover -v` and include the result in your
pull request. Explain changes to tool names, arguments or return fields.
For crop data include a source, region and units.
