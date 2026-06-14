#!/usr/bin/env python3

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any

from run_models import (
    PROJECT_DIR,
    capture_image,
    load_model_for_inference,
    parse_labels,
    predict_image_with_loaded_model,
    resolve_model_path,
    resolve_models_dir,
)


DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.json"


class ControllerError(RuntimeError):
    pass


@dataclass(frozen=True)
class ControllerConfig:
    serial_device: str
    baud_rate: int
    belt_speed_us: int
    belt_direction: int
    queue_depth: int
    models_dir: Path
    model_name: str
    labels: tuple[str, ...]
    defective_label: str
    preprocessing: str
    threshold: float
    camera_index: int
    capture_width: int
    capture_height: int
    save_images: bool
    image_dir: Path
    log_path: Path
    serial_timeout_sec: float
    startup_delay_sec: float


def resolve_project_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = PROJECT_DIR / path
    return path.resolve()


def load_config(path: Path) -> ControllerConfig:
    data = json.loads(path.read_text(encoding="utf-8"))
    models_dir = resolve_models_dir(data.get("models_dir", "models"))
    image_dir = resolve_project_path(data.get("image_dir", "captures"))
    log_path = resolve_project_path(data.get("log_path", "logs/inspection.jsonl"))
    labels = parse_labels(data.get("labels", ["defect", "ok"]))

    config = ControllerConfig(
        serial_device=str(data.get("serial_device", "/dev/ttyACM0")),
        baud_rate=int(data.get("baud_rate", 115200)),
        belt_speed_us=int(data.get("belt_speed_us", 1000)),
        belt_direction=int(data.get("belt_direction", 0)),
        queue_depth=int(data.get("queue_depth", 8)),
        models_dir=models_dir,
        model_name=str(data["model_name"]),
        labels=labels,
        defective_label=str(data.get("defective_label", "defect")),
        preprocessing=str(data.get("preprocessing", "none")),
        threshold=float(data.get("threshold", 0.5)),
        camera_index=int(data.get("camera_index", 0)),
        capture_width=int(data.get("capture_width", 1280)),
        capture_height=int(data.get("capture_height", 720)),
        save_images=bool(data.get("save_images", True)),
        image_dir=image_dir,
        log_path=log_path,
        serial_timeout_sec=float(data.get("serial_timeout_sec", 0.1)),
        startup_delay_sec=float(data.get("startup_delay_sec", 2.0)),
    )
    validate_config(config)
    return config


def validate_config(config: ControllerConfig) -> None:
    if config.baud_rate <= 0:
        raise ValueError("baud_rate must be positive")
    if not 200 <= config.belt_speed_us <= 5000:
        raise ValueError("belt_speed_us must be between 200 and 5000")
    if config.belt_direction not in (0, 1):
        raise ValueError("belt_direction must be 0 or 1")
    if config.queue_depth <= 0:
        raise ValueError("queue_depth must be positive")
    if not config.models_dir.exists():
        raise FileNotFoundError(f"models_dir not found: {config.models_dir}")
    resolve_model_path(config.models_dir, config.model_name)
    if config.defective_label not in config.labels:
        raise ValueError("defective_label must exist in labels")
    if config.preprocessing not in {"none", "rescale_1_255", "mobilenet_v2"}:
        raise ValueError("preprocessing must be none, rescale_1_255, or mobilenet_v2")
    if not 0.0 <= config.threshold <= 1.0:
        raise ValueError("threshold must be between 0.0 and 1.0")
    if config.capture_width <= 0 or config.capture_height <= 0:
        raise ValueError("capture dimensions must be positive")
    if config.serial_timeout_sec <= 0 or config.startup_delay_sec < 0:
        raise ValueError("serial_timeout_sec must be positive and startup_delay_sec must be non-negative")


class SerialLink:
    def __init__(self, device: str, baud_rate: int, timeout: float, startup_delay: float) -> None:
        try:
            import serial
        except Exception as exc:
            raise ControllerError("pyserial is required: pip install pyserial") from exc

        self._serial = serial.Serial(device, baud_rate, timeout=timeout)
        time.sleep(startup_delay)

    def send(self, command: str) -> None:
        if not command.endswith("\n"):
            command += "\n"
        self._serial.write(command.encode("ascii"))
        self._serial.flush()
        print(f">> {command.rstrip()}")

    def read_line(self) -> str | None:
        raw = self._serial.readline()
        if not raw:
            return None
        line = raw.decode("ascii", errors="replace").strip()
        if line:
            print(f"<< {line}")
        return line or None

    def close(self) -> None:
        self._serial.close()


class PiController:
    def __init__(self, config: ControllerConfig) -> None:
        self.config = config
        model_path = resolve_model_path(config.models_dir, config.model_name)
        self.model_name = model_path.name
        self.model = load_model_for_inference(model_path)
        self.serial = SerialLink(
            config.serial_device,
            config.baud_rate,
            config.serial_timeout_sec,
            config.startup_delay_sec,
        )
        self.queue: deque[dict[str, Any]] = deque(maxlen=config.queue_depth)
        self.product_id = 0
        self.running = False
        self.error: str | None = None

    def start(self) -> None:
        self.config.log_path.parent.mkdir(parents=True, exist_ok=True)
        if self.config.save_images:
            self.config.image_dir.mkdir(parents=True, exist_ok=True)

        self.send_startup_commands()
        self.running = True
        print("Controller running. Press Ctrl+C to stop.")

        while self.running:
            line = self.serial.read_line()
            if line is None:
                continue
            self.handle_line(line)

    def send_startup_commands(self) -> None:
        self.serial.send(f"BELT_DIR:{self.config.belt_direction}")
        self.serial.send(f"BELT_SPEED:{self.config.belt_speed_us}")
        self.serial.send("BELT_START")

    def handle_line(self, line: str) -> None:
        if line == "TRIGGER":
            self.handle_trigger()
        elif line == "GATE":
            self.handle_gate()
        elif line.startswith("ERR:"):
            self.fail(f"Arduino error: {line}")
        elif line in {"BELT_OK", "SORT_OK", "SORT_READY"}:
            return
        elif line.startswith("STATUS:"):
            return
        else:
            print(f"Ignoring unknown Arduino line: {line}")

    def handle_trigger(self) -> None:
        if len(self.queue) >= self.config.queue_depth:
            self.fail("Sort queue overflow")
            return

        self.product_id += 1
        image_path = self.next_image_path(self.product_id) if self.config.save_images else None
        try:
            image = capture_image(
                image_path,
                self.config.camera_index,
                self.config.capture_width,
                self.config.capture_height,
            )
            result = predict_image_with_loaded_model(
                self.model,
                self.model_name,
                image,
                self.config.labels,
                self.config.threshold,
                self.config.defective_label,
                self.config.preprocessing,
            )
        except Exception as exc:
            self.fail(f"Inspection failed: {exc}")
            return

        decision = {
            "product_id": self.product_id,
            "timestamp": time.time(),
            "image_path": str(image_path) if image_path is not None else None,
            **result,
        }
        self.queue.append(decision)
        self.write_log({**decision, "event": "inspection_queued", "queue_size": len(self.queue)})
        print(
            f"Queued product {self.product_id}: {decision['label']} "
            f"score={float(decision['score']):.3f} defective={decision['is_defective']}"
        )

    def handle_gate(self) -> None:
        if not self.queue:
            self.fail("Gate event received with empty decision queue")
            return

        decision = self.queue.popleft()
        command = "SORT_REJECT" if decision["is_defective"] else "SORT_PASS"
        self.serial.send(command)
        self.write_log({**decision, "event": "sort_sent", "sort_command": command, "queue_size": len(self.queue)})
        print(f"Sorted product {decision['product_id']} with {command}")

    def next_image_path(self, product_id: int) -> Path:
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        return self.config.image_dir / f"product_{product_id:05d}_{timestamp}.jpg"

    def write_log(self, entry: dict[str, Any]) -> None:
        safe_entry = dict(entry)
        safe_entry.pop("raw", None)
        with self.config.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(safe_entry, sort_keys=True) + "\n")

    def fail(self, reason: str) -> None:
        self.error = reason
        print(f"ERROR: {reason}", file=sys.stderr)
        self.write_log({"event": "error", "reason": reason, "timestamp": time.time(), "queue_size": len(self.queue)})
        try:
            self.serial.send("BELT_STOP")
        finally:
            self.running = False

    def stop(self) -> None:
        try:
            self.serial.send("BELT_STOP")
        finally:
            self.running = False
            self.serial.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Raspberry Pi MOD-09 controller.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to controller config JSON")
    parser.add_argument("--check-config", action="store_true", help="Validate config and model path, then exit")
    args = parser.parse_args()

    try:
        config = load_config(Path(args.config).expanduser().resolve())
    except Exception as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    if args.check_config:
        print("Config OK")
        return 0

    controller: PiController | None = None
    try:
        controller = PiController(config)
        controller.start()
    except KeyboardInterrupt:
        print("Stopping.")
    except Exception as exc:
        print(f"Fatal error: {exc}", file=sys.stderr)
        return 1
    finally:
        if controller is not None:
            controller.stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
