#!/usr/bin/env python3
"""
camera_viewer.py - Raspberry Pi camera-only live viewer.

This script does not load the AI model and does not use Arduino serial.
Use it to check camera framing, distance, color, and visible area.
"""

from __future__ import annotations

import argparse
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Camera Viewer</title>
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
      font-weight: 700;
    }
    .meta {
      color: #94a3b8;
      font-size: 13px;
    }
    main {
      padding: 18px;
      max-width: 1400px;
      margin: 0 auto;
    }
    .viewer {
      width: 100%;
      height: calc(100vh - 110px);
      min-height: 360px;
      background: #020617;
      border: 1px solid #1f2937;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
  </style>
</head>
<body>
  <header>
    <h1>Camera Viewer</h1>
    <div class="meta">Live camera only - no AI, no Arduino</div>
  </header>
  <main>
    <div class="viewer">
      <img src="/video" alt="Live camera feed">
    </div>
  </main>
</body>
</html>
"""


class Picamera2Source:
    def __init__(self, width: int, height: int, color_mode: str):
        from picamera2 import Picamera2

        self.color_mode = color_mode
        self.camera = Picamera2()
        config = self.camera.create_video_configuration(
            main={"size": (width, height), "format": "RGB888"}
        )
        self.camera.configure(config)
        self.camera.start()

    def read(self):
        frame_rgb = self.camera.capture_array()
        if self.color_mode == "rgb":
            frame = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        else:
            frame = frame_rgb
        return True, frame

    def release(self):
        self.camera.stop()
        self.camera.close()


class OpenCvSource:
    def __init__(self, index: int, width: int, height: int):
        self.camera = cv2.VideoCapture(index)
        self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        if not self.camera.isOpened():
            raise RuntimeError(f"OpenCV camera index {index} could not be opened")

    def read(self):
        return self.camera.read()

    def release(self):
        self.camera.release()


class FrameStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.jpeg: bytes | None = None
        self.error: str | None = None

    def set_frame(self, jpeg: bytes):
        with self.lock:
            self.jpeg = jpeg
            self.error = None

    def set_error(self, error: str):
        with self.lock:
            self.error = error

    def get_frame(self) -> bytes | None:
        with self.lock:
            return self.jpeg


def camera_loop(source, store: FrameStore, fps: int):
    delay = 1.0 / max(fps, 1)
    while True:
        try:
            ok, frame = source.read()
            if not ok:
                store.set_error("camera read failed")
                time.sleep(0.5)
                continue

            ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok:
                store.set_frame(encoded.tobytes())
        except Exception as exc:
            store.set_error(str(exc))
            time.sleep(1.0)
        time.sleep(delay)


def make_handler(store: FrameStore):
    class CameraHandler(BaseHTTPRequestHandler):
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

            if self.path == "/snapshot":
                jpeg = store.get_frame()
                if jpeg is None:
                    self.send_response(503)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.end_headers()
                self.wfile.write(jpeg)
                return

            if self.path == "/video":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        jpeg = store.get_frame()
                        if jpeg is None:
                            time.sleep(0.05)
                            continue
                        self.wfile.write(
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                        )
                        time.sleep(0.03)
                except (BrokenPipeError, ConnectionResetError):
                    return

            self.send_response(404)
            self.end_headers()

    return CameraHandler


def parse_args():
    parser = argparse.ArgumentParser(description="Camera-only localhost live viewer")
    parser.add_argument("--camera-source", choices=("picamera2", "opencv"), default="picamera2")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--camera-width", type=int, default=3280)
    parser.add_argument("--camera-height", type=int, default=2464)
    parser.add_argument("--color-mode", choices=("bgr", "rgb"), default="rgb")
    parser.add_argument("--fps", type=int, default=20)
    parser.add_argument("--port", type=int, default=8090)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    store = FrameStore()

    try:
        if args.camera_source == "picamera2":
            source = Picamera2Source(args.camera_width, args.camera_height, args.color_mode)
        else:
            source = OpenCvSource(args.camera_index, args.camera_width, args.camera_height)
    except Exception as exc:
        print(f"[Camera] Could not open camera: {exc}")
        print("[Camera] Check: rpicam-hello --list-cameras")
        return 1

    thread = threading.Thread(target=camera_loop, args=(source, store, args.fps), daemon=True)
    thread.start()

    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(store))
    print("=" * 58)
    print("Camera-only live viewer")
    print(f"Resolution : {args.camera_width}x{args.camera_height}")
    print(f"Source     : {args.camera_source}")
    print(f"Color mode : {args.color_mode}")
    print(f"Local URL  : http://127.0.0.1:{args.port}")
    print(f"Pi URL     : http://<PI_IP>:{args.port}")
    print("=" * 58)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        source.release()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
