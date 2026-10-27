"""Gemini backend behaviour that doesn't need network access."""

import threading
import time

import pytest

genai = pytest.importorskip("google.genai")

from vremake.backends.gemini import GeminiBackend  # noqa: E402


class SlowClient:
    """Stands in for genai.Client: slow to build, closed when garbage-collected,
    like the real one (whose __del__ closes the shared HTTP connection)."""

    created = 0

    def __init__(self, *args, **kwargs):
        time.sleep(0.05)   # widen the window two threads can both see "no client yet"
        type(self).created += 1
        self.closed = False

    def __del__(self):
        self.closed = True


def test_parallel_jobs_share_one_client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    monkeypatch.setattr(genai, "Client", SlowClient)
    SlowClient.created = 0
    backend = GeminiBackend(image_model="m", video_model="v")

    workers = 8
    start = threading.Barrier(workers)
    clients = []

    def job():
        start.wait()
        clients.append(backend.client())

    threads = [threading.Thread(target=job) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert SlowClient.created == 1
    assert all(c is clients[0] for c in clients)
    assert not clients[0].closed
