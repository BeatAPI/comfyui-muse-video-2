# Security Policy

## API Key Handling
- Prefer setting `BEATAPI_API_KEY` as an environment variable rather than storing keys inside exported ComfyUI workflow JSON files.
- Before sharing workflow JSONs publicly, verify that every `api_key` widget value is empty (`""`).
- Rotate keys anytime in the [BeatAPI Dashboard](https://beatapi.io/dashboard).

## Reporting Vulnerabilities
Report security issues privately to `eric@beatapi.io`.
