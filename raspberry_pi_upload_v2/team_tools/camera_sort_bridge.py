#!/usr/bin/env python3
"""
camera_sort_bridge.py - use camera/model result as the Arduino D/N input.

This script is for the DM860 sorter Arduino test sketch. It listens to the
Arduino serial output. When IR1 prints OBJECT_DETECTED or TRIGGER, the script
waits for the configured camera delay, captures the current camera frame, crops
the cube ROI, runs the trained model, then sends:

  D\n  defective
  N\n  non-defective

The Arduino queues that decision and sorts when IR2/GATE is reached.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from run_models import (  # noqa: E402
    DEFAULT_MODELS_DIR,
    load_model_for_inference,
    parse_labels,
    predict_image_with_loaded_model,
    resolve_model_path,
    resolve_models_dir,
)

from dataset_capture import (  # noqa: E402
    clamp,
    crop_by_box,
    crop_rgb,
    expand_box,
    normalize_camera_rgb,
)

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Camera Sort Bridge</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; background: #080c14; color: #e2e8f0; font-family: Arial, sans-serif; }
    header {
      padding: 12px 16px;
      background: #0f172a;
      border-bottom: 1px solid #1f2937;
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: center;
    }
    h1 { margin: 0; font-size: 18px; }
    .meta { color: #94a3b8; font-size: 13px; }
    main { height: calc(100vh - 50px); display: flex; align-items: center; justify-content: center; padding: 12px; }
    img { max-width: 100%; max-height: 100%; object-fit: contain; background: #020617; border: 1px solid #1f2937; }
  </style>
</head>
<body>
  <header>
    <h1>Camera Sort Bridge</h1>
    <div class="meta">Yellow box = ROI used for model prediction</div>
  </header>
  <main><img src="/video" alt="live camera"></main>
</body>
</html>
"""


class FrameStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.frame_rgb = None
        self.jpeg = None

    def set(self, frame_rgb, jpeg: bytes | None):
        with self.lock:
            self.frame_rgb = frame_rgb.copy()
            self.jpeg = jpeg

    def get_frame(self):
        with self.lock:
            return None if self.frame_rgb is None else self.frame_rgb.copy()

    def get_jpeg(self):
        with self.lock:
            return self.jpeg


def open_camera(args):
    try:
        from picamera2 import Picamera2
    except Exception as exc:
        raise RuntimeError(f"Picamera2 is required: {exc}") from exc

    camera = Picamera2(camera_num=args.camera_index)
    config = camera.create_video_configuration(
        main={"size": (args.camera_width, args.camera_height), "format": "RGB888"}
    )
    camera.configure(config)
    camera.start()
    time.sleep(args.camera_warmup_sec)
    return camera


def camera_loop(camera, args, store: FrameStore):
    delay = 1.0 / max(args.fps, 1)
    while True:
        frame_rgb = normalize_camera_rgb(
            camera.capture_array(),
            args.color_mode,
            args.swap_red_blue,
        )
        _roi_rgb, crop_box, roi_source = select_roi(frame_rgb, args, for_prediction=False)
        jpeg = make_bridge_preview_jpeg(frame_rgb, crop_box, roi_source, args)
        store.set(frame_rgb, jpeg)
        time.sleep(delay)


def select_roi(frame_rgb, args, for_prediction: bool):
    detected_box = detect_sort_cube_box(frame_rgb, args)
    if detected_box is not None:
        return crop_by_box(frame_rgb, detected_box), detected_box, "auto"

    if args.allow_fixed_roi_fallback:
        roi_rgb, crop_box = crop_rgb(frame_rgb, args.roi_crop, args.roi_center_x, args.roi_center_y)
        return roi_rgb, crop_box, "fixed-fallback"

    h, w = frame_rgb.shape[:2]
    full_frame_box = (0, 0, w, h)
    if for_prediction:
        raise RuntimeError("Cube ROI was not found in the frame")
    return frame_rgb, full_frame_box, "searching"


def wait_for_auto_roi(store: FrameStore, args):
    deadline = time.time() + args.roi_wait_sec
    last_frame = None
    while time.time() <= deadline:
        frame_rgb = store.get_frame()
        if frame_rgb is None:
            time.sleep(0.03)
            continue

        last_frame = frame_rgb
        detected_box = detect_sort_cube_box(frame_rgb, args)
        if detected_box is not None:
            return frame_rgb, crop_by_box(frame_rgb, detected_box), detected_box, "auto"

        time.sleep(args.roi_retry_interval_sec)

    if args.allow_fixed_roi_fallback and last_frame is not None:
        roi_rgb, crop_box = crop_rgb(last_frame, args.roi_crop, args.roi_center_x, args.roi_center_y)
        return last_frame, roi_rgb, crop_box, "fixed-fallback"

    if last_frame is not None and args.save_images:
        debug_dir = args.capture_dir / "debug_no_roi"
        debug_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        debug_path = debug_dir / f"no_roi_{timestamp}.jpg"
        Image.fromarray(last_frame).save(debug_path, quality=95)
        print(f"Saved no-ROI debug frame: {debug_path}")
        debug_mask_path = debug_dir / f"no_roi_mask_{timestamp}.jpg"
        Image.fromarray(make_cube_mask_preview(last_frame, args)).save(debug_mask_path, quality=95)
        print(f"Saved no-ROI mask debug frame: {debug_mask_path}")

    raise RuntimeError(f"Cube ROI was not found within {args.roi_wait_sec:.1f}s")


def detect_sort_cube_box(frame_rgb, args):
    hsv = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2HSV)
    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]

    white_face = ((value > args.cube_value_min) & (saturation < args.cube_saturation_max)).astype("uint8") * 255

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (args.cube_kernel_size, args.cube_kernel_size))
    mask = cv2.morphologyEx(white_face, cv2.MORPH_CLOSE, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    frame_h, frame_w = frame_rgb.shape[:2]
    min_area = frame_h * frame_w * args.cube_min_area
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
        if aspect < args.cube_min_aspect or aspect > args.cube_max_aspect:
            continue

        fill_ratio = area / float(w * h)
        if fill_ratio < args.cube_min_fill:
            continue

        aspect_score = 1.0 / (1.0 + abs(np.log(aspect)))
        score = area * fill_ratio * aspect_score
        if score > best_score:
            best_score = score
            best_box = (x, y, x + w, y + h)

    if best_box is None:
        return None

    return expand_box(best_box, frame_rgb.shape, args.cube_margin)


def make_cube_mask_preview(frame_rgb, args):
    hsv = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2HSV)
    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]
    mask = ((value > args.cube_value_min) & (saturation < args.cube_saturation_max)).astype("uint8") * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (args.cube_kernel_size, args.cube_kernel_size))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask_rgb = cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)
    overlay = cv2.addWeighted(frame_rgb, 0.65, mask_rgb, 0.35, 0)
    return overlay


def make_bridge_preview_jpeg(frame_rgb, crop_box, roi_source: str, args):
    h, w = frame_rgb.shape[:2]
    scale = args.stream_width / float(w)
    stream_height = max(1, int(h * scale))
    preview_rgb = cv2.resize(frame_rgb, (args.stream_width, stream_height), interpolation=cv2.INTER_AREA)

    x1, y1, x2, y2 = crop_box
    sx1, sy1 = int(x1 * scale), int(y1 * scale)
    sx2, sy2 = int(x2 * scale), int(y2 * scale)
    preview_bgr = cv2.cvtColor(preview_rgb, cv2.COLOR_RGB2BGR)

    if roi_source == "auto":
        color = (0, 220, 255)
        label = "AUTO CUBE ROI"
    elif roi_source == "fixed-fallback":
        color = (0, 120, 255)
        label = "FIXED FALLBACK ROI"
    else:
        color = (140, 140, 140)
        label = "SEARCHING FOR CUBE"

    cv2.rectangle(preview_bgr, (sx1, sy1), (sx2, sy2), color, 3)
    cv2.putText(
        preview_bgr,
        label,
        (sx1 + 10, max(32, sy1 + 30)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        color,
        2,
        cv2.LINE_AA,
    )
    ok, encoded = cv2.imencode(".jpg", preview_bgr, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality])
    return encoded.tobytes() if ok else None


def make_handler(store: FrameStore):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *items):
            return

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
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

    return Handler


def open_serial(args):
    try:
        import serial
    except Exception as exc:
        raise RuntimeError("pyserial is required. Install it with: pip install pyserial") from exc

    link = serial.Serial(args.serial_device, args.baud_rate, timeout=args.serial_timeout_sec)
    time.sleep(args.arduino_warmup_sec)
    return link


def send_line(link, text: str) -> None:
    if not text.endswith("\n"):
        text += "\n"
    link.write(text.encode("ascii"))
    link.flush()
    print(f">> {text.strip()}")


def read_line(link) -> str | None:
    raw = link.readline()
    if not raw:
        return None
    line = raw.decode("ascii", errors="replace").strip()
    if line:
        print(f"<< {line}")
    return line or None


def save_capture(args, frame_rgb: np.ndarray, roi_rgb: np.ndarray, result: dict[str, object], decision: str) -> None:
    if not args.save_images:
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    label = "defective" if decision == "D" else "non-defective"
    base_name = f"{timestamp}_{label}_{float(result['score']):.3f}.jpg"

    raw_dir = args.capture_dir / "raw"
    roi_dir = args.capture_dir / "roi"
    raw_dir.mkdir(parents=True, exist_ok=True)
    roi_dir.mkdir(parents=True, exist_ok=True)

    raw_path = raw_dir / base_name
    roi_path = roi_dir / base_name
    Image.fromarray(frame_rgb).save(raw_path, quality=95)
    Image.fromarray(roi_rgb).save(roi_path, quality=95)

    log_path = args.capture_dir / "camera_sort_log.jsonl"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "timestamp": timestamp,
            "decision": decision,
            "label": result["label"],
            "score": result["score"],
            "is_defective": result["is_defective"],
            "model_name": result["model_name"],
            "raw_path": str(raw_path),
            "roi_path": str(roi_path),
        }, sort_keys=True) + "\n")


def inspect_one(store: FrameStore, model, args) -> str:
    if args.capture_delay_sec > 0:
        print(f"Waiting {args.capture_delay_sec:.1f}s before camera capture...")
        time.sleep(args.capture_delay_sec)

    frame_rgb, roi_rgb, _crop_box, roi_source = wait_for_auto_roi(store, args)
    image = Image.fromarray(roi_rgb)
    result = predict_image_with_loaded_model(
        model,
        args.model_name,
        image,
        args.labels,
        args.threshold,
        args.defective_label,
        args.preprocessing,
    )
    decision = "D" if result["is_defective"] else "N"
    print(
        "Prediction: "
        f"label={result['label']} score={float(result['score']):.3f} "
        f"defective={result['is_defective']} roi={roi_source} decision={decision}"
    )
    save_capture(args, frame_rgb, roi_rgb, result, decision)
    return decision


def normalize_args(args):
    args.models_dir = resolve_models_dir(args.models_dir)
    model_path = resolve_model_path(args.models_dir, args.model)
    args.model_name = model_path.name
    args.labels = parse_labels(args.labels)
    args.capture_dir = Path(args.capture_dir).expanduser().resolve()

    args.roi_crop = clamp(args.roi_crop, 0.1, 1.0)
    args.roi_center_x = clamp(args.roi_center_x, 0.0, 1.0)
    args.roi_center_y = clamp(args.roi_center_y, 0.0, 1.0)
    args.cube_margin = clamp(args.cube_margin, 0.0, 3.0)
    args.cube_min_area = clamp(args.cube_min_area, 0.0001, 0.5)
    args.cube_value_min = int(clamp(args.cube_value_min, 0, 255))
    args.cube_saturation_max = int(clamp(args.cube_saturation_max, 0, 255))
    args.cube_kernel_size = int(clamp(args.cube_kernel_size, 3, 101))
    if args.cube_kernel_size % 2 == 0:
        args.cube_kernel_size += 1
    args.cube_min_fill = clamp(args.cube_min_fill, 0.01, 1.0)
    args.jpeg_quality = int(clamp(args.jpeg_quality, 40, 95))
    return model_path


def parse_args():
    parser = argparse.ArgumentParser(description="Send camera model decisions to Arduino as D/N")
    parser.add_argument("--serial-device", default="/dev/ttyUSB0")
    parser.add_argument("--baud-rate", type=int, default=115200)
    parser.add_argument("--serial-timeout-sec", type=float, default=0.1)
    parser.add_argument("--arduino-warmup-sec", type=float, default=2.0)

    parser.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR))
    parser.add_argument("--model", default="archive.pt")
    parser.add_argument("--labels", default="defective,non-defective")
    parser.add_argument("--defective-label", default="defective")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--preprocessing", default="none", choices=("none", "rescale_1_255", "mobilenet_v2"))

    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--camera-width", type=int, default=3280)
    parser.add_argument("--camera-height", type=int, default=2464)
    parser.add_argument("--camera-warmup-sec", type=float, default=0.5)
    parser.add_argument("--capture-delay-sec", type=float, default=3.0)
    parser.add_argument("--color-mode", choices=("rgb", "bgr"), default="bgr")
    parser.add_argument("--swap-red-blue", action="store_true")
    parser.add_argument("--roi-crop", type=float, default=0.45)
    parser.add_argument("--roi-center-x", type=float, default=0.35)
    parser.add_argument("--roi-center-y", type=float, default=0.65)
    parser.add_argument("--allow-fixed-roi-fallback", action="store_true")
    parser.add_argument("--cube-margin", type=float, default=0.25)
    parser.add_argument("--cube-min-area", type=float, default=0.001)
    parser.add_argument("--cube-value-min", type=int, default=100)
    parser.add_argument("--cube-saturation-max", type=int, default=130)
    parser.add_argument("--cube-kernel-size", type=int, default=21)
    parser.add_argument("--cube-min-aspect", type=float, default=0.45)
    parser.add_argument("--cube-max-aspect", type=float, default=2.2)
    parser.add_argument("--cube-min-fill", type=float, default=0.25)
    parser.add_argument("--roi-wait-sec", type=float, default=1.2)
    parser.add_argument("--roi-retry-interval-sec", type=float, default=0.08)
    parser.add_argument("--no-cube-decision", choices=("D", "N"), default=None)
    parser.add_argument("--stream-width", type=int, default=1280)
    parser.add_argument("--jpeg-quality", type=int, default=82)
    parser.add_argument("--fps", type=int, default=6)
    parser.add_argument("--preview-port", type=int, default=8093)
    parser.add_argument("--no-preview", dest="preview", action="store_false")

    parser.add_argument("--capture-dir", default=str(PROJECT_DIR / "captures" / "camera_sort_bridge"))
    parser.add_argument("--no-save-images", dest="save_images", action="store_false")
    parser.set_defaults(save_images=True, preview=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    camera = None
    server = None
    serial_link = None
    try:
        model_path = normalize_args(args)
        model = load_model_for_inference(model_path)
        camera = open_camera(args)
        store = FrameStore()
        threading.Thread(target=camera_loop, args=(camera, args, store), daemon=True).start()
        if args.preview:
            server = ThreadingHTTPServer(("0.0.0.0", args.preview_port), make_handler(store))
            threading.Thread(target=server.serve_forever, daemon=True).start()
        serial_link = open_serial(args)
    except Exception as exc:
        print(f"Startup error: {exc}", file=sys.stderr)
        if server is not None:
            server.server_close()
        if camera is not None:
            camera.stop()
            camera.close()
        return 1

    print("=" * 64)
    print("Camera sort bridge running")
    print(f"Serial  : {args.serial_device} @ {args.baud_rate}")
    print(f"Model   : {model_path}")
    print(f"Camera  : {args.camera_width}x{args.camera_height}, color={args.color_mode}")
    print(f"ROI     : auto cube detection, fixed fallback={args.allow_fixed_roi_fallback}")
    if args.preview:
        print(f"Preview : http://127.0.0.1:{args.preview_port} or http://<PI_IP>:{args.preview_port}")
    print("Waiting for Arduino OBJECT_DETECTED/TRIGGER. Press Ctrl+C to stop.")
    print("=" * 64)

    try:
        while True:
            line = read_line(serial_link)
            if line is None:
                continue

            if line in {"OBJECT_DETECTED", "TRIGGER"}:
                try:
                    decision = inspect_one(store, model, args)
                    send_line(serial_link, decision)
                except Exception as exc:
                    print(f"Inspection error: {exc}", file=sys.stderr)
                    if args.no_cube_decision:
                        print(f"No cube ROI found; sending default decision {args.no_cube_decision}")
                        send_line(serial_link, args.no_cube_decision)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if serial_link is not None:
            serial_link.close()
        if server is not None:
            server.server_close()
        if camera is not None:
            camera.stop()
            camera.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
