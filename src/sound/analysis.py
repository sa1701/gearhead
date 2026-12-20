"""Read a WAV recording and find its click events with plain signal processing.

No audio library and no model: the standard-library `wave` module reads the file and
numpy does the maths. The output is the "recording" object the 3D viewer plays against:

    {"duration": 10.72, "peaks": [0..1, ...], "clicks": [0.41, ...], "label": "car_5.wav"}

How clicks are found:
 1. Take the first difference of the signal. That boosts sharp edges and cuts hum and rumble.
 2. Measure its loudness (RMS) over 4 ms windows, once per millisecond: the "envelope".
 3. Work out the quiet background level of the envelope (the median of each half second).
 4. A click is an envelope peak at least CLICK_RATIO times the background, above an absolute
    floor, and the loudest within 25 ms. Peaks closer than MIN_GAP seconds count once.
"""
from __future__ import annotations

import io
import wave

import numpy as np

MAX_BYTES = 8 * 1024 * 1024        # largest upload accepted
MAX_SECONDS = 120.0
MIN_SECONDS = 0.5
PEAK_BARS = 200

HOP_S = 0.001                       # envelope step
WIN_S = 0.004                       # envelope window
BLOCK_S = 0.5                       # background level is measured per block this long
CLICK_RATIO = 4.0                   # a click is this many times louder than the background
ABS_FLOOR = 3e-4                    # about -70 dB full scale: nothing quieter is ever a click
MIN_GAP = 0.04                      # seconds; two peaks closer than this are one click
SEARCH_S = 0.025                    # a click must be the loudest within this many seconds


class AudioError(ValueError):
    """The upload cannot be used. The message is safe to show the person."""


class UnsupportedFormat(AudioError):
    """The file is not a WAV (HTTP 415)."""


def sniff(data: bytes) -> str:
    """Name the container from its first bytes: 'wav', 'mp3', or 'unknown'."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "mp3"
    return "unknown"


def decode_wav(data: bytes) -> tuple[np.ndarray, int]:
    """PCM WAV (8, 16, 24 or 32 bit) to mono float samples in -1..1, and the sample rate."""
    kind = sniff(data)
    if kind == "mp3":
        raise UnsupportedFormat(
            "MP3 files cannot be read by the server (it has no MP3 decoder). Convert it to WAV, "
            "or attach it in the browser, which converts it for you.")
    if kind != "wav":
        raise UnsupportedFormat("That is not a WAV file. Attach a .wav recording.")
    try:
        with wave.open(io.BytesIO(data)) as w:
            ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if sr < 4000 or sr > 192000:
                raise AudioError(f"Unsupported sample rate: {sr} Hz.")
            if n / sr > MAX_SECONDS + 1:
                raise AudioError(f"The recording is longer than {int(MAX_SECONDS)} seconds.")
            raw = w.readframes(n)
    except (wave.Error, EOFError) as e:
        raise AudioError("The WAV file could not be read (only uncompressed PCM is supported).") from e
    if not raw:
        raise AudioError("The recording is empty.")
    if width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        x = np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw[: len(raw) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float32) / float(1 << 23)
    elif width == 4:
        x = np.frombuffer(raw[: len(raw) // 4 * 4], "<i4").astype(np.float32) / 2147483648.0
    else:
        raise AudioError("Unsupported WAV sample size.")
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return x, sr


def peaks_of(x: np.ndarray, bars: int = PEAK_BARS) -> list[float]:
    """Loudest absolute sample in each of `bars` equal slices, scaled so the loudest is 1."""
    a = np.abs(x)
    top = float(a.max()) if a.size else 0.0
    if top < 1e-9:
        return [0.0] * bars
    edges = np.linspace(0, a.size, bars + 1).astype(int)
    out = [float(a[lo:max(hi, lo + 1)].max()) / top for lo, hi in zip(edges[:-1], edges[1:])]
    return [round(v, 3) for v in out]


def envelope(x: np.ndarray, sr: int) -> tuple[np.ndarray, float]:
    """Loudness of the sharp edges in the signal, one value per HOP_S. Returns (env, frame_seconds)."""
    d = np.diff(x.astype(np.float64), prepend=float(x[0]))
    hop, win = max(1, int(sr * HOP_S)), max(2, int(sr * WIN_S))
    cs = np.concatenate(([0.0], np.cumsum(d * d)))
    starts = np.arange(0, max(1, len(d) - win), hop)
    env = np.sqrt(np.maximum(cs[starts + win] - cs[starts], 0.0) / win)
    return env, hop / sr


def background(env: np.ndarray, frame_s: float) -> np.ndarray:
    """Quiet level of the envelope: the median of each half second, joined smoothly."""
    block = max(1, int(BLOCK_S / frame_s))
    nblocks = max(1, len(env) // block)
    meds = np.array([np.median(env[i * block:(i + 1) * block if i < nblocks - 1 else len(env)])
                     for i in range(nblocks)])
    centres = (np.arange(nblocks) + 0.5) * block
    return np.interp(np.arange(len(env)), centres, meds)


def find_clicks(x: np.ndarray, sr: int) -> tuple[list[float], list[float]]:
    """Times (seconds) of the clicks, and how far each stands above the background (a ratio)."""
    env, frame_s = envelope(x, sr)
    if env.size < 3:
        return [], []
    base = np.maximum(background(env, frame_s), ABS_FLOOR / CLICK_RATIO)
    thr = np.maximum(base * CLICK_RATIO, ABS_FLOOR)
    half = max(1, int(SEARCH_S / frame_s))
    padded = np.pad(env, half, mode="constant")
    local_max = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1).max(axis=1)
    cand = np.flatnonzero((env >= local_max) & (env > thr))
    picked: list[int] = []
    for i in cand[np.argsort(-env[cand])]:            # loudest first, then drop near neighbours
        if all(abs(int(i) - j) * frame_s >= MIN_GAP for j in picked):
            picked.append(int(i))
    picked.sort()
    times = [round((i * frame_s) + WIN_S / 2, 3) for i in picked]
    ratios = [round(float(env[i] / base[i]), 2) for i in picked]
    return times, ratios


def analyze(data: bytes, label: str = "recording") -> dict:
    """Everything the UI and the diagnosis need: the viewer's recording object plus click strengths."""
    if len(data) > MAX_BYTES:
        raise AudioError(f"That file is too large (limit {MAX_BYTES // (1024 * 1024)} MB).")
    x, sr = decode_wav(data)
    duration = len(x) / sr
    if duration < MIN_SECONDS:
        raise AudioError("The recording is too short (under half a second).")
    if duration > MAX_SECONDS:
        raise AudioError(f"The recording is longer than {int(MAX_SECONDS)} seconds.")
    clicks, strength = find_clicks(x, sr)
    return {
        "duration": round(duration, 3),
        "peaks": peaks_of(x),
        "clicks": clicks,
        "label": label,
        "strength": strength,
        "silent": bool(np.abs(x).max() < 1e-3),
    }
