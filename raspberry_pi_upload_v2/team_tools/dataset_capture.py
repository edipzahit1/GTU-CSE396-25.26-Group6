#!/usr/bin/env python3
"""
dataset_capture.py - camera dataset collection tool.

Use this on the Raspberry Pi to collect new defective and non-defective images
from the real project camera position, lighting, belt, and object distance.

It saves:
  dataset_new/raw/<label>/...jpg  - full camera frame
  dataset_new/roi/<label>/...jpg  - same ROI crop used for model training/inference
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
from PIL import Image


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATASET_DIR = PROJECT_DIR.parent / "dataset_new"
LABELS = ("defective", "non-defective")


HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Dataset Capture</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #080c14;
      color: #e2e8f0;
      font-family: Arial, sans-serif;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 14px 18px;
      background: #0f172a;
      border-bottom: 1px solid #1f2937;
    }
    h1 { margin: 0; font-size: 18px; }
    .counts { color: #94a3b8; font-size: 14px; }
    main {
      display: grid;
      grid-template-columns: 1fr 280px;
      gap: 16px;
      padding: 16px;
      height: calc(100vh - 57px);
    }
    .viewer {
      min-height: 360px;
      background: #020617;
      border: 1px solid #1f2937;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .viewer img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .panel {
      border: 1px solid #1f2937;
      background: #0d1526;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .segmented {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }
    button {
      width: 100%;
      border: 0;
      padding: 16px 14px;
      color: white;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
    }
    button.defective { background: #b91c1c; }
    button.nondefective { background: #15803d; }
    button.mode {
      background: #334155;
      font-size: 14px;
      padding: 11px 10px;
    }
    button.mode.active { background: #2563eb; }
    button:active { transform: translateY(1px); }
    .status {
      min-height: 52px;
      padding: 12px;
      background: #020617;
      border: 1px solid #1f2937;
      color: #cbd5e1;
      font-size: 13px;
      line-height: 1.45;
      word-break: break-word;
    }
    .small {
      color: #64748b;
      font-size: 12px;
      line-height: 1.45;
    }
    code { color: #93c5fd; }
  </style>
</head>
<body>
  <header>
    <h1>Dataset Capture</h1>
    <div class="counts" id="counts">Loading counts...</div>
  </header>
  <main>
    <div class="viewer">
      <img src="/video" alt="live camera">
    </div>
    <div class="panel">
      <button class="defective" onclick="captureLabel('defective')">Save Defective</button>
      <button class="nondefective" onclick="captureLabel('non-defective')">Save Non-Defective</button>
      <div class="segmented">
        <button class="mode" id="mode-rgb" onclick="setColorMode('rgb')">RGB</button>
        <button class="mode" id="mode-bgr" onclick="setColorMode('bgr')">BGR</button>
      </div>
      <div class="status" id="status">Ready.</div>
      <div class="small">
        The yellow box is the ROI crop saved for model training.
        Use <code>D</code> for defective and <code>N</code> for non-defective.
      </div>
    </div>
  </main>
<script>
async function refreshStats() {
  const response = await fetch('/stats');
  const data = await response.json();
  document.getElementById('counts').textContent =
    `defective: ${data.counts.defective} | non-defective: ${data.counts["non-defective"]} | color: ${data.color_mode}`;
  document.getElementById('mode-rgb').classList.toggle('active', data.color_mode === 'rgb');
  document.getElementById('mode-bgr').classList.toggle('active', data.color_mode === 'bgr');
}

async function captureLabel(label) {
  const status = document.getElementById('status');
  status.textContent = `Saving ${label}...`;
  const response = await fetch(`/capture?label=${encodeURIComponent(label)}`, { method: 'POST' });
  const data = await response.json();
  if (!response.ok) {
    status.textContent = data.error || 'Capture failed';
    return;
  }
    status.textContent = `Saved ${label} (${data.roi_source})\\nROI: ${data.roi_path}`;
  refreshStats();
}

async function setColorMode(mode) {
  const status = document.getElementById('status');
  const response = await fetch(`/color?mode=${encodeURIComponent(mode)}`, { method: 'POST' });
  const data = await response.json();
  if (!response.ok) {
    status.textContent = data.error || 'Color change failed';
    return;
  }
  status.textContent = `Color mode changed to ${data.color_mode}. Check red/blue before saving.`;
  refreshStats();
}

document.addEventListener('keydown', (event) => {
  if (event.key.toLowerCase() === 'd') captureLabel('defective');
  if (event.key.toLowerCase() === 'n') captureLabel('non-defective');
});

refreshStats();
setInterval(refreshStats, 3000);
</script>
</body>
</html>
"""


class FrameStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.frame_rgb = None
        self.jpeg = None

    def set(self, frame_rgb, jpeg: bytes):
        with self.lock:
            self.frame_rgb = frame_rgb.copy()
            self.jpeg = jpeg

    def get_frame(self):
        with self.lock:
            return None if self.frame_rgb is None else self.frame_rgb.copy()

    def get_jpeg(self):
        with self.lock:
            return self.jpeg


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def normalize_camera_rgb(frame, color_mode: str, swap_red_blue: bool):
    """Return RGB pixels for preview and saved images."""
    if color_mode == "bgr" or swap_red_blue:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    return frame


def crop_rgb(frame_rgb, ratio: float, center_x: float, center_y: float):
    if ratio >= 1.0:
        h, w = frame_rgb.shape[:2]
        return frame_rgb, (0, 0, w, h)

    h, w = frame_rgb.shape[:2]
    crop_w = max(1, int(w * ratio))
    crop_h = max(1, int(h * ratio))
    cx = int(w * center_x)
    cy = int(h * center_y)
    x1 = max(0, min(w - crop_w, cx - crop_w // 2))
    y1 = max(0, min(h - crop_h, cy - crop_h // 2))
    x2 = min(w, x1 + crop_w)
    y2 = min(h, y1 + crop_h)
    return frame_rgb[y1:y2, x1:x2], (x1, y1, x2, y2)


def expand_box(box, frame_shape, margin_ratio: float):
    x1, y1, x2, y2 = box
    frame_h, frame_w = frame_shape[:2]
    box_w = x2 - x1
    box_h = y2 - y1
    center_x = (x1 + x2) // 2
    center_y = (y1 + y2) // 2
    side = int(max(box_w, box_h) * (1.0 + 2.0 * margin_ratio))
    side = max(side, box_w, box_h)
    half = side // 2
    return (
        max(0, center_x - half),
        max(0, center_y - half),
        min(frame_w, center_x + half),
        min(frame_h, center_y + half),
    )


def crop_by_box(frame_rgb, box):
    x1, y1, x2, y2 = box
    return frame_rgb[y1:y2, x1:x2]


def detect_cube_box(frame_rgb, min_area_ratio: float, margin_ratio: float):
    hsv = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2HSV)
    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]

    mask = ((value > 145) & (saturation < 115)).astype("uint8") * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    frame_h, frame_w = frame_rgb.shape[:2]
    frame_area = frame_h * frame_w
    min_area = frame_area * min_area_ratio
    best_box = None
    best_score = 0.0

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_area:
            continue

        x, y, w, h = cv2.boundingRect(contour)
        if w <= 0 or h <= 0:
            continue

        aspect = w / float(h)
        if aspect < 0.35 or aspect > 2.8:
            continue

        fill_ratio = area / float(w * h)
        if fill_ratio < 0.12:
            continue

        aspect_penalty = 1.0 / (1.0 + abs(np.log(aspect)))
        score = area * aspect_penalty * fill_ratio
        if score > best_score:
            best_score = score
            best_box = (x, y, x + w, y + h)

    if best_box is None:
        return None

    return expand_box(best_box, frame_rgb.shape, margin_ratio)


def get_roi(frame_rgb, args):
    if args.auto_detect_cube:
        detected_box = detect_cube_box(frame_rgb, args.cube_min_area, args.cube_margin)
        if detected_box is not None:
            return crop_by_box(frame_rgb, detected_box), detected_box, "auto"

    roi_rgb, crop_box = crop_rgb(frame_rgb, args.roi_crop, args.roi_center_x, args.roi_center_y)
    return roi_rgb, crop_box, "fixed"


def make_preview_jpeg(frame_rgb, crop_box, roi_source: str, args):
    h, w = frame_rgb.shape[:2]
    scale = args.stream_width / float(w)
    stream_height = max(1, int(h * scale))
    preview_rgb = cv2.resize(frame_rgb, (args.stream_width, stream_height), interpolation=cv2.INTER_AREA)

    x1, y1, x2, y2 = crop_box
    sx1, sy1 = int(x1 * scale), int(y1 * scale)
    sx2, sy2 = int(x2 * scale), int(y2 * scale)
    preview_bgr = cv2.cvtColor(preview_rgb, cv2.COLOR_RGB2BGR)
    cv2.rectangle(preview_bgr, (sx1, sy1), (sx2, sy2), (0, 220, 255), 3)
    label = "CUBE ROI" if roi_source == "auto" else "FIXED ROI"
    cv2.putText(
        preview_bgr,
        label,
        (sx1 + 10, max(32, sy1 + 30)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 220, 255),
        2,
        cv2.LINE_AA,
    )
    color_text = f"active color mode: {args.color_mode}"
    cv2.putText(
        preview_bgr,
        color_text,
        (20, preview_bgr.shape[0] - 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        (0, 220, 255),
        2,
        cv2.LINE_AA,
    )
    ok, encoded = cv2.imencode(".jpg", preview_bgr, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality])
    return encoded.tobytes() if ok else None


def camera_loop(args, store: FrameStore):
    from picamera2 import Picamera2

    camera = Picamera2()
    config = camera.create_video_configuration(
        main={"size": (args.camera_width, args.camera_height), "format": "RGB888"}
    )
    camera.configure(config)
    camera.start()
    delay = 1.0 / max(args.fps, 1)

    print(f"[Camera] Started {args.camera_width}x{args.camera_height}")
    try:
        while True:
            frame_rgb = normalize_camera_rgb(
                camera.capture_array(),
                args.color_mode,
                args.swap_red_blue,
            )
            _, crop_box, roi_source = get_roi(frame_rgb, args)
            jpeg = make_preview_jpeg(
                frame_rgb,
                crop_box,
                roi_source,
                args,
            )
            if jpeg is not None:
                store.set(frame_rgb, jpeg)
            time.sleep(delay)
    finally:
        camera.stop()
        camera.close()


def ensure_dataset_dirs(dataset_dir: Path):
    for group in ("raw", "roi"):
        for label in LABELS:
            (dataset_dir / group / label).mkdir(parents=True, exist_ok=True)


def count_images(dataset_dir: Path) -> dict[str, int]:
    counts = {}
    for label in LABELS:
        folder = dataset_dir / "roi" / label
        counts[label] = len(list(folder.glob("*.jpg"))) if folder.exists() else 0
    return counts


def save_capture(args, store: FrameStore, label: str):
    if label not in LABELS:
        raise ValueError(f"Unsupported label: {label}")

    frame_rgb = store.get_frame()
    if frame_rgb is None:
        raise RuntimeError("Camera frame is not ready yet")

    roi_rgb, crop_box, roi_source = get_roi(frame_rgb, args)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    base_name = f"{label.replace('-', '_')}_{timestamp}.jpg"

    raw_path = args.dataset_dir / "raw" / label / base_name
    roi_path = args.dataset_dir / "roi" / label / base_name
    Image.fromarray(frame_rgb).save(raw_path, quality=95)
    Image.fromarray(roi_rgb).save(roi_path, quality=95)

    metadata_path = args.dataset_dir / "metadata.jsonl"
    with metadata_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps({
            "timestamp": timestamp,
            "label": label,
            "raw_path": str(raw_path),
            "roi_path": str(roi_path),
            "camera_width": args.camera_width,
            "camera_height": args.camera_height,
            "color_mode": args.color_mode,
            "swap_red_blue": args.swap_red_blue,
            "roi_crop": args.roi_crop,
            "roi_center_x": args.roi_center_x,
            "roi_center_y": args.roi_center_y,
            "auto_detect_cube": args.auto_detect_cube,
            "roi_source": roi_source,
            "cube_margin": args.cube_margin,
            "cube_min_area": args.cube_min_area,
            "crop_box": crop_box,
        }) + "\n")

    return raw_path, roi_path, roi_source


def make_handler(args, store: FrameStore):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *items):
            return

        def send_json(self, status: int, payload: dict):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)

            if parsed.path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/stats":
                self.send_json(200, {
                    "counts": count_images(args.dataset_dir),
                    "color_mode": args.color_mode,
                    "swap_red_blue": args.swap_red_blue,
                })
                return

            if parsed.path == "/video":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        jpeg = store.get_jpeg()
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

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != "/capture":
                if parsed.path == "/color":
                    mode = parse_qs(parsed.query).get("mode", [""])[0]
                    if mode not in ("rgb", "bgr"):
                        self.send_json(400, {"error": "mode must be rgb or bgr"})
                        return

                    args.color_mode = mode
                    print(f"[Color] Active color mode changed to {mode}")
                    self.send_json(200, {"color_mode": args.color_mode})
                    return

                self.send_response(404)
                self.end_headers()
                return

            label = parse_qs(parsed.query).get("label", [""])[0]
            try:
                raw_path, roi_path, roi_source = save_capture(args, store, label)
            except Exception as exc:
                self.send_json(400, {"error": str(exc)})
                return

            print(f"[Saved] {label} ({roi_source}): {roi_path}")
            self.send_json(200, {
                "label": label,
                "roi_source": roi_source,
                "raw_path": str(raw_path),
                "roi_path": str(roi_path),
                "color_mode": args.color_mode,
                "counts": count_images(args.dataset_dir),
            })

    return Handler


def parse_args():
    parser = argparse.ArgumentParser(description="Collect defective/non-defective camera dataset")
    parser.add_argument("--dataset-dir", default=str(DEFAULT_DATASET_DIR))
    parser.add_argument("--camera-width", type=int, default=3280)
    parser.add_argument("--camera-height", type=int, default=2464)
    parser.add_argument("--color-mode", choices=("rgb", "bgr"), default="bgr")
    parser.add_argument("--swap-red-blue", action="store_true")
    parser.add_argument("--roi-crop", type=float, default=0.45)
    parser.add_argument("--roi-center-x", type=float, default=0.35)
    parser.add_argument("--roi-center-y", type=float, default=0.65)
    parser.add_argument("--disable-auto-detect-cube", action="store_true")
    parser.add_argument("--cube-margin", type=float, default=0.25)
    parser.add_argument("--cube-min-area", type=float, default=0.003)
    parser.add_argument("--stream-width", type=int, default=1280)
    parser.add_argument("--jpeg-quality", type=int, default=82)
    parser.add_argument("--fps", type=int, default=6)
    parser.add_argument("--port", type=int, default=8092)
    args = parser.parse_args()

    args.dataset_dir = Path(args.dataset_dir).expanduser().resolve()
    args.roi_crop = clamp(args.roi_crop, 0.1, 1.0)
    args.roi_center_x = clamp(args.roi_center_x, 0.0, 1.0)
    args.roi_center_y = clamp(args.roi_center_y, 0.0, 1.0)
    args.auto_detect_cube = not args.disable_auto_detect_cube
    args.cube_margin = clamp(args.cube_margin, 0.0, 3.0)
    args.cube_min_area = clamp(args.cube_min_area, 0.0001, 0.5)
    args.jpeg_quality = int(clamp(args.jpeg_quality, 40, 95))
    return args


def main() -> int:
    args = parse_args()
    ensure_dataset_dirs(args.dataset_dir)

    store = FrameStore()
    thread = threading.Thread(target=camera_loop, args=(args, store), daemon=True)
    thread.start()

    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(args, store))
    print("=" * 64)
    print("Dataset capture tool")
    print(f"Dataset dir : {args.dataset_dir}")
    print(f"Camera      : {args.camera_width}x{args.camera_height}")
    print(f"Color mode  : {args.color_mode}")
    print(f"Swap R/B    : {args.swap_red_blue}")
    print(f"ROI         : auto={args.auto_detect_cube} fixed_crop={args.roi_crop:.2f} center=({args.roi_center_x:.2f},{args.roi_center_y:.2f})")
    print(f"Cube detect : margin={args.cube_margin:.2f} min_area={args.cube_min_area:.4f}")
    print(f"Local URL   : http://127.0.0.1:{args.port}")
    print(f"Pi URL      : http://<PI_IP>:{args.port}")
    print("=" * 64)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
