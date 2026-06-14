#!/usr/bin/env python3
"""
diagnose_prediction.py - test one saved camera image with model variants.

Use this after saving dashboard debug images. It checks crop size, ROI position,
color swap, and preprocessing modes against the same model.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from run_models import load_model_for_inference, predict_image_with_loaded_model


LABELS = ("defective", "non-defective")
DEFECTIVE_LABEL = "defective"


def crop_image(image: Image.Image, ratio: float, center_x: float, center_y: float) -> Image.Image:
    if ratio >= 1.0:
        return image

    w, h = image.size
    crop_w = max(1, int(w * ratio))
    crop_h = max(1, int(h * ratio))
    cx = int(w * center_x)
    cy = int(h * center_y)
    left = max(0, min(w - crop_w, cx - crop_w // 2))
    top = max(0, min(h - crop_h, cy - crop_h // 2))
    return image.crop((left, top, left + crop_w, top + crop_h))


def swap_red_blue(image: Image.Image) -> Image.Image:
    array = np.asarray(image.convert("RGB"))
    return Image.fromarray(array[:, :, ::-1])


def score_result(result: dict[str, object]) -> tuple[float, float]:
    raw = np.asarray(result.get("raw", []), dtype=np.float32)
    if raw.ndim == 2 and raw.shape[1] >= 2:
        return float(raw[0][0]), float(raw[0][1])
    return 0.0, 0.0


def parse_float_list(value: str) -> list[float]:
    return [float(item.strip()) for item in value.split(",") if item.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose model prediction on one saved image")
    parser.add_argument("image", help="Saved image path")
    parser.add_argument("--model", default=str(PROJECT_DIR / "models" / "cup_defect.keras"))
    parser.add_argument("--crops", default="1.0,0.70,0.55,0.45,0.35,0.25")
    parser.add_argument("--centers-x", default="0.35,0.50,0.65")
    parser.add_argument("--centers-y", default="0.45,0.60,0.75")
    parser.add_argument("--preprocessing", default="none", choices=("none", "rescale_1_255", "mobilenet_v2"))
    args = parser.parse_args()

    image_path = Path(args.image).expanduser().resolve()
    if not image_path.exists():
        print(f"Image not found: {image_path}", file=sys.stderr)
        return 1

    model_path = Path(args.model).expanduser().resolve()
    if not model_path.exists():
        print(f"Model not found: {model_path}", file=sys.stderr)
        return 1

    image = Image.open(image_path).convert("RGB")
    model = load_model_for_inference(model_path)

    rows = []
    for color_name, color_image in (("as_saved", image), ("red_blue_swapped", swap_red_blue(image))):
        for crop in parse_float_list(args.crops):
            centers_x = [0.5] if crop >= 1.0 else parse_float_list(args.centers_x)
            centers_y = [0.5] if crop >= 1.0 else parse_float_list(args.centers_y)
            for center_x in centers_x:
                for center_y in centers_y:
                    test_image = crop_image(color_image, crop, center_x, center_y)
                    result = predict_image_with_loaded_model(
                        model,
                        model_path.name,
                        test_image,
                        LABELS,
                        threshold=0.5,
                        defective_label=DEFECTIVE_LABEL,
                        preprocessing=args.preprocessing,
                    )
                    defective_score, non_defective_score = score_result(result)
                    rows.append(
                        (
                            non_defective_score,
                            defective_score,
                            str(result["label"]),
                            color_name,
                            crop,
                            center_x,
                            center_y,
                        )
                    )

    rows.sort(reverse=True)
    print(f"Image: {image_path}")
    print(f"Model: {model_path}")
    print("Top results by non-defective score:")
    print("non-defective  defective  label           color             crop   cx    cy")
    for non_defective_score, defective_score, label, color_name, crop, center_x, center_y in rows[:20]:
        print(
            f"{non_defective_score:12.1%}  {defective_score:9.1%}  "
            f"{label:<14} {color_name:<17} {crop:4.2f}  {center_x:4.2f}  {center_y:4.2f}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
