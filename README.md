<a href="https://beatapi.io/muse-video-2-api?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2"><img src="./assets/readme-hero.webp" width="100%" alt="ComfyUI Custom Nodes for Meta Muse Video 2 and Muse Image 2 via BeatAPI"></a>

[**Try Muse Video 2**](https://beatapi.io/muse-video-2-api?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [Prompt gallery](https://beatapi.io/muse-video-2-prompts?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [API docs](https://beatapi.io/docs/api-reference/video-api/muse-video-2?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2)

[YouTube · REST](https://www.youtube.com/watch?v=hC2K2Mi1SKA) · [日本語](https://www.youtube.com/watch?v=NMXSH49ry20) · [한국어](https://www.youtube.com/watch?v=XeqUflSUJVY) · [Русский](https://www.youtube.com/watch?v=ZuYoNF8W6_s)\
[vs Seedance 2.6](https://www.youtube.com/watch?v=3VsSGC-UBGY) · [日本語](https://www.youtube.com/watch?v=j4DKXfq4Mqg) · [한국어](https://www.youtube.com/watch?v=I5EDhvlm8tw) · [Русский](https://www.youtube.com/watch?v=hZEbmk3MnJY)\
[Spotify · EP09](https://open.spotify.com/episode/0BfkxP916YtdZ44YA953vz)

**Watch Walkthrough (YouTube):** [Muse Video 2 API + Muse Image 2 API: Pricing & Live Test](https://www.youtube.com/watch?v=2aDvG3wCizQ) · [Muse Image 2 API: $0.008 Pricing, Text & 10-Image Edit Live Test](https://www.youtube.com/watch?v=APan4yUcGqQ) (`00:00` Live Test · `00:35` Image 2 Prompts · `01:12` `reference_images` JSON · `03:00` Pricing & Retries)

**Watch Budget & Pricing Test (YouTube):** [Muse Video 2 API Pricing: 125 Clips for $10? Real Costs at $0.01/s](https://www.youtube.com/watch?v=l9SFnLskI_A) · [Muse Video 2 API — 125 роликов за 833,20 ₽? (RU)](https://www.youtube.com/watch?v=Ugxzk2jEmuI)

**[Muse Video 2 API](https://beatapi.io/muse-video-2-api?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2)** · **[Muse Image 2 API](https://beatapi.io/muse-image-2-api?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2)** · [Muse Video 2 Docs](https://beatapi.io/docs/api-reference/video-api/muse-video-2?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [Muse Image 2 Docs](https://beatapi.io/docs/api-reference/image-api/muse-image-2?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [Pricing](https://beatapi.io/pricing?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [API Docs](https://beatapi.io/docs?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) · [Dashboard](https://beatapi.io/dashboard?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2)

# ComfyUI Custom Nodes for Meta Muse Video 2 & Muse Image 2 (BeatAPI)

Native ComfyUI custom nodes for **Meta Muse Video 2** (`$0.01/s`, **87.5% off / 8x cheaper** than Meta official API `$0.08/s`) and **Meta Muse Image 2** (`$0.008/img` flat across all aspect ratios) via **BeatAPI**.

- **3 ComfyUI Nodes**: `BeatAPI Muse Image 2 ($0.008/img)`, `BeatAPI Muse Video 2 ($0.01/s)`, and `BeatAPI Upload Image (/v1/files)`.
- **Image 2 -> Video 2 Chaining**: Wire `BeatAPIMuseImage2Node.image_url` straight into `BeatAPIMuseVideo2Node.reference_image_urls`, or connect up to 4 live `IMAGE` tensors directly (auto-uploaded via `POST /v1/files`, up to 10 total references).
- **Zero-400 Payload Guards**: Automatically enforces exact BeatAPI schemas (`images` for `muse-image-2`, `reference_images` for `muse-video-2`) and blocks unsupported parameters before any network call.
- **Native Synced Audio & Transparent Settlement**: Every Muse Video 2 clip renders at 720p (4–30s) with synced audio; failed tasks normally refund the reserved credits (subject to documented moderation-fee exceptions; reconcile via `data.usage.credits_charged` and `credits_settled`; queued tasks can be cancelled via `POST /v1/tasks/{task_id}/cancel`).

## Included Nodes

| Node Class | ComfyUI Display Name | Inputs | Outputs | Pricing |
| --- | --- | --- | --- | --- |
| `BeatAPIMuseImage2Node` | **BeatAPI Muse Image 2 ($0.008/img)** | `prompt`, `aspect_ratio` (`auto\|1:1\|16:9\|9:16\|4:3\|3:4`), optional `api_key`, `reference_image_urls`, `image_1..image_4` (≤10 total) | `image` (`IMAGE`), `image_url`, `task_id`, `cost_usd` | `$0.008 / img` flat |
| `BeatAPIMuseVideo2Node` | **BeatAPI Muse Video 2 ($0.01/s)** | `prompt`, `duration` (4–30s int), `aspect_ratio` (`21:9\|16:9\|4:3\|1:1\|3:4\|9:16`), optional `api_key`, `reference_image_urls`, `ref_image_1..ref_image_4` (≤10 total), `filename_prefix`, `output_dir` | `video_path`, `video_url`, `task_id`, `cost_usd` | `$0.01 / sec` (87.5% off `$0.08/s`) |
| `BeatAPIMuseUploadImageNode` | **BeatAPI Upload Image (/v1/files)** | `image` (`IMAGE`), optional `api_key`, `filename` | `file_url`, `file_id` | Free upload (≤40 MB) |

## Installation

### ComfyUI Custom Nodes Directory
```bash
cd ComfyUI/custom_nodes
git clone https://github.com/BeatAPI/comfyui-muse-video-2.git
cd comfyui-muse-video-2
pip install -r requirements.txt
```

Set your API key from the [BeatAPI Dashboard](https://beatapi.io/dashboard?utm_source=github&utm_medium=referral&utm_campaign=comfyui-muse-video-2) before launching ComfyUI (recommended over saving keys in workflow JSONs):

```bash
export BEATAPI_API_KEY="sk-your-beatapi-key"
```

## Ready-to-Import ComfyUI Workflows (`workflows/`)

1. **`workflows/text-to-video-muse-video-2.json`** — 10-second 720p text-to-video with native synced audio (`$0.10` vs `$0.80` Meta official API).
2. **`workflows/image-2-to-video-2-chain.json`** — Generate a hero keyframe with `BeatAPIMuseImage2Node` (`$0.008`) and pipe its `image_url` straight into `BeatAPIMuseVideo2Node` (`$0.10`, total `$0.108`).
3. **`workflows/multi-reference-image-edit-muse-image-2.json`** — Load two local images, upload automatically via `POST /v1/files`, and compose/edit with `BeatAPIMuseImage2Node` (`$0.008`).

## API Contract Guardrails
- **`muse-video-2`** (`POST /v1/videos/tasks`): Accepts `model`, `prompt` (1–5000 chars), `reference_images` (1–10 HTTPS URLs ≤40 MB), `duration` (4–30 integer), `aspect_ratio` (`21:9|16:9|4:3|1:1|3:4|9:16`), `resolution` (`720p`), `callback_url`. Blocks `images`, `reference_videos`, `reference_audios`, `generate_audio`, `seed`, `task_type`.
- **`muse-image-2`** (`POST /v1/images/tasks`): Accepts `model`, `prompt` (1–5000 chars), `images` (1–10 HTTPS URLs ≤40 MB), `aspect_ratio` (`auto|1:1|16:9|9:16|4:3|3:4`), `callback_url`. Blocks `resolution`, `size`, `output_format`, `quality`, `seed`, `background`, `enhance_prompt`, `n`, `reference_images`.

## Running Tests (No ComfyUI Required)

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## License
MIT — see [LICENSE](./LICENSE).
