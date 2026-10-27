"""Google Gemini backend: Gemini 3 Pro Image for stills, Gemini Omni Flash for clips.

Auth: GEMINI_API_KEY (or GOOGLE_API_KEY). Stills also work on Vertex AI with
GOOGLE_GENAI_USE_VERTEXAI=true, GOOGLE_CLOUD_PROJECT and GOOGLE_CLOUD_LOCATION.
"""

from __future__ import annotations

import base64
import io
import os
import threading
import time
from pathlib import Path

from . import BackendError

MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _mime(path: Path) -> str:
    return MIME.get(path.suffix.lower(), "image/png")


def _field(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


class GeminiBackend:
    def __init__(self, image_model: str, video_model: str):
        self.image_model = image_model
        self.video_model = video_model
        self._client = None
        # Stills and clips run in parallel threads that share one client. Without the lock two
        # threads can each build a client; the one overwritten is garbage-collected, and
        # genai.Client.__del__ closes the HTTP connection the other thread is still using
        # ("Cannot send a request, as the client has been closed").
        self._lock = threading.Lock()

    def client(self, allow_vertex: bool = True):
        with self._lock:
            if self._client is None:
                self._client = self._build_client()
            client = self._client
        if not allow_vertex and getattr(client, "vertexai", False):
            raise BackendError("video generation needs the Gemini API; unset GOOGLE_GENAI_USE_VERTEXAI")
        return client

    def _build_client(self):
        try:
            from google import genai
        except ImportError as exc:
            raise BackendError("google-genai is not installed: pip install google-genai") from exc
        if os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("true", "1", "yes"):
            project = os.environ.get("GOOGLE_CLOUD_PROJECT")
            if not project:
                raise BackendError("GOOGLE_GENAI_USE_VERTEXAI is set but GOOGLE_CLOUD_PROJECT is not")
            return genai.Client(vertexai=True, project=project,
                                location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"))
        if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            raise BackendError("GEMINI_API_KEY is not set (get one at https://aistudio.google.com/apikey)")
        return genai.Client()

    # -- stills ----------------------------------------------------------------------

    def generate_image(self, prompt, images, out, *, aspect_ratio, size, pose_ref=None):
        from google.genai import types
        from PIL import Image

        refs = list(images) + ([pose_ref] if pose_ref else [])
        contents = [prompt] + [types.Part.from_bytes(data=Path(p).read_bytes(), mime_type=_mime(Path(p)))
                               for p in refs]
        response = self.client().models.generate_content(
            model=self.image_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=aspect_ratio, image_size=size),
            ),
        )
        for part in response.parts or []:
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                Image.open(io.BytesIO(inline.data)).save(out, format="PNG")
                return
        raise BackendError(f"no image returned (prompt_feedback={getattr(response, 'prompt_feedback', None)!r})")

    # -- clips -----------------------------------------------------------------------

    def generate_video(self, prompt, images, out, *, aspect_ratio, resolution):
        client = self.client(allow_vertex=False)
        parts = [{"type": "image", "data": base64.b64encode(Path(p).read_bytes()).decode("ascii"),
                  "mime_type": _mime(Path(p))} for p in images]
        parts.append({"type": "text", "text": prompt})
        response_format = {"type": "video", "aspect_ratio": aspect_ratio, "resolution": resolution}
        if resolution in ("1080p", "4k"):
            response_format["delivery"] = "uri"   # exceeds the inline size limit
        interaction = client.interactions.create(
            model=self.video_model, input=parts, response_format=response_format)
        video = getattr(interaction, "output_video", None)
        if video is None:
            raise BackendError(f"no video returned: {interaction!r}"[:1500])
        self._save_video(client, video, Path(out))
        return getattr(interaction, "id", None)

    @staticmethod
    def _save_video(client, video, out: Path) -> None:
        data = _field(video, "data")
        if data:
            out.write_bytes(base64.b64decode(data) if isinstance(data, str) else data)
            return
        uri = _field(video, "uri")
        if not uri:
            raise BackendError("video response had neither data nor uri")
        name = "files/" + uri.rstrip("/").split("/files/")[-1].split(":")[0]
        for _ in range(120):
            f = client.files.get(name=name)
            state = str(getattr(f, "state", "")).upper()
            if "ACTIVE" in state:
                out.write_bytes(client.files.download(file=f))
                return
            if "FAILED" in state:
                raise BackendError(f"video processing failed: {f!r}")
            time.sleep(5)
        raise BackendError(f"timed out waiting for {name}")
