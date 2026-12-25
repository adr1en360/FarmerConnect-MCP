# 0.2.0 (unreleased)

- Load local crop records from the server directory regardless of client working directory.
- Use HTTPX with explicit timeouts and remove the global SQLite request cache.
  Geocoding now contacts LocationIQ on each call, which may increase quota use.
- Reject forecast lengths outside 1–16 days and redact geocoder failures.
- Add offline MCP integration tests, a Python CI matrix and client setup examples.
