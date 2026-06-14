"""
pi_camera_stream.py — Raspberry Pi Kamera HTTP Stream Sunucusu
==============================================================
Bu dosyayı Raspberry Pi'de çalıştır.
PC'deki webcam_web.py bu stream'i okuyacak.

Desteklenen kamera modelleri:
  - Raspberry Pi Camera Module (CSI)  → picamera2 kullanılır
  - USB Webcam bağlı Pi              → OpenCV kullanılır

Kullanım (Pi terminalinde):
  python3 pi_camera_stream.py

Stream URL (PC'de kullan):
  http://<PI_IP_ADRESI>:8080/stream

CSE396 - Group 6
"""

import io
import time
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

# ─── CONFIG ──────────────────────────────────────────────────────────────────
STREAM_PORT    = 8080
FRAME_WIDTH    = 3280
FRAME_HEIGHT   = 2464
FPS_TARGET     = 8

# Kamera tipi: "picamera2" veya "opencv"
# picamera2 → Pi Camera Module (CSI ribbon cable)
# opencv    → USB webcam veya eski picamera
CAMERA_TYPE = "picamera2"

# OpenCV kullanıyorsan hangi index? (genellikle 0)
OPENCV_CAM_INDEX = 0

# ─── KAMERA BAŞLAT ────────────────────────────────────────────────────────────
frame_lock    = threading.Lock()
current_frame = None   # bytes (JPEG)

def init_picamera2():
    """picamera2 ile kamera başlat (Pi Camera Module için)."""
    global current_frame
    try:
        from picamera2 import Picamera2
        cam = Picamera2()
        config = cam.create_video_configuration(
            main={"size": (FRAME_WIDTH, FRAME_HEIGHT), "format": "RGB888"}
        )
        cam.configure(config)
        cam.start()
        print(f"[Kamera] picamera2 başlatıldı ({FRAME_WIDTH}x{FRAME_HEIGHT})")

        import cv2
        import numpy as np

        while True:
            # picamera2'den numpy array al
            array = cam.capture_array()
            # BGR'a çevir (OpenCV için)
            bgr = cv2.cvtColor(array, cv2.COLOR_RGB2BGR)
            _, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])
            with frame_lock:
                current_frame = jpeg.tobytes()
            time.sleep(1.0 / FPS_TARGET)

    except Exception as e:
        print(f"[Kamera] picamera2 HATASI: {e}")
        print("[Kamera] OpenCV moduna geçiliyor...")
        init_opencv()


def init_opencv():
    """OpenCV ile kamera başlat (USB webcam veya fallback)."""
    global current_frame
    import cv2

    cap = cv2.VideoCapture(OPENCV_CAM_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
    cap.set(cv2.CAP_PROP_FPS,          FPS_TARGET)

    if not cap.isOpened():
        print(f"[Kamera] OpenCV ile kamera {OPENCV_CAM_INDEX} açılamadı!")
        return

    print(f"[Kamera] OpenCV kamera {OPENCV_CAM_INDEX} başlatıldı")

    while True:
        ret, frame = cap.read()
        if ret:
            _, jpeg = frame_to_jpeg(frame)
            with frame_lock:
                current_frame = jpeg.tobytes()
        time.sleep(1.0 / FPS_TARGET)


def frame_to_jpeg(frame):
    import cv2
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])


# ─── HTTP SUNUCU ─────────────────────────────────────────────────────────────
class StreamHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass   # Sessiz log (terminali kirletme)

    def do_GET(self):
        if self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            print(f"[Stream] İstemci bağlandı: {self.client_address[0]}")
            try:
                while True:
                    with frame_lock:
                        jpeg = current_frame

                    if jpeg is None:
                        time.sleep(0.05)
                        continue

                    self.wfile.write(
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n"
                        + jpeg + b"\r\n"
                    )
                    time.sleep(1.0 / FPS_TARGET)

            except (BrokenPipeError, ConnectionResetError):
                print(f"[Stream] İstemci bağlantısı kesildi: {self.client_address[0]}")

        elif self.path == "/snapshot":
            # Tek frame döndür (test için)
            with frame_lock:
                jpeg = current_frame

            if jpeg is None:
                self.send_response(503)
                self.end_headers()
                return

            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(jpeg)

        elif self.path == "/":
            # Basit HTML test sayfası
            html = b"""<!DOCTYPE html>
<html><head><title>Pi Kamera Stream</title></head>
<body style="background:#111;color:#eee;font-family:monospace;text-align:center;padding:40px">
<h2>Raspberry Pi Kamera Stream</h2>
<img src="/stream" style="max-width:640px;border:2px solid #333;border-radius:8px">
<p style="color:#666;margin-top:16px">Bu adresi PC'deki webcam_web.py'ye gir:<br>
<code style="color:#4ade80">http://&lt;PI_IP&gt;:8080/stream</code></p>
</body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)

        else:
            self.send_response(404)
            self.end_headers()


# ─── BAŞLAT ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 55)
    print("   RASPBERRYPİ KAMERA STREAM SUNUCUSU")
    print("=" * 55)
    print(f"   Kamera tipi : {CAMERA_TYPE}")
    print(f"   Çözünürlük  : {FRAME_WIDTH}x{FRAME_HEIGHT} @ {FPS_TARGET}fps")
    print(f"   Stream URL  : http://<PI_IP>:{STREAM_PORT}/stream")
    print(f"   Snapshot URL: http://<PI_IP>:{STREAM_PORT}/snapshot")
    print(f"   Test sayfası: http://<PI_IP>:{STREAM_PORT}/")
    print("=" * 55 + "\n")

    # Kamera thread'ini başlat
    if CAMERA_TYPE == "picamera2":
        cam_thread = threading.Thread(target=init_picamera2, daemon=True)
    else:
        cam_thread = threading.Thread(target=init_opencv, daemon=True)

    cam_thread.start()

    # İlk frame gelene kadar bekle
    print("[Başlat] Kamera başlatılıyor...")
    timeout = 10
    while current_frame is None and timeout > 0:
        time.sleep(0.5)
        timeout -= 0.5

    if current_frame is None:
        print("[UYARI] Kamera başlatılamadı! Stream sunucu yine de başlatılıyor...")
    else:
        print("[Başlat] Kamera hazır ✓")

    # HTTP sunucuyu başlat
    server = HTTPServer(("0.0.0.0", STREAM_PORT), StreamHandler)
    print(f"[Sunucu] Port {STREAM_PORT} dinleniyor... (Ctrl+C ile durdur)\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Sunucu] Durduruldu.")
        server.shutdown()
