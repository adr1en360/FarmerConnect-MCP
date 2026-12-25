# Integration roadmap

## 1. Verify the deployed service

Compare the hosted Smithery deployment with the installed command. Record the
deployed revision, negotiated protocol version and tool and prompt lists. Use
the offline example's maize record and 600 square metre result as smoke tests.
A listing badge alone does not establish deployment health.

Run a credentialed LocationIQ test in a protected environment using a public
landmark. Check forward and reverse results, invalid credentials and rate limits.
Do not print URLs or inject credentials into pull request workflows.

## 2. Improve the agricultural data

Prioritise the five existing records. Attach a source, review date and applicable
region to every claim. Distinguish evidence for a region from general information.
Verify each source's reuse terms. Add fixtures for unsupported regions and
missing evidence before making location-specific planting recommendations.

## 3. Add a water planning tool

Prototype [Open-Meteo reference evapotranspiration](https://open-meteo.com/en/docs)
alongside daily precipitation. Report both series in millimetres by local date.
Keep reference evapotranspiration separate from crop water requirements.
Reject incomplete days, flag stale forecasts and test dry, wet and missing data.
Require validated crop stage, soil and irrigation assumptions before recommending amounts.

## 4. Release and compatibility

Build and test the wheel from a clean checkout on each supported Python version.
Record provider probe results separately. Document changed units and errors,
check the deployed revision and publish a versioned release with checksums.
