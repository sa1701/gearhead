"""Keep a model run from cooking the laptop: call before every model request."""
from __future__ import annotations

import subprocess
import time

STOP_C, WAIT_C, RESUME_C = 95, 88, 78


def gpu_temp() -> int | None:
    """Degrees C, or None when there is no NVIDIA card to read."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10, check=True).stdout
        return int(out.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def stay_cool() -> int | None:
    """Wait while the GPU is hot, and stop the run if it reaches the limit."""
    temp = gpu_temp()
    if temp is not None and temp >= STOP_C:
        raise SystemExit(f"GPU at {temp}C, so the run stopped. Finished rows are saved.")
    if temp is not None and temp >= WAIT_C:
        while (temp := gpu_temp()) is not None and temp > RESUME_C:
            time.sleep(3)
    return temp
