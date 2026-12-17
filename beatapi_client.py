"""Zero-dependency HTTP client and media helpers for BeatAPI Muse Video 2 & Muse Image 2 ComfyUI nodes."""
from __future__ import annotations

import io
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

BEATAPI_BASE_URL = "https://api.beatapi.io"

VIDEO_MODEL = "muse-video-2"
IMAGE_MODEL = "muse-image-2"

VIDEO_MIN_DURATION = 4
VIDEO_MAX_DURATION = 30
VIDEO_DEFAULT_DURATION = 10
VIDEO_ASPECT_RATIOS: Tuple[str, ...] = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
VIDEO_RESOLUTIONS: Tuple[str, ...] = ("720p",)
VIDEO_POLL_INTERVAL_SECONDS = 8

IMAGE_ASPECT_RATIOS: Tuple[str, ...] = ("auto", "1:1", "16:9", "9:16", "4:3", "3:4")
IMAGE_POLL_INTERVAL_SECONDS = 5

MAX_PROMPT_LENGTH = 5000
MAX_REFERENCE_IMAGES = 10
MAX_FILE_SIZE_BYTES = 40 * 1024 * 1024
MAX_CALLBACK_URL_LENGTH = 2048

VIDEO_RATE_PER_SEC_USD = 0.01
IMAGE_RATE_USD = 0.008

VIDEO_ALLOWED_FIELDS = frozenset(
    {
        "model",
        "prompt",
        "reference_images",
        "duration",
        "aspect_ratio",
        "resolution",
        "callback_url",
    }
)
VIDEO_FORBIDDEN_FIELDS = frozenset(
    {
        "images",
        "reference_videos",
        "reference_audios",
        "generate_audio",
        "seed",
        "task_type",
    }
)

IMAGE_ALLOWED_FIELDS = frozenset(
    {
        "model",
        "prompt",
        "images",
        "aspect_ratio",
        "callback_url",
    }
)
IMAGE_FORBIDDEN_FIELDS = frozenset(
    {
        "resolution",
        "size",
        "output_format",
        "quality",
        "seed",
        "background",
        "enhance_prompt",
        "n",
        "reference_images",
    }
)


class BeatAPIError(RuntimeError):
    """Raised when validation, HTTP transport, or BeatAPI task execution fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        code: Optional[str] = None,
        request_id: Optional[str] = None,
        retryable: Optional[bool] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        self.retryable = retryable


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def resolve_api_key(api_key: str = "") -> str:
    """Resolve API key from widget input or BEATAPI_API_KEY environment variable."""
    key = (api_key or "").strip() or os.environ.get("BEATAPI_API_KEY", "").strip()
    if not key:
        raise BeatAPIError(
            "Missing BeatAPI API key. Enter api_key on the node or set the BEATAPI_API_KEY "
            "environment variable (create keys at https://beatapi.io/dashboard).",
            status_code=401,
            code="missing_api_key",
        )
    return key


def resolve_base_url(base_url: str = "") -> str:
    return ((base_url or "").strip() or os.environ.get("BEATAPI_BASE_URL") or BEATAPI_BASE_URL).rstrip("/")


def validate_public_https_url(url: Any, field_name: str, max_len: Optional[int] = None) -> str:
    if not isinstance(url, str) or not url.strip():
        raise BeatAPIError(f'"{field_name}" must be a public HTTPS URL.')
    cleaned = url.strip()
    if max_len is not None and len(cleaned) > max_len:
        raise BeatAPIError(f'"{field_name}" must be at most {max_len} characters.')
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc or not parsed.hostname:
        raise BeatAPIError(f'"{field_name}" must be a public HTTPS URL (got "{cleaned}").')
    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise BeatAPIError(f'"{field_name}" must be a public HTTPS URL (local host rejected).')
    parsed_ip = None
    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        parsed_ip = None
    if parsed_ip is not None:
        if (
            parsed_ip.is_private
            or parsed_ip.is_loopback
            or parsed_ip.is_link_local
            or parsed_ip.is_reserved
            or parsed_ip.is_multicast
            or parsed_ip.is_unspecified
        ):
            raise BeatAPIError(f'"{field_name}" must be a public HTTPS URL (non-public IP rejected).')
    elif "." not in host:
        raise BeatAPIError(f'"{field_name}" must be a public HTTPS URL.')
    return cleaned


def _validate_url_list(items: Any, field_name: str) -> List[str]:
    if not isinstance(items, (list, tuple)):
        raise BeatAPIError(f'"{field_name}" must be a list of public HTTPS URLs.')
    if len(items) < 1:
        raise BeatAPIError(f'"{field_name}" requires at least 1 item (omit the field when unused).')
    if len(items) > MAX_REFERENCE_IMAGES:
        raise BeatAPIError(
            f'"{field_name}" accepts at most {MAX_REFERENCE_IMAGES} items (got {len(items)}).'
        )
    return [validate_public_https_url(item, f"{field_name}[{idx}]") for idx, item in enumerate(items)]


def validate_video_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a POST /v1/videos/tasks payload for muse-video-2 and block 400-triggering fields."""
    if not isinstance(payload, dict):
        raise BeatAPIError("Video payload must be a dict.")

    for key in payload:
        if key in VIDEO_FORBIDDEN_FIELDS:
            if key == "images":
                raise BeatAPIError(
                    'field "images" is not supported by model muse-video-2; use "reference_images" instead.'
                )
            if key == "generate_audio":
                raise BeatAPIError(
                    'field "generate_audio" is not supported by model muse-video-2 '
                    "(every Muse Video 2 video includes native synced audio automatically)."
                )
            raise BeatAPIError(f'field "{key}" is not supported by model muse-video-2.')
        if key not in VIDEO_ALLOWED_FIELDS:
            raise BeatAPIError(f"unknown field for muse-video-2: {key}")

    if payload.get("model") != VIDEO_MODEL:
        raise BeatAPIError(f'"model" must be "{VIDEO_MODEL}".')

    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not (1 <= len(prompt) <= MAX_PROMPT_LENGTH):
        raise BeatAPIError(f'"prompt" is required and must be 1–{MAX_PROMPT_LENGTH} characters.')

    cleaned: Dict[str, Any] = {"model": VIDEO_MODEL, "prompt": prompt}

    if "reference_images" in payload and payload["reference_images"] is not None:
        cleaned["reference_images"] = _validate_url_list(payload["reference_images"], "reference_images")

    if "duration" in payload and payload["duration"] is not None:
        duration = payload["duration"]
        if not _is_strict_int(duration) or not (VIDEO_MIN_DURATION <= duration <= VIDEO_MAX_DURATION):
            raise BeatAPIError(
                f'"duration" must be a whole integer between {VIDEO_MIN_DURATION} and {VIDEO_MAX_DURATION}.'
            )
        cleaned["duration"] = duration

    if "aspect_ratio" in payload and payload["aspect_ratio"] is not None:
        ratio = payload["aspect_ratio"]
        if ratio not in VIDEO_ASPECT_RATIOS:
            raise BeatAPIError(f'"aspect_ratio" must be one of {list(VIDEO_ASPECT_RATIOS)}.')
        cleaned["aspect_ratio"] = ratio

    if "resolution" in payload and payload["resolution"] is not None:
        res = payload["resolution"]
        if res not in VIDEO_RESOLUTIONS:
            raise BeatAPIError(f'"resolution" must be one of {list(VIDEO_RESOLUTIONS)}.')
        cleaned["resolution"] = res

    if "callback_url" in payload and payload["callback_url"] is not None:
        cleaned["callback_url"] = validate_public_https_url(
            payload["callback_url"], "callback_url", max_len=MAX_CALLBACK_URL_LENGTH
        )

    return cleaned


def validate_image_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a POST /v1/images/tasks payload for muse-image-2 and block 400-triggering fields."""
    if not isinstance(payload, dict):
        raise BeatAPIError("Image payload must be a dict.")

    for key in payload:
        if key in IMAGE_FORBIDDEN_FIELDS:
            if key == "reference_images":
                raise BeatAPIError(
                    'field "reference_images" is not supported by model muse-image-2; use "images" instead.'
                )
            raise BeatAPIError(f'field "{key}" is not supported by model muse-image-2.')
        if key not in IMAGE_ALLOWED_FIELDS:
            raise BeatAPIError(f"unknown field for muse-image-2: {key}")

    if payload.get("model") != IMAGE_MODEL:
        raise BeatAPIError(f'"model" must be "{IMAGE_MODEL}".')

    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not (1 <= len(prompt) <= MAX_PROMPT_LENGTH):
        raise BeatAPIError(f'"prompt" is required and must be 1–{MAX_PROMPT_LENGTH} characters.')

    cleaned: Dict[str, Any] = {"model": IMAGE_MODEL, "prompt": prompt}

    if "images" in payload and payload["images"] is not None:
        cleaned["images"] = _validate_url_list(payload["images"], "images")

    if "aspect_ratio" in payload and payload["aspect_ratio"] is not None:
        ratio = payload["aspect_ratio"]
        if ratio not in IMAGE_ASPECT_RATIOS:
            raise BeatAPIError(f'"aspect_ratio" must be one of {list(IMAGE_ASPECT_RATIOS)}.')
        cleaned["aspect_ratio"] = ratio

    if "callback_url" in payload and payload["callback_url"] is not None:
        cleaned["callback_url"] = validate_public_https_url(
            payload["callback_url"], "callback_url", max_len=MAX_CALLBACK_URL_LENGTH
        )

    return cleaned


def _encode_multipart_png(filename: str, png_bytes: bytes) -> Tuple[bytes, str]:
    boundary = f"----BeatAPIComfyBoundary{uuid.uuid4().hex}"
    safe_name = re.sub(r'[^A-Za-z0-9._-]', "_", filename or "reference.png")
    if not safe_name.lower().endswith(".png"):
        safe_name = f"{safe_name}.png"
    body = b"".join(
        [
            f"--{boundary}\r\n".encode("utf-8"),
            (
                f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
                "Content-Type: image/png\r\n\r\n"
            ).encode("utf-8"),
            png_bytes,
            f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
    )
    return body, f"multipart/form-data; boundary={boundary}"


def _request_json(
    method: str,
    url: str,
    *,
    api_key: str,
    body: Optional[bytes] = None,
    content_type: Optional[str] = "application/json",
    extra_headers: Optional[Dict[str, str]] = None,
    timeout: int = 60,
    max_retries: int = 3,
    retry_statuses: Tuple[int, ...] = (429, 503),
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    headers: Dict[str, str] = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": "comfyui-muse-video-2/0.1.0",
    }
    if content_type:
        headers["Content-Type"] = content_type
    if extra_headers:
        headers.update(extra_headers)

    for attempt in range(max_retries):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with opener(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            raw = exc.read().decode("utf-8", errors="replace")
            if status in retry_statuses and attempt < max_retries - 1:
                delay = float(retry_after) if (retry_after and retry_after.isdigit()) else float(2 ** (attempt + 1))
                sleep_fn(delay)
                continue
            try:
                err_body = json.loads(raw) if raw.strip() else {}
            except ValueError:
                raise BeatAPIError(f"HTTP {status}: {raw[:300]}", status_code=status) from exc
            err = err_body.get("error") if isinstance(err_body, dict) else None
            if isinstance(err, dict):
                raise BeatAPIError(
                    f"{status} {err.get('code', 'api_error')}: {err.get('message', raw[:300])}",
                    status_code=status,
                    code=err.get("code"),
                    request_id=err.get("request_id"),
                    retryable=err.get("retryable"),
                ) from exc
            raise BeatAPIError(f"HTTP {status}: {raw[:300]}", status_code=status) from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries - 1:
                sleep_fn(float(2 ** (attempt + 1)))
                continue
            raise BeatAPIError(f"Network error calling {url}: {exc}") from exc

    raise BeatAPIError(f"Request to {url} failed after {max_retries} attempts.")


def upload_png_bytes(
    png_bytes: bytes,
    *,
    api_key: str,
    filename: str = "reference.png",
    base_url: str = "",
    timeout: int = 120,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, str]:
    """Upload PNG bytes to POST /v1/files and return {'id': ..., 'url': ...}."""
    if not png_bytes:
        raise BeatAPIError("Cannot upload empty PNG bytes.")
    if len(png_bytes) > MAX_FILE_SIZE_BYTES:
        mb = len(png_bytes) / (1024 * 1024)
        raise BeatAPIError(f"Image is {mb:.1f} MB; Muse models accept reference images up to 40 MB.")

    body, content_type = _encode_multipart_png(filename, png_bytes)
    resp = _request_json(
        "POST",
        f"{resolve_base_url(base_url)}/v1/files",
        api_key=api_key,
        body=body,
        content_type=content_type,
        timeout=timeout,
        opener=opener,
        sleep_fn=sleep_fn,
    )
    data = resp.get("data") or {}
    file_url = str(data.get("url") or "").strip()
    file_id = str(data.get("id") or "").strip()
    if not file_url:
        raise BeatAPIError("POST /v1/files response did not include data.url.")
    return {"id": file_id, "url": file_url}


def submit_and_poll(
    endpoint_path: str,
    payload: Dict[str, Any],
    *,
    api_key: str,
    default_poll_seconds: int,
    timeout_seconds: int = 1800,
    base_url: str = "",
    idempotency_key: Optional[str] = None,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    """Submit a validated task payload and poll GET /v1/tasks/{task_id} until succeeded or failed."""
    if endpoint_path == "/v1/videos/tasks":
        validated = validate_video_payload(payload)
    elif endpoint_path == "/v1/images/tasks":
        validated = validate_image_payload(payload)
    else:
        raise BeatAPIError(f"Unsupported task endpoint: {endpoint_path}")

    root = resolve_base_url(base_url)
    idem = idempotency_key or str(uuid.uuid4())
    if len(idem) > 255:
        raise BeatAPIError('"Idempotency-Key" must be at most 255 characters.')

    created_resp = _request_json(
        "POST",
        f"{root}{endpoint_path}",
        api_key=api_key,
        body=json.dumps(validated, separators=(",", ":"), ensure_ascii=False).encode("utf-8"),
        extra_headers={"Idempotency-Key": idem},
        opener=opener,
        sleep_fn=sleep_fn,
    )
    created = created_resp["data"]
    task_id = created["id"]

    deadline = time.monotonic() + timeout_seconds
    while True:
        poll_resp = _request_json(
            "GET",
            f"{root}/v1/tasks/{urllib.parse.quote(task_id, safe='')}",
            api_key=api_key,
            content_type=None,
            retry_statuses=(429, 500, 502, 503, 504),
            opener=opener,
            sleep_fn=sleep_fn,
        )
        task = poll_resp["data"]
        status = task.get("status")
        if status == "succeeded":
            return task
        if status == "failed":
            usage = task.get("usage") if isinstance(task.get("usage"), dict) else {}
            charged = usage.get("credits_charged")
            settled = usage.get("credits_settled")
            err_code = task.get("error_code")
            if err_code == "task_cancelled":
                billing_note = "queued task cancelled via /cancel; reserved credits refunded"
            else:
                parts: List[str] = []
                if isinstance(charged, (int, float)) and not isinstance(charged, bool):
                    parts.append(f"credits_charged={charged}")
                if isinstance(settled, (int, float)) and not isinstance(settled, bool):
                    parts.append(f"credits_settled={settled}")
                if parts:
                    billing_note = ", ".join(parts)
                else:
                    billing_note = "check data.usage.credits_charged and credits_settled for settlement"
            raise BeatAPIError(
                f"Task {task_id} failed ({err_code}): {task.get('error_message')} ({billing_note}).",
                code=err_code,
                request_id=task.get("request_id"),
                retryable=task.get("retryable"),
            )
        if time.monotonic() >= deadline:
            raise BeatAPIError(f"Task {task_id} timed out after {timeout_seconds}s (last status: {status}).")
        poll_hint = task.get("poll_after_seconds")
        wait_sec = int(poll_hint) if _is_strict_int(poll_hint) and poll_hint > 0 else default_poll_seconds
        sleep_fn(wait_sec)


def extract_media_url(task: Dict[str, Any]) -> str:
    """Extract the primary output URL from a succeeded BeatAPI task."""
    output = task.get("output") or {}
    if isinstance(output, dict):
        if output.get("url"):
            return str(output["url"])
        media = output.get("media")
        if isinstance(media, list) and media and isinstance(media[0], dict) and media[0].get("url"):
            return str(media[0]["url"])
    raise BeatAPIError(f"Task {task.get('id')} succeeded without an output media URL.")


def extract_cost_usd(task: Dict[str, Any], fallback_usd: float) -> float:
    """Read actual credits_charged from task.usage, falling back to list estimate."""
    usage = task.get("usage")
    if isinstance(usage, dict):
        for field in ("credits_charged", "credits_settled", "credits_reserved"):
            val = usage.get(field)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return round(float(val), 6)
    return round(float(fallback_usd), 6)


def tensor_batch_to_png_bytes_list(image_tensor: Any) -> List[bytes]:
    """Convert a ComfyUI IMAGE tensor [B, H, W, C] (or [H, W, C]) in float [0, 1] into PNG bytes."""
    if image_tensor is None:
        return []
    arr = image_tensor.detach().cpu().numpy() if hasattr(image_tensor, "detach") else np.asarray(image_tensor)
    if arr.ndim == 3:
        arr = arr[np.newaxis, ...]
    if arr.ndim != 4:
        raise BeatAPIError(f"Expected IMAGE tensor with 3 or 4 dims, got shape {arr.shape}.")

    results: List[bytes] = []
    for frame in arr:
        if np.issubdtype(frame.dtype, np.floating):
            rgb = np.clip(frame * 255.0, 0.0, 255.0).astype(np.uint8)
        else:
            rgb = np.clip(frame, 0, 255).astype(np.uint8)
        if rgb.shape[-1] == 4:
            pil_img = Image.fromarray(rgb).convert("RGB")
        elif rgb.shape[-1] == 1:
            pil_img = Image.fromarray(rgb[:, :, 0]).convert("RGB")
        else:
            pil_img = Image.fromarray(rgb[:, :, :3])
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        results.append(buf.getvalue())
    return results


def download_bytes(
    url: str,
    *,
    timeout: int = 180,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> bytes:
    """Download binary bytes from a result media URL."""
    req = urllib.request.Request(url, headers={"User-Agent": "comfyui-muse-video-2/0.1.0"}, method="GET")
    try:
        with opener(req, timeout=timeout) as resp:
            return resp.read()
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        raise BeatAPIError(f"Failed to download output media from {url}: {exc}") from exc


def image_bytes_to_comfy_tensor(raw_bytes: bytes) -> Any:
    """Decode downloaded image bytes (WebP/PNG/JPEG) into a ComfyUI IMAGE tensor [1, H, W, 3] float32."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb = img.convert("RGB")
        arr = (np.asarray(rgb, dtype=np.float32) / 255.0)[np.newaxis, ...]
    try:
        import torch  # type: ignore

        return torch.from_numpy(arr)
    except ImportError:
        return arr


def resolve_comfy_output_dir(explicit_dir: str = "") -> Path:
    """Resolve ComfyUI output directory via folder_paths when present, otherwise ./output."""
    if explicit_dir and explicit_dir.strip():
        target = Path(explicit_dir.strip()).expanduser()
    else:
        try:
            import folder_paths  # type: ignore

            target = Path(folder_paths.get_output_directory())
        except ImportError:
            target = Path("output")
    target.mkdir(parents=True, exist_ok=True)
    return target


def download_video_to_output(
    video_url: str,
    *,
    task_id: str,
    filename_prefix: str = "beatapi_muse_video_2",
    output_dir: str = "",
    timeout: int = 300,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> str:
    """Download an MP4 clip to the ComfyUI output directory and return the saved file path."""
    raw = download_bytes(video_url, timeout=timeout, opener=opener)
    if not raw:
        raise BeatAPIError(f"Downloaded video from {video_url} was empty.")
    target_dir = resolve_comfy_output_dir(output_dir)
    safe_prefix = re.sub(r"[^A-Za-z0-9._-]", "_", (filename_prefix or "beatapi_muse_video_2").strip())
    safe_task = re.sub(r"[^A-Za-z0-9._-]", "_", task_id or uuid.uuid4().hex[:10])
    out_path = target_dir / f"{safe_prefix}_{safe_task}.mp4"
    out_path.write_bytes(raw)
    return str(out_path.resolve())
