"""
webcam_web.py — Küp Kalite Kontrol Web Arayüzü
------------------------------------------------
Flask backend + web dashboard.
Analiz sonuçları hem SSE ile tarayıcıya push edilir hem de
Node.js backend'e (port 3000) POST edilerek React dashboard'a iletilir.

Çalışma modu: TAMAMEN OTOMATİK
  Arduino'daki IR sensör ürünü algılayınca "TRIGGER\\n" gönderir.
  Bu mesaj alınınca frame otomatik yakalanır, model analiz eder,
  sonuç SSE (Server-Sent Events) ile tarayıcıya anlık push edilir.

  GET  /           → Dashboard HTML
  GET  /events     → SSE stream (anlık sonuç push)
  GET  /stats      → JSON istatistikler
  GET  /video_feed → Canlı MJPEG stream

CSE396 - Group 6
"""

import cv2
import sys
import time
import json
import queue
import base64
import argparse
import threading
import numpy as np
from pathlib import Path
from datetime import datetime
from flask import Flask, Response, jsonify, render_template_string

PROJECT_DIR = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(PROJECT_DIR))

from run_models import load_model_for_inference, predict_image_with_loaded_model

try:
    import requests as http_requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    print("[Backend] requests kurulu degil. Kurmak icin: pip install requests")

try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False
    print("[Serial] pyserial kurulu degil. Kurmak icin: pip install pyserial")

# ─── CONFIG ──────────────────────────────────────────────────────────────────
MODEL_PATH   = str(PROJECT_DIR / "models" / "cup_defect.keras")
IMAGE_SIZE   = (224, 224)
FLASK_HOST   = "0.0.0.0"
FLASK_PORT   = 5000
CLASS_LABELS = ("defective", "non-defective")
DEFECTIVE_LABEL = "defective"
MODEL_PREPROCESSING = "none"  # final Keras model has MobileNetV2 preprocess_input embedded
NON_DEFECTIVE_LABEL = "non-defective"
NON_DEFECTIVE_THRESHOLD = 0.50
INFERENCE_CROP_RATIO = 0.45
ROI_CENTER_X = 0.35
ROI_CENTER_Y = 0.65
AUTO_DETECT_CUBE = True
CUBE_MIN_AREA_RATIO = 0.003
CUBE_MARGIN_RATIO = 0.65
SAVE_DEBUG_IMAGES = False
DEBUG_IMAGE_DIR = PROJECT_DIR / "captures" / "debug_dashboard"
BACKEND_LOG_ENABLED = False
SCAN_MODE = "timer"
SCAN_INTERVAL = 5
ARDUINO_PORT = "/dev/ttyUSB0"
ARDUINO_BAUD = 115200
ARDUINO_ENABLED = False

# ── KAMERA KAYNAĞI ────────────────────────────────────────────────────────────
# "picamera2" → Raspberry Pi CSI camera directly
# "local"     → PC/USB webcam via OpenCV (CAM_INDEX kullanılır)
# "pi"        → Raspberry Pi kamera HTTP stream (PI_STREAM_URL kullanılır)
CAMERA_SOURCE = "picamera2"          # <-- buradan değiştir

# OpenCV frames should normally be BGR. If live colors are swapped
# (red appears blue / blue appears red), set this to "rgb" or pass
# --color-mode rgb. Frames are normalized to BGR immediately after read.
CAMERA_COLOR_MODE = "bgr"
CAMERA_WIDTH = 3280
CAMERA_HEIGHT = 2464

# PC webcam index (CAMERA_SOURCE = "local" ise geçerli)
CAM_INDEX     = 0

# Raspberry Pi stream URL (CAMERA_SOURCE = "pi" ise geçerli)
# pi_camera_stream.py'yi Pi'de çalıştırdıktan sonra Pi'nin IP adresini gir
# Pi IP'sini öğrenmek için Pi terminalinde: hostname -I
# Raspberry Pi stream URL — komut satırından --pi-ip ile override edilebilir
# Varsayılan: Pi hotspot IP'si (nmcli hotspot)
PI_STREAM_URL = "http://10.42.0.1:8080/stream"

# ── KOMUT SATIRI ARGUMANLARI ─────────────────────────────────────────────────────────
parser = argparse.ArgumentParser(description="Küp Kalite Kontrol")
parser.add_argument(
    "--pi-ip",
    type=str,
    default=None,
    help="Raspberry Pi'nin IP adresi (orn: 192.168.4.1)"
)
parser.add_argument(
    "--model",
    default=None,
    help="Model file to use. Relative paths are resolved from raspberry_pi_upload_v2/models first."
)
parser.add_argument(
    "--camera-source",
    choices=("picamera2", "pi", "local"),
    default=None,
    help="Kamera kaynağı: picamera2, pi stream veya local webcam"
)
parser.add_argument(
    "--color-mode",
    choices=("bgr", "rgb"),
    default=None,
    help="Renk kanalı modu. Renkler tersse rgb kullan."
)
parser.add_argument(
    "--scan-mode",
    choices=("timer", "arduino"),
    default=None,
    help="Tarama modu: timer veya arduino"
)
parser.add_argument(
    "--arduino-port",
    default=None,
    help="Arduino seri portu, orn: /dev/ttyACM0"
)
parser.add_argument(
    "--enable-arduino",
    action="store_true",
    help="Arduino seri port dinlemeyi aktif et"
)
parser.add_argument(
    "--port",
    type=int,
    default=None,
    help="Web arayuzu portu, orn: 5001"
)
parser.add_argument(
    "--camera-width",
    type=int,
    default=None,
    help="Picamera2 capture width, orn: 1640 or 3280"
)
parser.add_argument(
    "--camera-height",
    type=int,
    default=None,
    help="Picamera2 capture height, orn: 1232 or 2464"
)
parser.add_argument(
    "--non-defective-threshold",
    type=float,
    default=None,
    help="Minimum non-defective score needed for NORMAL, orn: 0.50"
)
parser.add_argument(
    "--swap-labels",
    action="store_true",
    help="Treat model output index 0 as non-defective and index 1 as defective"
)
parser.add_argument(
    "--inference-crop",
    type=float,
    default=None,
    help="Center crop ratio used for AI inference. 1.0=full frame, 0.45=center 45 percent."
)
parser.add_argument(
    "--roi-center-x",
    type=float,
    default=None,
    help="AI crop center X position, 0.0=left, 0.5=center, 1.0=right"
)
parser.add_argument(
    "--roi-center-y",
    type=float,
    default=None,
    help="AI crop center Y position, 0.0=top, 0.5=center, 1.0=bottom"
)
parser.add_argument(
    "--disable-auto-detect-cube",
    action="store_true",
    help="Use fixed ROI crop instead of automatically detecting the cube"
)
parser.add_argument(
    "--cube-margin",
    type=float,
    default=None,
    help="Extra margin around detected cube before AI inference, orn: 0.65"
)
parser.add_argument(
    "--cube-min-area",
    type=float,
    default=None,
    help="Minimum detected cube area as frame ratio, orn: 0.003"
)
parser.add_argument(
    "--save-debug-images",
    action="store_true",
    help="Save the full frame and exact AI ROI image for each scan"
)
parser.add_argument(
    "--debug-dir",
    default=None,
    help="Directory for debug images"
)
parser.add_argument(
    "--enable-backend-log",
    action="store_true",
    help="Send inspection logs to localhost:3000 backend"
)
args, _ = parser.parse_known_args()

if args.pi_ip:
    PI_STREAM_URL = f"http://{args.pi_ip}:8080/stream"
    print(f"[Arg] Pi IP argümanı alındı: {PI_STREAM_URL}")
if args.model:
    model_candidate = Path(args.model).expanduser()
    if not model_candidate.is_absolute():
        models_candidate = PROJECT_DIR / "models" / model_candidate
        model_candidate = models_candidate if models_candidate.exists() else PROJECT_DIR / model_candidate
    MODEL_PATH = str(model_candidate.resolve())
    print(f"[Arg] Model: {MODEL_PATH}")
if args.camera_source:
    CAMERA_SOURCE = args.camera_source
    print(f"[Arg] Kamera kaynağı: {CAMERA_SOURCE}")
if args.color_mode:
    CAMERA_COLOR_MODE = args.color_mode
    print(f"[Arg] Renk modu: {CAMERA_COLOR_MODE}")
if args.scan_mode:
    SCAN_MODE = args.scan_mode
    print(f"[Arg] Tarama modu: {SCAN_MODE}")
if args.arduino_port:
    ARDUINO_PORT = args.arduino_port
    print(f"[Arg] Arduino portu: {ARDUINO_PORT}")
if args.enable_arduino or SCAN_MODE == "arduino":
    ARDUINO_ENABLED = True
if args.port:
    FLASK_PORT = args.port
    print(f"[Arg] Web portu: {FLASK_PORT}")
if args.camera_width:
    CAMERA_WIDTH = args.camera_width
if args.camera_height:
    CAMERA_HEIGHT = args.camera_height
if args.camera_width or args.camera_height:
    print(f"[Arg] Kamera çözünürlüğü: {CAMERA_WIDTH}x{CAMERA_HEIGHT}")
if args.non_defective_threshold is not None:
    NON_DEFECTIVE_THRESHOLD = args.non_defective_threshold
    print(f"[Arg] Non-defective eşiği: {NON_DEFECTIVE_THRESHOLD:.2f}")
if args.swap_labels:
    CLASS_LABELS = ("non-defective", "defective")
    print("[Arg] Label sırası ters çevrildi: index0=non-defective index1=defective")
if args.inference_crop is not None:
    INFERENCE_CROP_RATIO = max(0.1, min(1.0, args.inference_crop))
    print(f"[Arg] AI crop oranı: {INFERENCE_CROP_RATIO:.2f}")
if args.roi_center_x is not None:
    ROI_CENTER_X = max(0.0, min(1.0, args.roi_center_x))
    print(f"[Arg] ROI merkez X: {ROI_CENTER_X:.2f}")
if args.roi_center_y is not None:
    ROI_CENTER_Y = max(0.0, min(1.0, args.roi_center_y))
    print(f"[Arg] ROI merkez Y: {ROI_CENTER_Y:.2f}")
if args.disable_auto_detect_cube:
    AUTO_DETECT_CUBE = False
    print("[Arg] Otomatik küp algılama kapalı")
if args.cube_margin is not None:
    CUBE_MARGIN_RATIO = max(0.0, min(3.0, args.cube_margin))
    print(f"[Arg] Küp margin oranı: {CUBE_MARGIN_RATIO:.2f}")
if args.cube_min_area is not None:
    CUBE_MIN_AREA_RATIO = max(0.0001, min(0.50, args.cube_min_area))
    print(f"[Arg] Minimum küp alanı: {CUBE_MIN_AREA_RATIO:.4f}")
if args.debug_dir:
    DEBUG_IMAGE_DIR = Path(args.debug_dir).expanduser()
    if not DEBUG_IMAGE_DIR.is_absolute():
        DEBUG_IMAGE_DIR = (PROJECT_DIR / DEBUG_IMAGE_DIR).resolve()
if args.save_debug_images:
    SAVE_DEBUG_IMAGES = True
    DEBUG_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[Arg] Debug image kaydı: {DEBUG_IMAGE_DIR}")
if args.enable_backend_log:
    BACKEND_LOG_ENABLED = True
    print("[Arg] Backend log aktif")

# Node.js backend (MOD-04) — React dashboard için istatistik log
BACKEND_URL  = "http://localhost:3000/api/inspection"

# ─── MODEL ───────────────────────────────────────────────────────────────────
try:
    model = load_model_for_inference(Path(MODEL_PATH))
    MODEL_AVAILABLE = True
    print(f"[Model] Yuklendi: {MODEL_PATH}")
except Exception as e:
    print(f"[Model] Yuklenemedi: {e}")
    MODEL_AVAILABLE = False

# ─── KAMERA ──────────────────────────────────────────────────────────────────
class Picamera2Capture:
    def __init__(self):
        from picamera2 import Picamera2

        self.camera = Picamera2()
        config = self.camera.create_video_configuration(
            main={"size": (CAMERA_WIDTH, CAMERA_HEIGHT), "format": "RGB888"}
        )
        self.camera.configure(config)
        self.camera.start()

    def isOpened(self):
        return True

    def read(self):
        frame_rgb = self.camera.capture_array()
        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        return True, frame_bgr

    def release(self):
        self.camera.stop()
        self.camera.close()


def open_camera():
    """Seçilen kamera kaynağına göre VideoCapture döndürür."""
    if CAMERA_SOURCE == "picamera2":
        print("[Kamera] Raspberry Pi CSI kamera picamera2 ile açılıyor...")
        try:
            cap = Picamera2Capture()
            print("[Kamera] picamera2 bağlantısı BAŞARILI ✓")
        except Exception as e:
            print(f"[Kamera] picamera2 AÇILAMIYOR: {e}")
            cap = None
    elif CAMERA_SOURCE == "pi":
        print(f"[Kamera] Raspberry Pi stream'e bağlanılıyor: {PI_STREAM_URL}")
        cap = cv2.VideoCapture(PI_STREAM_URL)
        if not cap.isOpened():
            print(f"[Kamera] Pi stream AÇILAMIYOR: {PI_STREAM_URL}")
            print("[Kamera] Kontrol: Pi'de pi_camera_stream.py çalışıyor mu?")
            print("[Kamera] Kontrol: PI_STREAM_URL doğru mu?")
        else:
            print(f"[Kamera] Pi stream bağlantısı BAŞARILI ✓")
    else:
        print(f"[Kamera] Yerel webcam açılıyor (index: {CAM_INDEX})")
        cap = cv2.VideoCapture(CAM_INDEX)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAMERA_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
    return cap

cap = open_camera()

def normalize_camera_frame(frame):
    """Apply the selected visual color mode to camera frames."""
    if CAMERA_COLOR_MODE == "rgb":
        return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    return frame


def frame_to_model_rgb(frame):
    """Return RGB pixels for the model from the frame shown in the dashboard."""
    if CAMERA_COLOR_MODE == "rgb":
        return frame
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

# ─── GLOBAL STATE ─────────────────────────────────────────────────────────────
CLASS_NAMES = {0: "defective", 1: "non-defective"}

LABEL_ALIASES = {
    DEFECTIVE_LABEL: {"defective", "defect", "faulty", "bad", "hatali", "hatalı"},
    NON_DEFECTIVE_LABEL: {"nondefective", "non-defective", "non_defective", "normal", "ok", "good", "healthy"},
}


def normalize_label_name(label):
    return str(label).strip().lower().replace("_", "-").replace(" ", "-")


def find_label_index(labels, target):
    normalized_target = normalize_label_name(target)
    aliases = LABEL_ALIASES.get(target, {normalized_target})
    normalized_aliases = {normalize_label_name(alias) for alias in aliases}

    for index, label in enumerate(labels):
        normalized_label = normalize_label_name(label)
        if normalized_label == normalized_target or normalized_label in normalized_aliases:
            return index
    return -1

state_lock        = threading.Lock()
model_lock        = threading.Lock()
current_frame     = None
last_scan_result  = None
stats             = {"normal": 0, "defective": 0}
history           = []
arduino_connected = False
scan_counter      = 0          # her taramada artar, backend product_id olarak kullanılır
scan_in_progress  = False

# SSE: her yeni sonuç bu queue'ya atılır, /events endpoint push eder
sse_queue = queue.Queue()

# ─── KAMERA THREAD ───────────────────────────────────────────────────────────
def camera_loop():
    """Kamera frame'lerini sürekli oku. Pi stream kesilirse yeniden bağlan."""
    global current_frame, cap
    reconnect_delay = 3   # saniye

    while True:
        if cap is None:
            time.sleep(reconnect_delay)
            cap = open_camera()
            continue

        ret, frame = cap.read()
        if ret:
            frame = normalize_camera_frame(frame)
            with state_lock:
                current_frame = frame.copy()
            time.sleep(0.03)   # ~30 fps
        else:
            # Frame okunamadı — Pi stream kesilmiş olabilir
            if CAMERA_SOURCE in ("picamera2", "pi"):
                print(f"[Kamera] Kamera kesildi — {reconnect_delay}s sonra yeniden bağlanılıyor...")
                if cap is not None:
                    cap.release()
                time.sleep(reconnect_delay)
                cap = open_camera()
            else:
                time.sleep(0.1)   # Yerel kamera geçici hata, kısa bekle

threading.Thread(target=camera_loop, daemon=True).start()

# ─── ANALİZ ──────────────────────────────────────────────────────────────────
def crop_frame_for_inference(frame, ratio, center_x, center_y):
    if ratio >= 1.0:
        h, w = frame.shape[:2]
        return frame, (0, 0, w, h)

    h, w = frame.shape[:2]
    crop_w = max(1, int(w * ratio))
    crop_h = max(1, int(h * ratio))
    cx = int(w * center_x)
    cy = int(h * center_y)
    x1 = max(0, min(w - crop_w, cx - crop_w // 2))
    y1 = max(0, min(h - crop_h, cy - crop_h // 2))
    x2 = min(w, x1 + crop_w)
    y2 = min(h, y1 + crop_h)
    return frame[y1:y2, x1:x2], (x1, y1, x2, y2)


def expand_box(box, frame_shape, margin_ratio):
    x1, y1, x2, y2 = box
    frame_h, frame_w = frame_shape[:2]
    box_w = x2 - x1
    box_h = y2 - y1
    margin_x = int(box_w * margin_ratio)
    margin_y = int(box_h * margin_ratio)
    return (
        max(0, x1 - margin_x),
        max(0, y1 - margin_y),
        min(frame_w, x2 + margin_x),
        min(frame_h, y2 + margin_y),
    )


def crop_frame_by_box(frame, box):
    x1, y1, x2, y2 = box
    return frame[y1:y2, x1:x2]


def detect_cube_box(frame):
    """Detect the bright cube anywhere in the frame and return an expanded box."""
    rgb = frame_to_model_rgb(frame)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    saturation = hsv[:, :, 1]
    value = hsv[:, :, 2]

    # The cube body is bright/white, while the conveyor is dark. The colored
    # defect patch is allowed to be inside the expanded crop, not necessarily
    # part of the thresholded mask.
    mask = ((value > 145) & (saturation < 115)).astype(np.uint8) * 255
    kernel = np.ones((9, 9), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    frame_h, frame_w = frame.shape[:2]
    frame_area = frame_h * frame_w
    min_area = frame_area * CUBE_MIN_AREA_RATIO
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

        # Prefer large, compact objects over long white border strips.
        aspect_penalty = 1.0 / (1.0 + abs(np.log(aspect)))
        score = area * aspect_penalty * fill_ratio
        if score > best_score:
            best_score = score
            best_box = (x, y, x + w, y + h)

    if best_box is None:
        return None

    return expand_box(best_box, frame.shape, CUBE_MARGIN_RATIO)


def get_inference_crop(frame):
    if AUTO_DETECT_CUBE:
        detected_box = detect_cube_box(frame)
        if detected_box is not None:
            return crop_frame_by_box(frame, detected_box), detected_box, "auto"

    fixed_crop, fixed_box = crop_frame_for_inference(
        frame,
        INFERENCE_CROP_RATIO,
        ROI_CENTER_X,
        ROI_CENTER_Y,
    )
    return fixed_crop, fixed_box, "fixed"


def save_debug_images(product_id, frame, inference_frame, model_rgb, annotated):
    if not SAVE_DEBUG_IMAGES:
        return

    from PIL import Image

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = DEBUG_IMAGE_DIR / f"scan_{product_id:04d}_{timestamp}"
    cv2.imwrite(str(prefix) + "_full.jpg", frame)
    cv2.imwrite(str(prefix) + "_ai_roi.jpg", inference_frame)
    Image.fromarray(model_rgb).save(str(prefix) + "_model_rgb.jpg")
    cv2.imwrite(str(prefix) + "_annotated.jpg", annotated)
    print(f"[Debug] Kaydedildi: {prefix}_model_rgb.jpg")


def draw_roi_overlay(frame):
    annotated = frame.copy()
    _, crop_box, roi_source = get_inference_crop(frame)
    x1, y1, x2, y2 = crop_box
    cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 220, 0), 4)
    roi_text = "CUBE ROI" if roi_source == "auto" else "AI ROI"
    cv2.putText(
        annotated,
        roi_text,
        (x1 + 12, max(105, y1 + 36)),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        (255, 220, 0),
        3,
        cv2.LINE_AA,
    )
    return annotated


def analyze(frame):
    from PIL import Image

    inference_frame, crop_box, roi_source = get_inference_crop(frame)
    rgb = frame_to_model_rgb(inference_frame)
    image = Image.fromarray(rgb)
    with model_lock:
        result = predict_image_with_loaded_model(
            model,
            Path(MODEL_PATH).name,
            image,
            CLASS_LABELS,
            threshold=0.5,
            defective_label=DEFECTIVE_LABEL,
            preprocessing=MODEL_PREPROCESSING,
        )
    raw = np.asarray(result.get("raw", []), dtype=np.float32)
    class_scores = raw[0] if raw.ndim == 2 and raw.shape[0] > 0 else np.asarray([])
    active_labels = tuple(result.get("labels", CLASS_LABELS))
    non_defective_index = find_label_index(active_labels, NON_DEFECTIVE_LABEL)

    non_defective_score = (
        float(class_scores[non_defective_index])
        if 0 <= non_defective_index < len(class_scores)
        else 0.0
    )
    if non_defective_score >= NON_DEFECTIVE_THRESHOLD:
        class_name = NON_DEFECTIVE_LABEL
        confidence = non_defective_score
    else:
        class_name = DEFECTIVE_LABEL
        defective_index = find_label_index(active_labels, DEFECTIVE_LABEL)
        confidence = (
            float(class_scores[defective_index])
            if 0 <= defective_index < len(class_scores)
            else float(result["score"])
        )

    class_id = find_label_index(active_labels, class_name)
    if class_id < 0:
        class_id = 0
    label = "HATALI" if class_name == DEFECTIVE_LABEL else "NORMAL"
    defective_index = find_label_index(active_labels, DEFECTIVE_LABEL)
    scores = {
        "defective": (
            float(class_scores[defective_index])
            if 0 <= defective_index < len(class_scores)
            else None
        ),
        "non_defective": non_defective_score,
    }
    return class_id, class_name, confidence, label, scores, crop_box, inference_frame, rgb, roi_source


def warmup_model():
    from PIL import Image

    if not MODEL_AVAILABLE:
        return

    warmup_image = Image.new("RGB", IMAGE_SIZE, color=(0, 0, 0))
    try:
        with model_lock:
            predict_image_with_loaded_model(
                model,
                Path(MODEL_PATH).name,
                warmup_image,
                CLASS_LABELS,
                threshold=0.5,
                defective_label=DEFECTIVE_LABEL,
                preprocessing=MODEL_PREPROCESSING,
            )
        print("[Model] Warmup tamamlandı")
    except Exception as exc:
        print(f"[Model] Warmup hatası: {exc}")

def frame_to_b64(frame):
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return base64.b64encode(buf).decode("utf-8")


def format_percent(value):
    return "n/a" if value is None else f"{value:.1%}"

# ─── OTOMATİK TARAMA (TRIGGER gelince çağrılır) ──────────────────────────────
def auto_scan():
    """IR sensörden TRIGGER gelince bu fonksiyon çalışır."""
    global last_scan_result, stats, history, scan_counter, scan_in_progress

    with state_lock:
        if scan_in_progress:
            print("[Tarama] Önceki analiz hâlâ sürüyor — yeni tetik atlandı")
            return
        scan_in_progress = True

    try:
        with state_lock:
            frame = current_frame.copy() if current_frame is not None else None

        if frame is None:
            print("[UYARI] Kamera hazir degil — TRIGGER yoksayildi")
            return

        if not MODEL_AVAILABLE:
            print("[UYARI] Model yok — TRIGGER yoksayildi")
            return

        class_id, class_name, confidence, label, scores, crop_box, inference_frame, model_rgb, roi_source = analyze(frame)
        is_defective = class_name == DEFECTIVE_LABEL

        # Sonucu frame üzerine çiz
        annotated = frame.copy()
        color = (0, 0, 220) if is_defective else (0, 200, 0)
        h, w  = annotated.shape[:2]
        cv2.rectangle(annotated, (0, 0), (w, 70), (20, 20, 20), -1)
        text = "[!!] HATALI URUN" if is_defective else "[OK] NORMAL URUN"
        cv2.putText(annotated, text, (15, 48),
                    cv2.FONT_HERSHEY_DUPLEX, 1.1, color, 2, cv2.LINE_AA)
        cv2.putText(annotated, f"Guven: {confidence:.1%}", (15, 68),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1, cv2.LINE_AA)
        cv2.rectangle(annotated, (3, 73), (w - 3, h - 3), color, 3)
        x1, y1, x2, y2 = crop_box
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (255, 220, 0), 4)
        roi_text = "CUBE ROI" if roi_source == "auto" else "AI ROI"
        cv2.putText(annotated, roi_text, (x1 + 12, max(105, y1 + 36)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 220, 0), 3, cv2.LINE_AA)

        with state_lock:
            scan_counter += 1
            product_id = scan_counter

        save_debug_images(product_id, frame, inference_frame, model_rgb, annotated)

        b64 = frame_to_b64(annotated)
        now_str = datetime.now().strftime("%H:%M:%S")

        with state_lock:
            last_scan_result = {
                "class_id":   class_id,
                "class_name": class_name,
                "confidence": f"{confidence:.1%}",
                "label":      label,
                "frame_b64":  b64,
                "time":       now_str,
            }
            if is_defective:
                stats["defective"] += 1
            else:
                stats["normal"] += 1
            history.insert(0, {
                "time":       now_str,
                "label":      label,
                "class_name": class_name,
                "confidence": f"{confidence:.1%}",
            })
            if len(history) > 50:
                history.pop()
            current_stats = dict(stats)

        print(
            f"[SONUC] #{product_id} {label} | {class_name} | {confidence:.1%} "
            f"| defective={format_percent(scores['defective'])} "
            f"non-defective={format_percent(scores['non_defective'])} "
            f"| roi_source={roi_source} crop={INFERENCE_CROP_RATIO:.2f} "
            f"roi=({ROI_CENTER_X:.2f},{ROI_CENTER_Y:.2f})"
        )

        # ── Node.js backend'e log gönder (MOD-04 → React dashboard) ──────────
        if REQUESTS_AVAILABLE and BACKEND_LOG_ENABLED:
            try:
                http_requests.post(
                    BACKEND_URL,
                    json={
                        "product_id":   product_id,
                        "is_defective": is_defective,
                        "timestamp_ms": int(time.time() * 1000),
                    },
                    timeout=1,
                )
                print(f"[Backend] Urun #{product_id} loglandı → {BACKEND_URL}")
            except Exception as e:
                print(f"[Backend] LOG HATASI (backend calismiyor olabilir): {e}")

        # ── SSE ile tarayıcıya anlık push ────────────────────────────────────
        payload = {
            "label":      label,
            "class_name": class_name,
            "confidence": f"{confidence:.1%}",
            "frame_b64":  b64,
            "time":       now_str,
            "stats":      current_stats,
        }
        sse_queue.put(json.dumps(payload))
    except Exception as exc:
        print(f"[Tarama] Analiz hatası: {exc}")
    finally:
        with state_lock:
            scan_in_progress = False

# ─── ARDUİNO SERIAL THREAD ───────────────────────────────────────────────────
def arduino_thread():
    global arduino_connected
    if not ARDUINO_ENABLED:
        print("[Arduino] Devre dışı — timer modu kamera testi için kullanılıyor.")
        sse_queue.put(json.dumps({"type": "status", "arduino": False}))
        return

    if not SERIAL_AVAILABLE:
        print("[Arduino] pyserial yok — seri port devre disi")
        sse_queue.put(json.dumps({"type": "status", "arduino": False}))
        return

    while True:
        try:
            print(f"[Arduino] Baglaniliyor: {ARDUINO_PORT} @ {ARDUINO_BAUD} baud...")
            ser = serial.Serial(ARDUINO_PORT, ARDUINO_BAUD, timeout=1)
            arduino_connected = True
            sse_queue.put(json.dumps({"type": "status", "arduino": True}))
            print("[Arduino] Baglanti OK — TRIGGER bekleniyor...")

            while True:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                print(f"[Arduino] RX: {line}")
                if line == "TRIGGER":
                    print("[Arduino] IR TRIGGER alindi — otomatik analiz basliyor...")
                    threading.Thread(target=auto_scan, daemon=True).start()

        except Exception as e:
            arduino_connected = False
            sse_queue.put(json.dumps({"type": "status", "arduino": False}))
            print(f"[Arduino] Baglanti hatasi: {e} — 3 saniye sonra tekrar deneniyor...")
            time.sleep(3)

threading.Thread(target=arduino_thread, daemon=True).start()

# ─── ZAMANLANMIŞ OTOMATIİK TARAMA THREAD ──────────────────────────────────────────
def timer_scan_thread():
    """Her SCAN_INTERVAL saniyede bir otomatik analiz tetikler (SCAN_MODE='timer')."""
    if SCAN_MODE != "timer":
        return

    print(f"[Timer] Otomatik tarama modu aktif — her {SCAN_INTERVAL}s'de bir tarama yapılacak")

    # İlk frame gelene kadar bekle
    for _ in range(40):
        with state_lock:
            frame_ready = current_frame is not None
        if frame_ready:
            break
        time.sleep(0.5)

    countdown = SCAN_INTERVAL
    while True:
        # Geri sayımı SSE üzerinden gönder (UI güncellemesi için)
        sse_queue.put(json.dumps({"type": "countdown", "seconds": countdown}))
        countdown -= 1

        if countdown <= 0:
            print(f"[Timer] {SCAN_INTERVAL}s doldu — otomatik analiz başlıyor...")
            threading.Thread(target=auto_scan, daemon=True).start()
            countdown = SCAN_INTERVAL

        time.sleep(1)

threading.Thread(target=timer_scan_thread, daemon=True).start()

warmup_model()

# ─── FLASK APP ────────────────────────────────────────────────────────────────
app = Flask(__name__)

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route("/events")
def events():
    """SSE endpoint — IR trigger gelince tarayıcıya anlık push yapar."""
    def generate():
        # Bağlantı kurulunca mevcut state'i gönder
        with state_lock:
            init_payload = {
                "type":    "init",
                "arduino": arduino_connected,
                "stats":   dict(stats),
                "history": list(history[:10]),
            }
        yield f"data: {json.dumps(init_payload)}\n\n"

        while True:
            try:
                data = sse_queue.get(timeout=25)
                yield f"data: {data}\n\n"
            except queue.Empty:
                yield ": heartbeat\n\n"   # bağlantıyı canlı tutar

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )

@app.route("/stats")
def get_stats():
    with state_lock:
        return jsonify({"stats": dict(stats), "history": list(history)})

@app.route("/video_feed")
def video_feed():
    """Canlı MJPEG stream with live cube ROI overlay."""
    def gen():
        while True:
            with state_lock:
                frame = current_frame.copy() if current_frame is not None else None
            if frame is not None:
                frame = draw_roi_overlay(frame)
                stream_width = 1280
                h, w = frame.shape[:2]
                if w > stream_width:
                    stream_height = int(h * (stream_width / float(w)))
                    frame = cv2.resize(frame, (stream_width, stream_height), interpolation=cv2.INTER_AREA)
                _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                       + buf.tobytes() + b"\r\n")
            time.sleep(0.12)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

# ─── HTML TEMPLATE ─────────────────────────────────────────────────────────────
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Küp Kalite Kontrol</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    font-family: 'Inter', sans-serif;
    background: #080c14;
    color: #e2e8f0;
    min-height: 100vh;
    overflow-x: hidden;
  }

  /* ── HEADER ── */
  header {
    background: linear-gradient(90deg, #0f1729 0%, #111827 100%);
    border-bottom: 1px solid #1e293b;
    padding: 18px 32px;
    display: flex;
    align-items: center;
    gap: 14px;
  }
  header .logo {
    width: 38px; height: 38px;
    background: linear-gradient(135deg, #3b82f6, #6366f1);
    border-radius: 10px;
    display: flex; align-items: center; justify-content: center;
    font-size: 18px;
  }
  header h1 { font-size: 1.2rem; font-weight: 600; color: #f1f5f9; }
  header p  { font-size: 0.75rem; color: #64748b; margin-top: 2px; }

  /* Arduino bağlantı durumu */
  .arduino-badge {
    margin-left: auto;
    padding: 6px 14px;
    border-radius: 20px;
    font-size: 0.72rem;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 6px;
    transition: all 0.4s;
  }
  .arduino-badge.connected {
    background: #052e16; border: 1px solid #16a34a; color: #4ade80;
  }
  .arduino-badge.disconnected {
    background: #1c0707; border: 1px solid #991b1b; color: #f87171;
  }
  .arduino-badge .dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: currentColor;
  }
  .arduino-badge.connected .dot { animation: blink 1.5s infinite; }
  @keyframes blink { 0%,100%{opacity:1} 50%{opacity:0.3} }

  /* ── LAYOUT ── */
  .container {
    display: grid;
    grid-template-columns: 1fr 400px;
    gap: 24px;
    padding: 28px 32px;
    max-width: 1400px;
    margin: 0 auto;
  }

  /* ── PANEL ── */
  .panel {
    background: #0d1526;
    border: 1px solid #1e293b;
    border-radius: 16px;
    padding: 24px;
  }
  .panel-title {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #475569;
    margin-bottom: 18px;
  }

  /* ── FRAME DISPLAY ── */
  .frame-wrap {
    position: relative;
    background: #060a14;
    border-radius: 12px;
    overflow: hidden;
    aspect-ratio: 4/3;
    border: 2px solid #1e293b;
    transition: border-color 0.4s, box-shadow 0.4s;
  }
  .frame-wrap.normal    { border-color: #16a34a; box-shadow: 0 0 30px #16a34a22; }
  .frame-wrap.defective { border-color: #dc2626; box-shadow: 0 0 30px #dc262622; }
  .frame-wrap.scanning  { border-color: #f59e0b; box-shadow: 0 0 30px #f59e0b33;
                           animation: scanPulse 0.8s infinite; }
  @keyframes scanPulse { 0%,100%{box-shadow:0 0 20px #f59e0b33} 50%{box-shadow:0 0 50px #f59e0b66} }

  .frame-wrap img { width: 100%; height: 100%; object-fit: contain; display: block; background: #060a14; }

  /* Waiting overlay */
  .waiting-overlay {
    position: absolute; inset: 0;
    display: flex; flex-direction: column;
    align-items: center; justify-content: center;
    background: #060a14;
    gap: 16px;
    transition: opacity 0.4s;
  }
  .waiting-overlay.hidden { opacity: 0; pointer-events: none; }
  .ir-icon {
    font-size: 3rem;
    animation: irPulse 2s infinite;
  }
  @keyframes irPulse { 0%,100%{transform:scale(1);opacity:1} 50%{transform:scale(1.15);opacity:0.7} }
  .waiting-overlay p { color: #334155; font-size: 0.9rem; text-align: center; line-height: 1.6; }
  .waiting-overlay .hint { color: #1e293b; font-size: 0.75rem; margin-top: 4px; }

  /* Scan flash animation */
  .scan-flash {
    position: absolute; inset: 0;
    background: rgba(245, 158, 11, 0.15);
    opacity: 0;
    pointer-events: none;
    border-radius: 10px;
  }
  .scan-flash.active { animation: flash 0.5s ease-out forwards; }
  @keyframes flash { 0%{opacity:1} 100%{opacity:0} }

  /* ── RESULT BADGE ── */
  #result-badge {
    display: none;
    margin-top: 16px;
    padding: 14px 20px;
    border-radius: 12px;
    font-weight: 600;
    font-size: 1rem;
    align-items: center;
    gap: 12px;
    animation: slideIn 0.3s ease-out;
  }
  @keyframes slideIn { from{transform:translateY(8px);opacity:0} to{transform:translateY(0);opacity:1} }
  #result-badge.normal    { background:#052e16; border:1px solid #16a34a; color:#4ade80; }
  #result-badge.defective { background:#1c0707; border:1px solid #dc2626; color:#f87171; }
  #result-badge .conf     { margin-left:auto; font-size:0.8rem; opacity:0.8; }
  #result-badge .time-tag { font-size:0.72rem; color:#64748b; margin-left:8px; font-weight:400; }

  /* ── IR SENSOR STATUS BAR ── */
  .sensor-bar {
    margin-top: 20px;
    padding: 14px 18px;
    background: #0a1120;
    border: 1px solid #1e293b;
    border-radius: 12px;
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 0.82rem;
    color: #64748b;
  }
  .sensor-bar .sensor-icon { font-size: 1.2rem; }
  .sensor-bar .sensor-text { flex: 1; }
  .sensor-bar .trigger-count {
    background: #0f1729;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 0.75rem;
    color: #475569;
  }

  /* ── STAT CARDS ── */
  .stat-cards {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 14px;
    margin-bottom: 24px;
  }
  .stat-card { padding: 18px; border-radius: 12px; text-align: center; }
  .stat-card.normal    { background:#052e16; border:1px solid #166534; }
  .stat-card.defective { background:#1c0707; border:1px solid #991b1b; }
  .stat-card .count {
    font-size: 2.4rem; font-weight: 700; line-height: 1; margin-bottom: 6px;
  }
  .stat-card.normal    .count { color: #4ade80; }
  .stat-card.defective .count { color: #f87171; }
  .stat-card .label-text { font-size: 0.75rem; color: #64748b; font-weight: 500; }

  .total-row {
    background: #0f1729; border: 1px solid #1e293b; border-radius: 10px;
    padding: 12px 16px; display: flex; justify-content: space-between;
    align-items: center; margin-bottom: 24px; font-size: 0.85rem; color: #94a3b8;
  }
  .total-row span { font-weight: 600; color: #e2e8f0; font-size: 1rem; }

  /* ── HISTORY ── */
  .history-title {
    font-size: 0.75rem; font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.08em; color: #475569; margin-bottom: 12px;
  }
  .history-list {
    max-height: 280px; overflow-y: auto;
    display: flex; flex-direction: column; gap: 6px;
  }
  .history-list::-webkit-scrollbar { width: 4px; }
  .history-list::-webkit-scrollbar-track { background: transparent; }
  .history-list::-webkit-scrollbar-thumb { background: #1e293b; border-radius: 4px; }
  .history-item {
    display: flex; align-items: center; gap: 10px;
    padding: 8px 12px; border-radius: 8px;
    font-size: 0.78rem; background: #0a1120; border: 1px solid #1e293b;
    animation: slideIn 0.25s ease-out;
  }
  .history-item .dot { width:8px; height:8px; border-radius:50%; flex-shrink:0; }
  .history-item.normal    .dot { background: #4ade80; }
  .history-item.defective .dot { background: #f87171; }
  .history-item .h-label { font-weight: 600; flex: 1; }
  .history-item.normal    .h-label { color: #4ade80; }
  .history-item.defective .h-label { color: #f87171; }
  .history-item .h-conf { color: #64748b; }
  .history-item .h-time { color: #334155; margin-left: auto; }
  .empty-history { text-align:center; color:#1e293b; padding:30px; font-size:0.85rem; }

  /* ── TIMER COUNTDOWN ── */
  .countdown-ring {
    position: relative;
    width: 90px; height: 90px;
    margin-bottom: 8px;
  }
  .countdown-ring svg { transform: rotate(-90deg); }
  .countdown-ring circle.bg {
    fill: none; stroke: #1e293b; stroke-width: 6;
  }
  .countdown-ring circle.progress {
    fill: none; stroke: #3b82f6; stroke-width: 6;
    stroke-linecap: round;
    stroke-dasharray: 220;
    stroke-dashoffset: 220;
    transition: stroke-dashoffset 0.9s linear, stroke 0.3s;
  }
  .countdown-ring circle.progress.urgent { stroke: #f59e0b; }
  .countdown-ring circle.progress.fire   { stroke: #ef4444; }
  .countdown-number {
    position: absolute;
    inset: 0;
    display: flex; align-items: center; justify-content: center;
    font-size: 1.6rem; font-weight: 700; color: #e2e8f0;
    font-variant-numeric: tabular-nums;
  }
  .timer-mode-badge {
    margin-left: auto;
    padding: 6px 14px;
    border-radius: 20px;
    font-size: 0.72rem;
    font-weight: 600;
    background: #0c1a38;
    border: 1px solid #3b82f6;
    color: #60a5fa;
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .timer-mode-badge .timer-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: #3b82f6;
    animation: timerPulse 1s infinite;
  }
  @keyframes timerPulse { 0%,100%{transform:scale(1)} 50%{transform:scale(1.4)} }
</style>
</head>
<body>

<header>
  <div class="logo">⬛</div>
  <div>
    <h1>Küp Kalite Kontrol Sistemi</h1>
    <p>MobileNetV2 · IR Sensör Tetiklemeli · CSE396 Group 6</p>
  </div>
  <div class="arduino-badge disconnected" id="arduino-badge" style="display:none">
    <div class="dot"></div>
    <span id="arduino-label">Arduino Bağlanıyor...</span>
  </div>
  <div class="timer-mode-badge" id="timer-mode-badge">
    <div class="timer-dot"></div>
    <span>Otomatik • 5s</span>
  </div>
</header>

<div class="container">

  <!-- SOL: Frame Görüntüsü -->
  <div class="panel">
    <div class="panel-title">📷 Analiz Ekranı</div>

    <div class="frame-wrap" id="frame-wrap">
      <!-- Timer bekleme overlay -->
      <div class="waiting-overlay hidden" id="waiting-overlay">
        <div class="countdown-ring" id="countdown-ring">
          <svg width="90" height="90" viewBox="0 0 90 90">
            <circle class="bg" cx="45" cy="45" r="35"/>
            <circle class="progress" id="ring-progress" cx="45" cy="45" r="35"/>
          </svg>
          <div class="countdown-number" id="countdown-number">5</div>
        </div>
        <p>SONRAKI TARAMA</p>
        <p class="hint">Her 5 saniyede bir otomatik analiz yapılır.</p>
      </div>
      <!-- Tarama flash efekti -->
      <div class="scan-flash" id="scan-flash"></div>
      <!-- Canlı görüntü -->
      <img id="scanned-img" src="/video_feed" alt="Canlı analiz" style="display:block;">
    </div>

    <!-- Sonuç badge -->
    <div id="result-badge">
      <span id="result-icon"></span>
      <span id="result-text"></span>
      <span class="time-tag" id="result-time"></span>
      <span class="conf" id="result-conf"></span>
    </div>

    <!-- Durum çubuğu -->
    <div class="sensor-bar">
      <span class="sensor-icon">⏱️</span>
      <span class="sensor-text" id="sensor-text">Otomatik tarama başlıyor...</span>
      <span class="trigger-count" id="trigger-count">0 tarama</span>
    </div>
  </div>

  <!-- SAĞ: İstatistikler -->
  <div>
    <div class="panel" style="margin-bottom:20px">
      <div class="panel-title">📊 Tespit İstatistikleri</div>

      <div class="stat-cards">
        <div class="stat-card normal">
          <div class="count" id="count-normal">0</div>
          <div class="label-text">✅ Normal Ürün</div>
        </div>
        <div class="stat-card defective">
          <div class="count" id="count-defective">0</div>
          <div class="label-text">❌ Hatalı Ürün</div>
        </div>
      </div>

      <div class="total-row">
        Toplam Tarama <span id="count-total">0</span>
      </div>

      <div class="history-title">🕒 Tarama Geçmişi</div>
      <div class="history-list" id="history-list">
        <div class="empty-history">Henüz tarama yapılmadı</div>
      </div>
    </div>
  </div>

</div>

<script>
let triggerCount = 0;

// ── SSE bağlantısı ──────────────────────────────────────────────────────────
const evtSource = new EventSource('/events');

evtSource.onmessage = function(e) {
  const data = JSON.parse(e.data);

  // Tip kontrolü
  if (data.type === 'init') {
    updateArduinoBadge(data.arduino);
    if (data.stats)   updateStats(data.stats);
    if (data.history) renderHistory(data.history);
    return;
  }

  if (data.type === 'status') {
    updateArduinoBadge(data.arduino);
    return;
  }

  // Geri sayım güncellemesi
  if (data.type === 'countdown') {
    updateCountdown(data.seconds);
    return;
  }

  // Yeni tarama sonucu geldi
  triggerCount++;
  showScanResult(data);
};

evtSource.onerror = function() {
  updateArduinoBadge(false);
  document.getElementById('sensor-text').textContent = 'Sunucu bağlantısı kesildi — yenileniyor...';
  setTimeout(() => location.reload(), 4000);
};

// ── Arduino durum badge ─────────────────────────────────────────────────────
function updateArduinoBadge(connected) {
  const badge = document.getElementById('arduino-badge');
  const label = document.getElementById('arduino-label');
  const sensorText = document.getElementById('sensor-text');

  if (connected) {
    badge.className = 'arduino-badge connected';
    label.textContent = 'Arduino Bağlı';
    sensorText.textContent = 'IR sensör aktif — ürün bekleniyor';
  } else {
    badge.className = 'arduino-badge disconnected';
    label.textContent = 'Arduino Bağlı Değil';
    sensorText.textContent = 'Arduino bağlantısı kurulamadı';
  }
}

// ── Tarama sonucunu göster ──────────────────────────────────────────────────
function showScanResult(data) {
  const isNormal = data.label === 'NORMAL';
  const cssClass = isNormal ? 'normal' : 'defective';

  // Flash efekti
  const flash = document.getElementById('scan-flash');
  flash.classList.remove('active');
  void flash.offsetWidth;   // reflow
  flash.classList.add('active');

  // Waiting overlay'i gizle, görüntüyü göster
  const overlay = document.getElementById('waiting-overlay');
  overlay.classList.add('hidden');
  const img = document.getElementById('scanned-img');
  if (!img.src.includes('/video_feed')) {
    img.src = '/video_feed';
  }
  img.style.display = 'block';

  // Frame çerçevesi
  const wrap = document.getElementById('frame-wrap');
  wrap.className = 'frame-wrap ' + cssClass;

  // Sonuç badge
  const badge = document.getElementById('result-badge');
  badge.style.display = 'flex';
  badge.className = cssClass;
  document.getElementById('result-icon').textContent = isNormal ? '✅' : '❌';
  document.getElementById('result-text').textContent  = isNormal ? 'NORMAL ÜRÜN' : 'HATALI ÜRÜN';
  document.getElementById('result-time').textContent  = data.time || '';
  document.getElementById('result-conf').textContent  = 'Güven: ' + data.confidence;

  // Sensör çubuğu
  document.getElementById('trigger-count').textContent = triggerCount + ' tarama';
  document.getElementById('sensor-text').textContent   = 'Son tarama: ' + (data.time || '') +
    ' — bir sonraki tarama başlıyor...';

  // İstatistikler
  if (data.stats) updateStats(data.stats);

  // Geçmişi güncelle
  prependHistory({
    label:      data.label,
    confidence: data.confidence,
    time:       data.time,
  });
}

// ── İstatistik güncelle ──────────────────────────────────────────────────────────────────
function updateStats(stats) {
  document.getElementById('count-normal').textContent    = stats.normal;
  document.getElementById('count-defective').textContent = stats.defective;
  document.getElementById('count-total').textContent     = stats.normal + stats.defective;
}

// ── GERI SAYIM (çember ring) ───────────────────────────────────────────────────────────
const TOTAL_INTERVAL = 5;   // Python'daki SCAN_INTERVAL ile aynı olmalı
const CIRCUMFERENCE  = 2 * Math.PI * 35;  // r=35

function updateCountdown(seconds) {
  const numEl  = document.getElementById('countdown-number');
  const ringEl = document.getElementById('ring-progress');
  if (!numEl || !ringEl) return;

  numEl.textContent = seconds;

  // Çember progress: seconds/total oranında dolu
  const fraction = seconds / TOTAL_INTERVAL;
  const offset   = CIRCUMFERENCE * (1 - fraction);
  ringEl.style.strokeDashoffset = offset;
  ringEl.style.strokeDasharray  = CIRCUMFERENCE;

  // Renk: son 1 saniye kırmızı, son 2 saniye sarı, diğer mağavi
  ringEl.classList.remove('urgent', 'fire');
  if      (seconds <= 1) ringEl.classList.add('fire');
  else if (seconds <= 2) ringEl.classList.add('urgent');

  // Sensör çubuğu metin
  const sensorText = document.getElementById('sensor-text');
  if (sensorText && seconds > 0) {
    sensorText.textContent = `Sonraki tarama ${seconds} saniye sonra...`;
  }
}

// ── Geçmiş ─────────────────────────────────────────────────────────────────
function prependHistory(item) {
  const list = document.getElementById('history-list');
  const empty = list.querySelector('.empty-history');
  if (empty) empty.remove();

  const div = document.createElement('div');
  div.className = 'history-item ' + (item.label === 'NORMAL' ? 'normal' : 'defective');
  div.innerHTML = `
    <div class="dot"></div>
    <span class="h-label">${item.label}</span>
    <span class="h-conf">${item.confidence}</span>
    <span class="h-time">${item.time || ''}</span>
  `;
  list.prepend(div);

  // Max 50 satır
  while (list.children.length > 50) list.lastChild.remove();
}

function renderHistory(items) {
  const list = document.getElementById('history-list');
  if (!items || items.length === 0) return;
  list.innerHTML = '';
  items.forEach(h => prependHistory(h));
}
</script>
</body>
</html>"""

# ─── BAŞLAT ───────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("   KUP KALITE KONTROL  -  Otomatik Timer Modu")
    print("=" * 60)
    print(f"   Web arayüzü : http://localhost:{FLASK_PORT}")
    print(f"   Tarama modu : {SCAN_MODE} ({SCAN_INTERVAL}s aralık)")
    print(f"   Renk modu   : {CAMERA_COLOR_MODE}")
    print(f"   Çözünürlük  : {CAMERA_WIDTH}x{CAMERA_HEIGHT}")
    if CAMERA_SOURCE == "picamera2":
        print(f"   Kamera      : Raspberry Pi CSI kamera (picamera2)")
    elif CAMERA_SOURCE == "pi":
        print(f"   Kamera      : Raspberry Pi stream")
        print(f"   Pi URL      : {PI_STREAM_URL}")
        print()
        print("   [!] Pi IP farklıysa tekrar çalıştır:")
        print(f"       python webcam_web.py --pi-ip <PI_IP_ADRESI>")
        print(f"       Örnek: python webcam_web.py --pi-ip 192.168.4.1")
    else:
        print(f"   Kamera      : Yerel webcam (index {CAM_INDEX})")
    print("=" * 60 + "\n")
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False, threaded=True)
