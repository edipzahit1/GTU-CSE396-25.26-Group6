#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path
import sys
from typing import Any

import cv2
import numpy as np
from PIL import Image


MODEL_EXTENSIONS = {".keras", ".h5", ".pt"}
DEFAULT_LABELS = ("defect", "ok")
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_MODELS_DIR = PROJECT_DIR / "models"
LABEL_ALIASES = {
    "defective": {"defective", "defect", "faulty", "bad", "hatali", "hatalı"},
    "non-defective": {"nondefective", "non-defective", "non_defective", "normal", "ok", "good", "healthy"},
}


def normalize_label_name(label: str) -> str:
    return str(label).strip().lower().replace("_", "-").replace(" ", "-")


def labels_match(label: str, target: str) -> bool:
    normalized_label = normalize_label_name(label)
    normalized_target = normalize_label_name(target)
    aliases = LABEL_ALIASES.get(normalized_target, {normalized_target})
    normalized_aliases = {normalize_label_name(alias) for alias in aliases}
    return normalized_label == normalized_target or normalized_label in normalized_aliases


def _prepend_local_venv_site_packages() -> None:
    venv_root = Path.home() / "qc-venv"
    lib_dir = venv_root / "lib"
    if not lib_dir.exists():
        return

    for site_packages in sorted(lib_dir.glob("python*/site-packages"), reverse=True):
        site_packages_str = str(site_packages)
        if site_packages_str not in sys.path:
            sys.path.insert(0, site_packages_str)


def find_models(models_dir: Path) -> list[Path]:
    return sorted(
        path for path in models_dir.iterdir()
        if path.is_file() and path.suffix.lower() in MODEL_EXTENSIONS
    )


def resolve_models_dir(path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_DIR / candidate
    return candidate.resolve()


def resolve_model_path(models_dir: Path, model_name: str | None) -> Path:
    model_paths = find_models(models_dir)
    if not model_paths:
        raise FileNotFoundError(f"No .keras, .h5, or .pt files found in {models_dir}")

    if model_name is None:
        raise ValueError("A model filename must be selected; refusing to auto-pick a production model")

    candidate = (models_dir / model_name).resolve()
    if candidate not in model_paths:
        available = ", ".join(path.name for path in model_paths)
        raise FileNotFoundError(f"Model not found in {models_dir}: {model_name}. Available: {available}")
    return candidate


def parse_labels(value: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, str):
        labels = tuple(label.strip() for label in value.split(",") if label.strip())
    else:
        labels = tuple(str(label).strip() for label in value if str(label).strip())
    if not labels:
        raise ValueError("At least one label is required")
    return labels


def capture_image(output_path: Path | None, camera_index: int, width: int, height: int) -> Image.Image:
    try:
        from picamera2 import Picamera2
    except Exception as exc:
        raise RuntimeError(f"Picamera2 is required to capture an image: {exc}") from exc

    camera = Picamera2(camera_num=camera_index)
    config = camera.create_still_configuration(main={"size": (width, height), "format": "RGB888"})
    camera.configure(config)
    camera.start()
    try:
        frame = camera.capture_array()
    finally:
        camera.stop()
        camera.close()

    image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path)
    return image


def capture_live_image(camera, output_path: Path | None) -> Image.Image:
    frame = camera.capture_array()
    image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path)
    return image


def load_image(image_path: Path) -> Image.Image:
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    return Image.open(image_path)


def preprocess_image(
    image: Image.Image,
    target_shape: tuple[int, int, int],
    preprocessing: str = "none",
) -> np.ndarray:
    target_height, target_width = target_shape[0], target_shape[1]
    channels = target_shape[2] if len(target_shape) == 3 else 3
    if channels == 1:
        image = image.convert("L")
    else:
        image = image.convert("RGB")
    resized = image.resize((target_width, target_height))
    array = np.asarray(resized, dtype=np.float32)
    if channels == 1:
        array = np.expand_dims(array, axis=-1)

    if preprocessing == "rescale_1_255" and array.max() > 1.0:
        array = array / 255.0
    elif preprocessing == "mobilenet_v2":
        array = (array / 127.5) - 1.0
    elif preprocessing != "none":
        raise ValueError(f"Unsupported preprocessing mode: {preprocessing}")

    return np.expand_dims(array, axis=0)


def load_model_for_inference(model_path: Path):
    _prepend_local_venv_site_packages()
    if model_path.suffix.lower() == ".pt":
        try:
            from ultralytics import YOLO
        except Exception as exc:
            raise RuntimeError(
                "Ultralytics YOLO model cannot start because a dependency is missing "
                f"or broken: {type(exc).__name__}: {exc}. "
                "CPU PyTorch should be installed with apt, not pip: "
                "sudo apt-get install -y --no-install-recommends python3-torch python3-torchvision"
            ) from exc

        return UltralyticsClassificationAdapter(YOLO(str(model_path)))

    try:
        from tensorflow.keras.models import load_model

        return load_model(model_path, compile=False)
    except Exception:
        os.environ.setdefault("KERAS_BACKEND", "jax")

        import keras
        from keras.src.ops.numpy import Subtract, TrueDivide

        return keras.models.load_model(
            model_path,
            compile=False,
            custom_objects={"TrueDivide": TrueDivide, "Subtract": Subtract},
        )


class UltralyticsClassificationAdapter:
    def __init__(self, model: Any):
        self.model = model
        self.input_shape = None

    def _model_labels(self) -> tuple[str, ...]:
        names = getattr(self.model, "names", None)
        if names is None and hasattr(self.model, "model"):
            names = getattr(self.model.model, "names", None)
        if isinstance(names, dict):
            return tuple(str(names[index]) for index in sorted(names))
        if isinstance(names, (list, tuple)):
            return tuple(str(name) for name in names)
        return ()

    def predict_image(
        self,
        image: Image.Image,
        labels: tuple[str, ...],
        model_name: str,
        defective_label: str,
    ) -> dict[str, object]:
        results = self.model.predict(
            source=np.asarray(image.convert("RGB")),
            imgsz=224,
            verbose=False,
        )
        if not results:
            raise RuntimeError(f"No YOLO prediction result returned for {model_name}")

        probs = getattr(results[0], "probs", None)
        if probs is None:
            raise RuntimeError(f"{model_name} did not return classification probabilities")

        values = probs.data.detach().cpu().numpy().astype(float)
        model_labels = self._model_labels()
        active_labels = model_labels if len(model_labels) == len(values) else labels
        return prediction_to_result(
            np.expand_dims(values, axis=0),
            active_labels,
            model_name,
            threshold=0.5,
            defective_label=defective_label,
        )


def prediction_to_result(
    prediction: Any,
    labels: tuple[str, ...],
    model_name: str,
    threshold: float = 0.5,
    defective_label: str = "defect",
) -> dict[str, object]:
    prediction = np.asarray(prediction)
    raw_values = prediction.tolist()

    if prediction.ndim == 2 and prediction.shape[1] == 1:
        score = float(prediction[0][0])
        label = labels[1] if score >= threshold and len(labels) > 1 else labels[0]
    elif prediction.ndim == 2 and prediction.shape[1] > 1:
        index = int(np.argmax(prediction[0]))
        score = float(prediction[0][index])
        label = labels[index] if index < len(labels) else f"class_{index}"
    else:
        label = "unknown"
        score = 0.0

    return {
        "label": label,
        "labels": labels,
        "score": score,
        "is_defective": labels_match(label, defective_label),
        "model_name": model_name,
        "timestamp": time.time(),
        "raw": raw_values,
    }


def predict_image_with_loaded_model(
    model: Any,
    model_name: str,
    image: Image.Image,
    labels: tuple[str, ...],
    threshold: float = 0.5,
    defective_label: str = "defect",
    preprocessing: str = "none",
) -> dict[str, object]:
    if hasattr(model, "predict_image"):
        return model.predict_image(image, labels, model_name, defective_label)

    input_shape = model.input_shape
    if isinstance(input_shape, list):
        input_shape = input_shape[0]
    if len(input_shape) < 4 or input_shape[1] is None or input_shape[2] is None:
        raise ValueError(f"Unsupported input shape for {model_name}: {input_shape}")

    batch = preprocess_image(
        image,
        (input_shape[1], input_shape[2], input_shape[3] if len(input_shape) > 3 and input_shape[3] is not None else 3),
        preprocessing,
    )
    if hasattr(model, "predict"):
        prediction = model.predict(batch, verbose=0)
    else:
        prediction = model(batch, training=False)
    return prediction_to_result(prediction, labels, model_name, threshold, defective_label)


def predict_with_model(
    model_path: Path,
    image: Image.Image,
    labels: tuple[str, ...],
    threshold: float = 0.5,
    defective_label: str = "defect",
    preprocessing: str = "none",
) -> dict[str, object]:
    model = load_model_for_inference(model_path)
    return predict_image_with_loaded_model(model, model_path.name, image, labels, threshold, defective_label, preprocessing)


def print_prediction(result: dict[str, object]) -> None:
    print(f"Model: {result['model_name']}")
    print(f"Raw prediction: {result['raw']}")
    print(f"Score: {float(result['score']):.6f}")
    print(f"Predicted class: {result['label']}")
    print(f"Defective: {result['is_defective']}")



def main() -> int:
    parser = argparse.ArgumentParser(description="Capture one photo from Raspberry Pi Camera Module 2 and run model inference.")
    parser.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR), help="Path to the models directory")
    parser.add_argument("--model", default=None, help="Specific model file to use")
    parser.add_argument("--camera-index", type=int, default=0, help="Camera index for Picamera2")
    parser.add_argument("--width", type=int, default=3280, help="Capture width")
    parser.add_argument("--height", type=int, default=2464, help="Capture height")
    parser.add_argument("--save-image", default="captured.jpg", help="Path to save the captured image")
    parser.add_argument("--no-save-image", action="store_true", help="Do not save the captured image")
    parser.add_argument("--image", default=None, help="Run inference on an existing image file instead of capturing a new one")
    parser.add_argument("--labels", default="defective,non-defective", help="Comma-separated class labels used for predictions")
    parser.add_argument("--threshold", type=float, default=0.5, help="Binary classification threshold")
    parser.add_argument("--defective-label", default="defective", help="Label treated as rejected/defective")
    parser.add_argument(
        "--preprocessing",
        default="none",
        choices=("none", "rescale_1_255", "mobilenet_v2"),
        help="Input preprocessing before the model. Use none when preprocessing is embedded in the model.",
    )
    parser.add_argument("--loop", action="store_true", help="Keep capturing and predicting new camera frames")
    parser.add_argument("--interval", type=float, default=0.0, help="Seconds to wait between loop iterations")
    args = parser.parse_args()

    try:
        labels = parse_labels(args.labels)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    models_dir = resolve_models_dir(args.models_dir)
    if not models_dir.exists():
        print(f"Models directory not found: {models_dir}", file=sys.stderr)
        return 1

    try:
        if args.model is None:
            model_paths = find_models(models_dir)
            if not model_paths:
                raise FileNotFoundError(f"No .keras, .h5, or .pt files found in {models_dir}")
        else:
            model_paths = [resolve_model_path(models_dir, args.model)]
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.image is not None:
        image_path = Path(args.image).expanduser().resolve()
        try:
            image = load_image(image_path)
        except Exception as exc:
            print(f"Failed to load image: {exc}", file=sys.stderr)
            return 1
        print(f"Using image: {image_path}")
    else:
        output_path = None if args.no_save_image else Path(args.save_image).expanduser().resolve()

    if any(path.suffix.lower() in {".keras", ".h5"} for path in model_paths):
        try:
            import tensorflow  # noqa: F401
        except Exception as exc:
            print("TensorFlow is not installed, so the script will try Keras/JAX instead.", file=sys.stderr)
            print("Install it with: pip install keras jax jaxlib pillow h5py", file=sys.stderr)
            print(f"TensorFlow import error: {exc}", file=sys.stderr)

    if args.loop and args.image is None:
        try:
            from picamera2 import Picamera2
        except Exception as exc:
            print(f"Picamera2 is required for loop mode: {exc}", file=sys.stderr)
            return 1

        camera = Picamera2(camera_num=args.camera_index)
        config = camera.create_still_configuration(main={"size": (args.width, args.height), "format": "RGB888"})
        camera.configure(config)
        camera.start()
        try:
            while True:
                image = capture_live_image(camera, output_path)
                if output_path is not None:
                    print(f"Saved captured image to {output_path}")

                for model_path in model_paths:
                    print()
                    try:
                        result = predict_with_model(model_path, image, labels, args.threshold, args.defective_label, args.preprocessing)
                        print_prediction(result)
                    except Exception as exc:
                        print(f"Failed to run inference with {model_path.name}: {exc}", file=sys.stderr)

                if args.interval > 0:
                    time.sleep(args.interval)
        except KeyboardInterrupt:
            print("Stopped.")
        finally:
            camera.stop()
            camera.close()
    else:
        failures = 0
        if args.image is None:
            output_path = None if args.no_save_image else Path(args.save_image).expanduser().resolve()
            try:
                image = capture_image(output_path, args.camera_index, args.width, args.height)
            except Exception as exc:
                print(f"Failed to capture image: {exc}", file=sys.stderr)
                return 1

            if output_path is not None:
                print(f"Saved captured image to {output_path}")

        for model_path in model_paths:
            print()
            try:
                result = predict_with_model(model_path, image, labels, args.threshold, args.defective_label, args.preprocessing)
                print_prediction(result)
            except Exception as exc:
                failures += 1
                print(f"Failed to run inference with {model_path.name}: {exc}", file=sys.stderr)

        if failures:
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
