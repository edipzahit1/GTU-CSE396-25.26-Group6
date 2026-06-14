#!/usr/bin/env python3
"""
full_sensor_test.py - Camera Module v2 full-frame / crop test.

Use this to check whether Picamera2 is showing the full sensor or applying
digital crop/zoom. It draws a green border around the captured frame and prints
ScalerCrop metadata.
"""

from __future__ import annotations

import argparse
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
from picamera2 import Picamera2


FULL_SENSOR_SIZE = (3280, 2464)


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Full Sensor Camera Test</title>
  <style>
    html, body {
      margin: 0;
      min-height: 100%;
      background: #080c14;
      color: #e2e8f0;
      font-family: Arial, sans-serif;
    }
    header {
      padding: 14px 20px;
      border-bottom: 1px solid #1f2937;
      background: #0f172a;
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: center;
    }
    h1 {
      font-size: 18px;
      margin: 0;
    }
    .meta {
      color: #94a3b8;
      font-size: 13px;
    }
    main {
      height: calc(100vh - 55px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 12px;
    }
    img {
      max-width: 100%;
      max-height: 100%;
      object-fit: contain;
      border: 1px solid #1f2937;
      background: #020617;
    }
  </style>
</head>
<body>
  <header>
    <h1>Full Sensor Camera Test</h1>
    <div class="meta">Green border = complete captured frame</div>
  </header>
  <main>
    <img src="/video" alt="Full sensor live feed">
  </main>
</body>
</html>
"""


class FrameStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.jpeg: bytes | None = None

    def set(self, jpeg: bytes):
        with self.lock:
            self.jpeg = jpeg

    def get(self) -> bytes | None:
        with self.lock:
            return self.jpeg


def draw_overlay(frame, scaler_crop):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (w - 1, h - 1), (0, 255, 0), 8)
    cv2.putText(
        frame,
        f"Resolution: {w}x{h}",
        (30, 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.4,
        (0, 255, 0),
        3,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"ScalerCrop: {scaler_crop}",
        (30, 125),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.1,
        (0, 255, 0),
        3,
        cv2.LINE_AA,
    )
    return frame


def open_camera(width: int, height: int):
    camera = Picamera2()
    config = camera.create_preview_configuration(
        main={"size": (width, height), "format": "RGB888"}
    )
    camera.configure(config)
    camera.start()
    time.sleep(0.5)
    return camera


def print_scaler_crop(camera):
    metadata = camera.capture_metadata()
    scaler_crop = metadata.get("ScalerCrop")
    print(f"ScalerCrop: {scaler_crop}")
    if scaler_crop:
        if tuple(scaler_crop) == (0, 0, FULL_SENSOR_SIZE[0], FULL_SENSOR_SIZE[1]):
            print("Crop status: full sensor, no digital zoom")
        else:
            print("Crop status: cropped or sensor mode scaled")
    return scaler_crop


def window_mode(camera):
    print("Window mode: press q to stop")
    while True:
        frame = camera.capture_array()
        scaler_crop = camera.capture_metadata().get("ScalerCrop")
        frame = draw_overlay(frame, scaler_crop)
        cv2.imshow("Full Camera View", frame)
        if cv2.waitKey(1) == ord("q"):
            break
    cv2.destroyAllWindows()


def stream_loop(camera, store: FrameStore, fps: int):
    delay = 1.0 / max(fps, 1)
    while True:
        frame = camera.capture_array()
        scaler_crop = camera.capture_metadata().get("ScalerCrop")
        frame = draw_overlay(frame, scaler_crop)
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ok:
            store.set(jpeg.tobytes())
        time.sleep(delay)


def make_handler(store: FrameStore):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if self.path == "/video":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        jpeg = store.get()
                        if jpeg is None:
                            time.sleep(0.05)
                            continue
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                        )
                        time.sleep(0.03)
                except (BrokenPipeError, ConnectionResetError):
                    return

            self.send_response(404)
            self.end_headers()

    return Handler


def parse_args():
    parser = argparse.ArgumentParser(description="Test full sensor view and ScalerCrop")
    parser.add_argument("--mode", choices=("web", "window", "metadata"), default="web")
    parser.add_argument("--camera-width", type=int, default=FULL_SENSOR_SIZE[0])
    parser.add_argument("--camera-height", type=int, default=FULL_SENSOR_SIZE[1])
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--fps", type=int, default=8)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        camera = open_camera(args.camera_width, args.camera_height)
    except Exception as exc:
        print(f"Could not open Picamera2: {exc}")
        print("Check camera detection with: rpicam-hello --list-cameras")
        return 1

    try:
        print_scaler_crop(camera)

        if args.mode == "metadata":
            return 0

        if args.mode == "window":
            window_mode(camera)
            return 0

        store = FrameStore()
        threading.Thread(target=stream_loop, args=(camera, store, args.fps), daemon=True).start()
        server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(store))
        print("=" * 60)
        print("Full sensor camera test")
        print(f"Resolution : {args.camera_width}x{args.camera_height}")
        print(f"Local URL  : http://127.0.0.1:{args.port}")
        print(f"Pi URL     : http://<PI_IP>:{args.port}")
        print("=" * 60)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        camera.stop()
        camera.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
