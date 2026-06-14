from __future__ import annotations

import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pi_controller import DEFAULT_CONFIG_PATH, load_config
from run_models import parse_labels, prediction_to_result


class CoreConfigTests(unittest.TestCase):
    def test_default_config_loads(self) -> None:
        config = load_config(DEFAULT_CONFIG_PATH)
        self.assertEqual(config.baud_rate, 115200)
        self.assertEqual(config.queue_depth, 8)
        self.assertIn(config.defective_label, config.labels)

    def test_parse_labels_rejects_empty(self) -> None:
        with self.assertRaises(ValueError):
            parse_labels("")


class PredictionMappingTests(unittest.TestCase):
    def test_binary_prediction_maps_to_defect_label(self) -> None:
        result = prediction_to_result([[0.2]], ("defect", "ok"), "model.h5")
        self.assertEqual(result["label"], "defect")
        self.assertTrue(result["is_defective"])

    def test_binary_prediction_maps_to_ok_label(self) -> None:
        result = prediction_to_result([[0.8]], ("defect", "ok"), "model.h5")
        self.assertEqual(result["label"], "ok")
        self.assertFalse(result["is_defective"])

    def test_multiclass_prediction_uses_argmax(self) -> None:
        result = prediction_to_result([[0.1, 0.9]], ("defect", "ok"), "model.h5")
        self.assertEqual(result["label"], "ok")
        self.assertFalse(result["is_defective"])


if __name__ == "__main__":
    unittest.main()
