"""Pulling the USB cable while the preview is open (simulated with the mock camera)."""

import threading
import time

API = "/api/v1"


def _wait_for(client, status: str, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"{API}/camera/status").json()
        if body["status"] == status:
            return body
        time.sleep(0.05)
    raise AssertionError(f"camera never reached {status!r}")


def _open_stream(client, kind: str = "rgb") -> dict:
    """Read an MJPEG stream on a thread; report frames seen and when it ended."""
    state = {"frames": 0, "ended_at": None, "status": None}

    def run():
        with client.stream("GET", f"{API}/camera/stream/{kind}") as res:
            state["status"] = res.status_code
            for chunk in res.iter_bytes():
                state["frames"] += chunk.count(b"--frame")
        state["ended_at"] = time.monotonic()

    threading.Thread(target=run, daemon=True).start()
    return state


def test_unplug_ends_stream_and_drops_stale_frames(client):
    camera = client.app.state.camera
    _wait_for(client, "connected")
    epoch = camera.epoch
    rgb = _open_stream(client, "rgb")
    depth = _open_stream(client, "depth")
    time.sleep(0.8)
    assert rgb["status"] == 200 and rgb["frames"] > 0 and depth["frames"] > 0

    try:
        camera.device.plugged = False
        unplugged_at = time.monotonic()
        body = _wait_for(client, "disconnected", timeout=3)
        detected_in = time.monotonic() - unplugged_at

        assert detected_in < 1.5, f"unplug took {detected_in:.2f}s to notice"
        assert "unplugged" in body["message"].lower()
        assert camera.latest() is None and camera.preview_jpeg("rgb") is None
        assert camera.epoch != epoch

        # Both previews close their HTTP response instead of hanging on the last frame.
        deadline = time.monotonic() + 3
        while (rgb["ended_at"] is None or depth["ended_at"] is None) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert rgb["ended_at"] is not None and depth["ended_at"] is not None

        # Nothing serves old data while the cable is out.
        assert client.get(f"{API}/camera/depth", params={"x": 10, "y": 10}).status_code == 503
        assert client.get(f"{API}/camera/stream/rgb").status_code == 503
        assert client.get(f"{API}/camera/options").status_code == 503
    finally:
        camera.device.plugged = True

    # Plugged back in: reconnects by itself, and a new preview streams again.
    _wait_for(client, "connected", timeout=8)
    again = _open_stream(client)
    time.sleep(0.8)
    assert again["frames"] > 0


def test_capture_after_unplug_fails_cleanly(client, project):
    camera = client.app.state.camera
    _wait_for(client, "connected")
    cls = project["classes"][0]
    try:
        camera.device.plugged = False
        _wait_for(client, "disconnected", timeout=3)
        res = client.post(f"{API}/capture", json={"project_id": project["id"], "class_id": cls["id"]})
        assert res.status_code == 503
        assert client.get(f"{API}/history", params={"project_id": project["id"]}).json()["total"] == 0
    finally:
        camera.device.plugged = True
    _wait_for(client, "connected", timeout=8)
