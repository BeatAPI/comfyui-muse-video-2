# Contributing to `comfyui-muse-video-2`

Contributions are welcome! Before opening a pull request, run the offline unit test suite:

```bash
python3 -m py_compile __init__.py beatapi_client.py nodes.py tests/test_nodes.py
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## Guidelines
- Keep payloads strictly aligned with BeatAPI's live Muse 2 references:
  - [Muse Video 2 API](https://beatapi.io/docs/api-reference/video-api/muse-video-2)
  - [Muse Image 2 API](https://beatapi.io/docs/api-reference/image-api/muse-image-2)
- Never introduce forbidden parameters that trigger HTTP 400 errors.
- Keep `beatapi_client.py` free of extra HTTP dependencies (Python standard library + `Pillow` + `numpy`).
