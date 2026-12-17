"""Offline unit tests for comfyui-muse-video-2 (no ComfyUI installation required)."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from beatapi_client import (
    IMAGE_FORBIDDEN_FIELDS,
    VIDEO_FORBIDDEN_FIELDS,
    BeatAPIError,
    submit_and_poll,
    validate_image_payload,
    validate_video_payload,
)
from nodes import (
    NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS,
    BeatAPIMuseImage2Node,
    BeatAPIMuseUploadImageNode,
    BeatAPIMuseVideo2Node,
    build_muse_image_2_payload,
    build_muse_video_2_payload,
)


def _sample_png_bytes() -> bytes:
    img = Image.new("RGB", (8, 8), color=(32, 128, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _sample_tensor(batch: int = 1) -> np.ndarray:
    return np.full((batch, 8, 8, 3), 0.5, dtype=np.float32)


class FakeBytesResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> "FakeBytesResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class FakeJSONResponse(FakeBytesResponse):
    def __init__(self, body: dict) -> None:
        super().__init__(json.dumps(body).encode("utf-8"))


class TestMappingsAndWorkflows(unittest.TestCase):
    def test_node_mappings_complete(self) -> None:
        expected = {
            "BeatAPIMuseImage2Node": "BeatAPI Muse Image 2 ($0.008/img)",
            "BeatAPIMuseVideo2Node": "BeatAPI Muse Video 2 ($0.01/s)",
            "BeatAPIMuseUploadImageNode": "BeatAPI Upload Image (/v1/files)",
        }
        self.assertEqual(set(NODE_CLASS_MAPPINGS.keys()), set(expected.keys()))
        self.assertEqual(NODE_DISPLAY_NAME_MAPPINGS, expected)

    def test_workflows_are_valid_json(self) -> None:
        wf_dir = REPO_ROOT / "workflows"
        expected_files = [
            "text-to-video-muse-video-2.json",
            "image-2-to-video-2-chain.json",
            "multi-reference-image-edit-muse-image-2.json",
        ]
        for fname in expected_files:
            data = json.loads((wf_dir / fname).read_text(encoding="utf-8"))
            self.assertIn("nodes", data)
            self.assertGreaterEqual(len(data["nodes"]), 1)


class TestStrictValidation(unittest.TestCase):
    def test_video_forbidden_fields_blocked(self) -> None:
        for field in VIDEO_FORBIDDEN_FIELDS:
            with self.subTest(field=field):
                with self.assertRaises(BeatAPIError) as ctx:
                    validate_video_payload({"model": "muse-video-2", "prompt": "hi", field: "x"})
                self.assertIn(field, str(ctx.exception))

    def test_image_forbidden_fields_blocked(self) -> None:
        for field in IMAGE_FORBIDDEN_FIELDS:
            with self.subTest(field=field):
                with self.assertRaises(BeatAPIError) as ctx:
                    validate_image_payload({"model": "muse-image-2", "prompt": "hi", field: "x"})
                self.assertIn(field, str(ctx.exception))

    def test_payload_builders_and_bounds(self) -> None:
        vid = build_muse_video_2_payload(prompt="Tram at dawn", duration=4, aspect_ratio="21:9")
        self.assertEqual(vid, {"model": "muse-video-2", "prompt": "Tram at dawn", "duration": 4, "aspect_ratio": "21:9"})

        img = build_muse_image_2_payload(
            prompt="Studio bottle",
            aspect_ratio="4:3",
            images=["https://cdn.beatapi.io/samples/smart-bottle.png"],
        )
        self.assertEqual(img["images"], ["https://cdn.beatapi.io/samples/smart-bottle.png"])

        with self.assertRaises(BeatAPIError):
            build_muse_video_2_payload(prompt="Bad dur", duration=31)
        with self.assertRaises(BeatAPIError):
            build_muse_video_2_payload(prompt="Bad ratio", aspect_ratio="auto")
        with self.assertRaises(BeatAPIError):
            build_muse_image_2_payload(prompt="Bad ratio", aspect_ratio="21:9")
        with self.assertRaises(BeatAPIError):
            validate_video_payload({"model": "muse-video-2", "prompt": "hi", "resolution": "1080p"})


class TestNodeExecution(unittest.TestCase):
    def test_upload_image_node(self) -> None:
        seen_urls = []

        def fake_opener(req, timeout=60):
            seen_urls.append(req.full_url)
            self.assertTrue(req.full_url.endswith("/v1/files"))
            self.assertIn(b"Content-Type: image/png", req.data)
            return FakeJSONResponse({"data": {"id": "file_abc", "url": "https://media.beatapi.io/uploads/abc.png"}})

        node = BeatAPIMuseUploadImageNode()
        file_url, file_id = node.upload(_sample_tensor(), api_key="sk-test", _opener=fake_opener, _sleep_fn=lambda _: None)
        self.assertEqual(file_url, "https://media.beatapi.io/uploads/abc.png")
        self.assertEqual(file_id, "file_abc")
        self.assertEqual(len(seen_urls), 1)

    def test_image_node_uploads_tensors_and_sends_images_field(self) -> None:
        png_out = _sample_png_bytes()
        sent_payloads = []
        upload_count = {"n": 0}

        def fake_opener(req, timeout=60):
            if req.full_url.endswith("/v1/files"):
                upload_count["n"] += 1
                return FakeJSONResponse(
                    {"data": {"id": f"f_{upload_count['n']}", "url": f"https://media.beatapi.io/u/{upload_count['n']}.png"}}
                )
            if req.full_url.endswith("/v1/images/tasks"):
                body = json.loads(req.data.decode("utf-8"))
                sent_payloads.append(body)
                return FakeJSONResponse({"data": {"id": "task_img_99", "status": "queued", "poll_after_seconds": 5}})
            if req.full_url.endswith("/v1/tasks/task_img_99"):
                return FakeJSONResponse(
                    {
                        "data": {
                            "id": "task_img_99",
                            "status": "succeeded",
                            "output": {"url": "https://media.beatapi.io/out/img_99.png"},
                            "usage": {"credits_charged": 0.008},
                        }
                    }
                )
            if req.full_url == "https://media.beatapi.io/out/img_99.png":
                return FakeBytesResponse(png_out)
            raise AssertionError(f"Unexpected request: {req.full_url}")

        node = BeatAPIMuseImage2Node()
        tensor, image_url, task_id, cost_usd = node.generate(
            prompt="Place bottle on walnut table",
            aspect_ratio="4:3",
            api_key="sk-test",
            reference_image_urls="https://cdn.beatapi.io/samples/smart-bottle.png",
            image_1=_sample_tensor(1),
            _opener=fake_opener,
            _sleep_fn=lambda _: None,
        )
        self.assertEqual(upload_count["n"], 1)
        self.assertEqual(image_url, "https://media.beatapi.io/out/img_99.png")
        self.assertEqual(task_id, "task_img_99")
        self.assertEqual(cost_usd, 0.008)
        self.assertEqual(tuple(tensor.shape), (1, 8, 8, 3))
        self.assertEqual(len(sent_payloads), 1)
        self.assertEqual(
            sent_payloads[0]["images"],
            ["https://cdn.beatapi.io/samples/smart-bottle.png", "https://media.beatapi.io/u/1.png"],
        )
        self.assertNotIn("reference_images", sent_payloads[0])

    def test_video_node_enforces_10_ref_limit_and_downloads_mp4(self) -> None:
        node = BeatAPIMuseVideo2Node()

        # Exceeding 10 total references must fail BEFORE uploading
        urls_8 = "\n".join(f"https://cdn.example.com/{i}.png" for i in range(8))
        with self.assertRaises(BeatAPIError) as ctx:
            node.generate(
                prompt="Too many refs",
                duration=10,
                aspect_ratio="16:9",
                api_key="sk-test",
                reference_image_urls=urls_8,
                ref_image_1=_sample_tensor(3),
                _opener=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Should not call network")),
                _sleep_fn=lambda _: None,
            )
        self.assertIn("at most 10", str(ctx.exception))

        # Full end-to-end mocked video generation with retry on 503
        attempts = {"post": 0}
        sent_video_bodies = []

        def fake_opener(req, timeout=60):
            if req.full_url.endswith("/v1/files"):
                return FakeJSONResponse({"data": {"id": "f_vid_1", "url": "https://media.beatapi.io/u/ref1.png"}})
            if req.full_url.endswith("/v1/videos/tasks"):
                attempts["post"] += 1
                if attempts["post"] == 1:
                    raise urllib.error.HTTPError(
                        req.full_url,
                        503,
                        "Service Unavailable",
                        {"Retry-After": "1"},
                        io.BytesIO(b'{"error":{"code":"processing_unavailable","message":"busy"}}'),
                    )
                sent_video_bodies.append(json.loads(req.data.decode("utf-8")))
                return FakeJSONResponse({"data": {"id": "task_vid_42", "status": "queued", "poll_after_seconds": 8}})
            if req.full_url.endswith("/v1/tasks/task_vid_42"):
                return FakeJSONResponse(
                    {
                        "data": {
                            "id": "task_vid_42",
                            "status": "succeeded",
                            "output": {"url": "https://media.beatapi.io/out/vid_42.mp4"},
                            "usage": {"credits_charged": 0.12},
                        }
                    }
                )
            if req.full_url == "https://media.beatapi.io/out/vid_42.mp4":
                return FakeBytesResponse(b"\x00\x00\x00\x18ftypmp42FAKE_MP4_DATA")
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        with tempfile.TemporaryDirectory() as tmp:
            video_path, video_url, task_id, cost_usd = node.generate(
                prompt="Orbit the bottle with gentle studio ambient music",
                duration=12,
                aspect_ratio="9:16",
                api_key="sk-test",
                reference_image_urls="https://media.beatapi.io/out/img_99.png",
                ref_image_1=_sample_tensor(1),
                output_dir=tmp,
                _opener=fake_opener,
                _sleep_fn=lambda _: None,
            )
            self.assertTrue(Path(video_path).is_file())
            self.assertEqual(Path(video_path).read_bytes(), b"\x00\x00\x00\x18ftypmp42FAKE_MP4_DATA")
            self.assertEqual(video_url, "https://media.beatapi.io/out/vid_42.mp4")
            self.assertEqual(task_id, "task_vid_42")
            self.assertEqual(cost_usd, 0.12)
            self.assertEqual(attempts["post"], 2)
            self.assertEqual(len(sent_video_bodies), 1)
            body = sent_video_bodies[0]
            self.assertEqual(
                body["reference_images"],
                ["https://media.beatapi.io/out/img_99.png", "https://media.beatapi.io/u/ref1.png"],
            )
            for forbidden in VIDEO_FORBIDDEN_FIELDS:
                self.assertNotIn(forbidden, body)

    def test_failed_task_reports_actual_usage_without_hardcoded_zero_refund(self) -> None:
        cases = [
            (
                {
                    "id": "task_fail_mod",
                    "status": "failed",
                    "error_code": "moderation_rejected",
                    "error_message": "Safety policy violation",
                    "usage": {"credits_charged": 0.002, "credits_settled": 0.002},
                },
                "credits_charged=0.002, credits_settled=0.002",
            ),
            (
                {
                    "id": "task_fail_nousage",
                    "status": "failed",
                    "error_code": "processing_failed",
                    "error_message": "Upstream error",
                },
                "check data.usage.credits_charged and credits_settled",
            ),
            (
                {
                    "id": "task_fail_cancel",
                    "status": "failed",
                    "error_code": "task_cancelled",
                    "error_message": "Cancelled by user",
                },
                "queued task cancelled via /cancel",
            ),
        ]
        for task_data, expected_substring in cases:
            with self.subTest(task_id=task_data["id"]):
                def fake_opener(req, timeout=60, _data=task_data):
                    if req.full_url.endswith("/v1/images/tasks"):
                        return FakeJSONResponse({"data": {"id": _data["id"], "status": "queued"}})
                    if req.full_url.endswith(f"/v1/tasks/{_data['id']}"):
                        return FakeJSONResponse({"data": _data})
                    raise AssertionError(f"Unexpected URL: {req.full_url}")

                with self.assertRaises(BeatAPIError) as ctx:
                    submit_and_poll(
                        "/v1/images/tasks",
                        {"model": "muse-image-2", "prompt": "test"},
                        api_key="sk-test",
                        default_poll_seconds=5,
                        opener=fake_opener,
                        sleep_fn=lambda _: None,
                    )
                msg = str(ctx.exception)
                self.assertIn(expected_substring, msg)
                self.assertNotIn("refunded at $0", msg)


if __name__ == "__main__":
    unittest.main()
