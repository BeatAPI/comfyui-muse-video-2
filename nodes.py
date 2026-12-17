"""ComfyUI custom nodes for Meta Muse Video 2 ($0.01/s) & Muse Image 2 ($0.008/img) via BeatAPI."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request
import time

try:
    from .beatapi_client import (
        IMAGE_ASPECT_RATIOS,
        IMAGE_MODEL,
        IMAGE_POLL_INTERVAL_SECONDS,
        IMAGE_RATE_USD,
        MAX_REFERENCE_IMAGES,
        VIDEO_ASPECT_RATIOS,
        VIDEO_DEFAULT_DURATION,
        VIDEO_MAX_DURATION,
        VIDEO_MIN_DURATION,
        VIDEO_MODEL,
        VIDEO_POLL_INTERVAL_SECONDS,
        VIDEO_RATE_PER_SEC_USD,
        BeatAPIError,
        download_bytes,
        download_video_to_output,
        extract_cost_usd,
        extract_media_url,
        image_bytes_to_comfy_tensor,
        resolve_api_key,
        submit_and_poll,
        tensor_batch_to_png_bytes_list,
        upload_png_bytes,
        validate_image_payload,
        validate_video_payload,
    )
except ImportError:
    from beatapi_client import (
        IMAGE_ASPECT_RATIOS,
        IMAGE_MODEL,
        IMAGE_POLL_INTERVAL_SECONDS,
        IMAGE_RATE_USD,
        MAX_REFERENCE_IMAGES,
        VIDEO_ASPECT_RATIOS,
        VIDEO_DEFAULT_DURATION,
        VIDEO_MAX_DURATION,
        VIDEO_MIN_DURATION,
        VIDEO_MODEL,
        VIDEO_POLL_INTERVAL_SECONDS,
        VIDEO_RATE_PER_SEC_USD,
        BeatAPIError,
        download_bytes,
        download_video_to_output,
        extract_cost_usd,
        extract_media_url,
        image_bytes_to_comfy_tensor,
        resolve_api_key,
        submit_and_poll,
        tensor_batch_to_png_bytes_list,
        upload_png_bytes,
        validate_image_payload,
        validate_video_payload,
    )


def parse_url_lines(text: str) -> List[str]:
    """Split a multiline or comma-separated string widget into cleaned non-empty URLs."""
    if not text:
        return []
    return [line.strip() for line in str(text).replace(",", "\n").splitlines() if line.strip()]


def _collect_reference_urls(
    *,
    field_name: str,
    url_text: str,
    tensors: List[Any],
    api_key: str,
    filename_prefix: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> List[str]:
    """Combine multiline HTTPS URLs and uploaded ComfyUI IMAGE tensors, enforcing the <=10 limit before uploading."""
    urls = parse_url_lines(url_text)
    png_batches: List[bytes] = []
    for tensor in tensors:
        if tensor is not None:
            png_batches.extend(tensor_batch_to_png_bytes_list(tensor))

    total_count = len(urls) + len(png_batches)
    if total_count > MAX_REFERENCE_IMAGES:
        raise BeatAPIError(
            f'"{field_name}" accepts at most {MAX_REFERENCE_IMAGES} images total '
            f"(got {len(urls)} URLs + {len(png_batches)} image tensors = {total_count})."
        )

    for idx, png_bytes in enumerate(png_batches, start=1):
        uploaded = upload_png_bytes(
            png_bytes,
            api_key=api_key,
            filename=f"{filename_prefix}_{idx}.png",
            opener=opener,
            sleep_fn=sleep_fn,
        )
        urls.append(uploaded["url"])

    return urls


def build_muse_image_2_payload(
    *,
    prompt: str,
    aspect_ratio: str = "auto",
    images: Optional[List[str]] = None,
    callback_url: str = "",
) -> Dict[str, Any]:
    """Build and strictly validate a POST /v1/images/tasks payload for muse-image-2."""
    payload: Dict[str, Any] = {
        "model": IMAGE_MODEL,
        "prompt": (prompt or "").strip(),
        "aspect_ratio": aspect_ratio,
    }
    if images:
        payload["images"] = list(images)
    cb = (callback_url or "").strip()
    if cb:
        payload["callback_url"] = cb
    return validate_image_payload(payload)


def build_muse_video_2_payload(
    *,
    prompt: str,
    duration: int = VIDEO_DEFAULT_DURATION,
    aspect_ratio: str = "16:9",
    reference_images: Optional[List[str]] = None,
    callback_url: str = "",
) -> Dict[str, Any]:
    """Build and strictly validate a POST /v1/videos/tasks payload for muse-video-2."""
    payload: Dict[str, Any] = {
        "model": VIDEO_MODEL,
        "prompt": (prompt or "").strip(),
        "duration": duration,
        "aspect_ratio": aspect_ratio,
    }
    if reference_images:
        payload["reference_images"] = list(reference_images)
    cb = (callback_url or "").strip()
    if cb:
        payload["callback_url"] = cb
    return validate_video_payload(payload)


class BeatAPIMuseImage2Node:
    """Generate or edit a single image with Meta Muse Image 2 ($0.008/img flat) via BeatAPI."""

    CATEGORY = "BeatAPI/Muse 2"
    RETURN_TYPES = ("IMAGE", "STRING", "STRING", "FLOAT")
    RETURN_NAMES = ("image", "image_url", "task_id", "cost_usd")
    FUNCTION = "generate"

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
                "aspect_ratio": (list(IMAGE_ASPECT_RATIOS), {"default": "auto"}),
            },
            "optional": {
                "api_key": ("STRING", {"default": "", "multiline": False}),
                "reference_image_urls": ("STRING", {"multiline": True, "default": ""}),
                "image_1": ("IMAGE",),
                "image_2": ("IMAGE",),
                "image_3": ("IMAGE",),
                "image_4": ("IMAGE",),
                "callback_url": ("STRING", {"default": "", "multiline": False}),
                "timeout_seconds": ("INT", {"default": 600, "min": 30, "max": 3600, "step": 10}),
            },
        }

    def generate(
        self,
        prompt: str,
        aspect_ratio: str = "auto",
        api_key: str = "",
        reference_image_urls: str = "",
        image_1: Any = None,
        image_2: Any = None,
        image_3: Any = None,
        image_4: Any = None,
        callback_url: str = "",
        timeout_seconds: int = 600,
        _opener: Callable[..., Any] = urllib.request.urlopen,
        _sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Tuple[Any, str, str, float]:
        key = resolve_api_key(api_key)
        images = _collect_reference_urls(
            field_name="images",
            url_text=reference_image_urls,
            tensors=[image_1, image_2, image_3, image_4],
            api_key=key,
            filename_prefix="muse_image_2_ref",
            opener=_opener,
            sleep_fn=_sleep_fn,
        )
        payload = build_muse_image_2_payload(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            images=images or None,
            callback_url=callback_url,
        )
        task = submit_and_poll(
            "/v1/images/tasks",
            payload,
            api_key=key,
            default_poll_seconds=IMAGE_POLL_INTERVAL_SECONDS,
            timeout_seconds=timeout_seconds,
            opener=_opener,
            sleep_fn=_sleep_fn,
        )
        image_url = extract_media_url(task)
        raw_bytes = download_bytes(image_url, opener=_opener)
        tensor = image_bytes_to_comfy_tensor(raw_bytes)
        cost_usd = extract_cost_usd(task, IMAGE_RATE_USD)
        return (tensor, image_url, str(task["id"]), cost_usd)


class BeatAPIMuseVideo2Node:
    """Generate a 4-30s 720p video with native synced audio via Meta Muse Video 2 ($0.01/s) on BeatAPI."""

    CATEGORY = "BeatAPI/Muse 2"
    RETURN_TYPES = ("STRING", "STRING", "STRING", "FLOAT")
    RETURN_NAMES = ("video_path", "video_url", "task_id", "cost_usd")
    FUNCTION = "generate"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
                "duration": (
                    "INT",
                    {
                        "default": VIDEO_DEFAULT_DURATION,
                        "min": VIDEO_MIN_DURATION,
                        "max": VIDEO_MAX_DURATION,
                        "step": 1,
                    },
                ),
                "aspect_ratio": (list(VIDEO_ASPECT_RATIOS), {"default": "16:9"}),
            },
            "optional": {
                "api_key": ("STRING", {"default": "", "multiline": False}),
                "reference_image_urls": ("STRING", {"multiline": True, "default": ""}),
                "ref_image_1": ("IMAGE",),
                "ref_image_2": ("IMAGE",),
                "ref_image_3": ("IMAGE",),
                "ref_image_4": ("IMAGE",),
                "filename_prefix": ("STRING", {"default": "beatapi_muse_video_2", "multiline": False}),
                "output_dir": ("STRING", {"default": "", "multiline": False}),
                "callback_url": ("STRING", {"default": "", "multiline": False}),
                "timeout_seconds": ("INT", {"default": 1800, "min": 60, "max": 3600, "step": 10}),
            },
        }

    def generate(
        self,
        prompt: str,
        duration: int = VIDEO_DEFAULT_DURATION,
        aspect_ratio: str = "16:9",
        api_key: str = "",
        reference_image_urls: str = "",
        ref_image_1: Any = None,
        ref_image_2: Any = None,
        ref_image_3: Any = None,
        ref_image_4: Any = None,
        filename_prefix: str = "beatapi_muse_video_2",
        output_dir: str = "",
        callback_url: str = "",
        timeout_seconds: int = 1800,
        _opener: Callable[..., Any] = urllib.request.urlopen,
        _sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Tuple[str, str, str, float]:
        key = resolve_api_key(api_key)
        ref_urls = _collect_reference_urls(
            field_name="reference_images",
            url_text=reference_image_urls,
            tensors=[ref_image_1, ref_image_2, ref_image_3, ref_image_4],
            api_key=key,
            filename_prefix="muse_video_2_ref",
            opener=_opener,
            sleep_fn=_sleep_fn,
        )
        payload = build_muse_video_2_payload(
            prompt=prompt,
            duration=duration,
            aspect_ratio=aspect_ratio,
            reference_images=ref_urls or None,
            callback_url=callback_url,
        )
        task = submit_and_poll(
            "/v1/videos/tasks",
            payload,
            api_key=key,
            default_poll_seconds=VIDEO_POLL_INTERVAL_SECONDS,
            timeout_seconds=timeout_seconds,
            opener=_opener,
            sleep_fn=_sleep_fn,
        )
        video_url = extract_media_url(task)
        task_id = str(task["id"])
        video_path = download_video_to_output(
            video_url,
            task_id=task_id,
            filename_prefix=filename_prefix,
            output_dir=output_dir,
            opener=_opener,
        )
        cost_usd = extract_cost_usd(task, round(duration * VIDEO_RATE_PER_SEC_USD, 6))
        return (video_path, video_url, task_id, cost_usd)


class BeatAPIMuseUploadImageNode:
    """Upload a ComfyUI IMAGE tensor to BeatAPI POST /v1/files for reuse across Muse Image 2 & Video 2 nodes."""

    CATEGORY = "BeatAPI/Muse 2"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("file_url", "file_id")
    FUNCTION = "upload"

    @classmethod
    def INPUT_TYPES(cls) -> Dict[str, Any]:
        return {
            "required": {
                "image": ("IMAGE",),
            },
            "optional": {
                "api_key": ("STRING", {"default": "", "multiline": False}),
                "filename": ("STRING", {"default": "reference.png", "multiline": False}),
            },
        }

    def upload(
        self,
        image: Any,
        api_key: str = "",
        filename: str = "reference.png",
        _opener: Callable[..., Any] = urllib.request.urlopen,
        _sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Tuple[str, str]:
        key = resolve_api_key(api_key)
        pngs = tensor_batch_to_png_bytes_list(image)
        if not pngs:
            raise BeatAPIError("No image frame provided to BeatAPIMuseUploadImageNode.")
        uploaded = upload_png_bytes(
            pngs[0],
            api_key=key,
            filename=filename or "reference.png",
            opener=_opener,
            sleep_fn=_sleep_fn,
        )
        return (uploaded["url"], uploaded["id"])


NODE_CLASS_MAPPINGS = {
    "BeatAPIMuseImage2Node": BeatAPIMuseImage2Node,
    "BeatAPIMuseVideo2Node": BeatAPIMuseVideo2Node,
    "BeatAPIMuseUploadImageNode": BeatAPIMuseUploadImageNode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "BeatAPIMuseImage2Node": "BeatAPI Muse Image 2 ($0.008/img)",
    "BeatAPIMuseVideo2Node": "BeatAPI Muse Video 2 ($0.01/s)",
    "BeatAPIMuseUploadImageNode": "BeatAPI Upload Image (/v1/files)",
}
