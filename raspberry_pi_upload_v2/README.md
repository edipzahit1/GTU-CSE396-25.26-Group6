# Raspberry Pi Core Controller

This folder contains the Python-side runtime for the quality-control prototype.
The Arduino sketch owns motors, servo, and IR sensors. The Raspberry Pi owns
camera capture, model inference, FIFO decision matching, sorting commands, and
local logs.

## Files

- `config.json` - serial, belt, camera, model, label, queue, image, and log settings.
- `pi_controller.py` - MOD-09 controller. Reads `TRIGGER`/`GATE` from Arduino and sends sorting commands.
- `run_models.py` - CLI/model utility and shared inference helpers.
- `stream_server.py` - live camera/model preview using the same configured model.
- `models/` - trained `.keras` / `.h5` files.
- `team_tools/` - extra scripts from the team upload for Pi streaming and local tests.
- `team_dashboard/` - team Flask dashboard / PC-side stream consumer.
- `captures/manual_tests/` - manual camera/model test images.

## Core Run Commands

```bash
python3 pi_controller.py --check-config
python3 pi_controller.py
```

The controller starts the belt, queues one AI decision for each `TRIGGER`, and
sends `SORT_PASS` or `SORT_REJECT` when `GATE` arrives. It stops the belt on
unsafe states such as empty gate queue, queue overflow, camera/model failure, or
Arduino `ERR:*`.

## Calibration Notes

Before running with real sorting hardware, confirm:

- `model_name` points to the final model file.
- `labels` order matches the trained model output.
- `defective_label` is the label that should route to `SORT_REJECT`.
- `BELT_SPEED`, servo angles, and IR sensor positions match the physical build.

Full MOD-04/MOD-05 web dashboard integration is intentionally left for the next
step. This version writes local JSONL logs to the path configured by `log_path`.
