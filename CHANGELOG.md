# Changelog

## 0.1.0 (2026-12-17)
- Initial release of `comfyui-muse-video-2` custom nodes for BeatAPI.
- Added `BeatAPIMuseImage2Node` (`$0.008/img` flat, text-to-image & up to 10 reference images via `images`).
- Added `BeatAPIMuseVideo2Node` (`$0.01/s`, 4–30s 720p with native synced audio, up to 10 reference images via `reference_images`, MP4 output download).
- Added `BeatAPIMuseUploadImageNode` (`POST /v1/files` helper for tensor reuse).
- Added 3 ready-to-import ComfyUI workflows and full offline unit test coverage.
