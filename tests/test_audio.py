"""Sound upload: click detection, endpoint validation and the wording of the guess.
Every recording is generated here, so nothing depends on a real car sound."""
import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.sound import analysis
from src.sound.diagnosis import BASIS, diagnose
from src.web.server import app

client = TestClient(app)
SR = 22050


def wav_bytes(sig, sr=SR):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(sig, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def clicky(times, seconds=8.0, hum=0.15):
    """A sine hum with a short noise burst at each time."""
    rng = np.random.default_rng(3)
    t = np.arange(int(SR * seconds)) / SR
    sig = hum * np.sin(2 * np.pi * 180 * t) + 0.01 * rng.standard_normal(t.size)
    k = np.arange(int(0.004 * SR))
    for c in times:
        i = int(c * SR)
        sig[i:i + k.size] += 0.7 * rng.standard_normal(k.size) * np.exp(-k / (0.001 * SR))
    return sig


def wheel_clicks(first=0.5, last=7.5, gap=0.35):
    out, t = [], first
    while t < last:
        out.append(t)
        t += gap * (1 + 0.2 * np.sin(t))       # the gap drifts, like a wheel changing speed
    return out


def post(path, data, name="car.wav"):
    return client.post(f"{path}?filename={name}", content=data, headers={"content-type": "audio/wav"})


def test_counts_clicks_and_duration():
    times = wheel_clicks()
    rec = analysis.analyze(wav_bytes(clicky(times)), "car.wav")
    assert rec["duration"] == pytest.approx(8.0, abs=0.01)
    assert len(rec["clicks"]) == len(times)
    for found, true in zip(rec["clicks"], times):
        assert found == pytest.approx(true, abs=0.02)
    assert len(rec["peaks"]) == analysis.PEAK_BARS and max(rec["peaks"]) == 1.0
    assert rec["clicks"] == sorted(rec["clicks"]) and rec["label"] == "car.wav"


def test_pure_noise_has_no_clicks():
    noise = 0.2 * np.random.default_rng(1).standard_normal(SR * 6)
    assert analysis.analyze(wav_bytes(noise))["clicks"] == []


def test_silence_is_silent_and_not_sure():
    rec = analysis.analyze(wav_bytes(np.zeros(SR * 3)))
    assert rec["clicks"] == [] and rec["silent"] and set(rec["peaks"]) == {0.0}
    d = diagnose(rec["clicks"], rec["strength"], rec["duration"], rec["silent"])
    assert not d["sure"] and d["headline"] == "Not sure" and d["confidence"] is None


def test_a_steady_hum_is_not_clicks():
    t = np.arange(SR * 4) / SR
    assert analysis.analyze(wav_bytes(0.5 * np.sin(2 * np.pi * 220 * t)))["clicks"] == []


def test_rhythmic_clicks_give_a_cv_joint_guess_with_honest_wording():
    r = post("/api/audio/diagnose", wav_bytes(clicky(wheel_clicks())), "car_5.wav")
    assert r.status_code == 200
    body = r.json()
    d = body["diagnosis"]
    assert d["sure"] and d["verdict"] == "Worn outer CV joint" and d["part_id"] == "cv-joint"
    assert d["headline"] == "Best guess" and d["basis"] == BASIS
    assert 35 <= d["confidence"] <= 80                      # capped: a heuristic never claims certainty
    assert d["heuristic"] is True and "not a trained model" in d["caveat"]
    rec = body["recording"]
    assert set(rec) == {"duration", "peaks", "clicks", "label"} and rec["label"] == "car_5.wav"


def test_few_clicks_say_not_sure():
    r = post("/api/audio/diagnose", wav_bytes(clicky([1.0, 4.0])))
    d = r.json()["diagnosis"]
    assert not d["sure"] and d["headline"] == "Not sure" and d["part_id"] is None
    assert d["confidence"] is None


def test_irregular_clicks_are_not_called_a_cv_joint():
    rng = np.random.default_rng(7)
    times = sorted(rng.uniform(0.5, 7.5, 14))
    times = [t for i, t in enumerate(times) if i == 0 or t - times[i - 1] > 0.08]
    d = post("/api/audio/diagnose", wav_bytes(clicky(times))).json()["diagnosis"]
    assert d["verdict"] != "Worn outer CV joint"


def test_analyze_returns_only_the_recording():
    r = post("/api/audio/analyze", wav_bytes(clicky(wheel_clicks())))
    assert r.status_code == 200 and set(r.json()) == {"duration", "peaks", "clicks", "label"}


def test_too_large_upload_is_refused():
    r = post("/api/audio/analyze", b"RIFF" + b"\0" * (analysis.MAX_BYTES + 10))
    assert r.status_code == 413 and "too large" in r.json()["detail"]


def test_wrong_type_is_refused():
    r = post("/api/audio/analyze", b"%PDF-1.4 not audio at all, just text", "x.pdf")
    assert r.status_code == 415 and "WAV" in r.json()["detail"]


def test_mp3_gets_a_clear_message():
    r = post("/api/audio/analyze", b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\0" * 200, "car_5.mp3")
    assert r.status_code == 415 and "MP3" in r.json()["detail"]


def test_empty_body_and_truncated_wav_are_refused():
    assert post("/api/audio/analyze", b"").status_code == 400
    assert post("/api/audio/analyze", wav_bytes(np.zeros(SR))[:30]).status_code == 400


def test_too_short_and_too_long_recordings_are_refused():
    assert post("/api/audio/analyze", wav_bytes(np.zeros(1000))).status_code == 400
    r = post("/api/audio/analyze", wav_bytes(np.zeros(8000 * 130), sr=8000))
    assert r.status_code == 400 and "longer" in r.json()["detail"]


def test_stereo_is_mixed_down():
    sig = clicky(wheel_clicks())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(np.repeat((sig * 32767).astype("<i2"), 2).tobytes())
    assert len(analysis.analyze(buf.getvalue())["clicks"]) == len(wheel_clicks())


def test_recording_viewer_accepts_the_shape():
    """The viewer's setRecording needs exactly these fields."""
    rec = post("/api/audio/analyze", wav_bytes(clicky(wheel_clicks()))).json()
    assert isinstance(rec["duration"], float) and all(0 <= p <= 1 for p in rec["peaks"])
    assert all(0 <= c <= rec["duration"] for c in rec["clicks"])


def _hdr(ch=1, sr=22050, w=2, data=b"", datalen=None, fmt_cut=None):
    import struct
    f = struct.pack("<HHIIHH", 1, ch, sr, (sr * ch * w) & 0xFFFFFFFF, (ch * w) & 0xFFFF, (w * 8) & 0xFFFF)
    size = 16
    if fmt_cut is not None:
        f, size = f[:fmt_cut], fmt_cut
    body = b"WAVEfmt " + struct.pack("<I", size) + f + b"data" + struct.pack("<I", len(data) if datalen is None else datalen) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.mark.parametrize("blob", [
    _hdr(ch=0), _hdr(sr=0), _hdr(w=0), _hdr(w=5, data=b"\0" * 100),
    _hdr(ch=65535, w=1, sr=192000, data=b"\x80" * 3_000_000),   # 65535 channels
    _hdr(datalen=0xFFFFFFFF, data=b"\1" * 1000),                # header claims 4 GB, 1 KB sent
    _hdr(fmt_cut=6), _hdr(fmt_cut=14), b"RIFF\x04\0\0\0WAVE",    # truncated headers
])
def test_hostile_wav_headers_give_a_clean_400(blob):
    assert post("/api/audio/analyze", blob).status_code == 400


def test_oversize_chunked_upload_without_content_length_is_refused():
    def gen():
        for _ in range(analysis.MAX_BYTES // 65536 + 2):
            yield b"\0" * 65536
    r = client.post("/api/audio/analyze", content=gen(), headers={"content-type": "audio/wav"})
    assert r.status_code == 413


def test_clicks_at_the_same_instant_do_not_divide_by_zero():
    from src.sound.diagnosis import features
    f = features([1.0, 1.0, 1.0, 1.0, 1.0], [1.0] * 5, 5.0)
    assert f["median_gap"] is None and f["regular"] == 0.0
    assert not diagnose([1.0] * 6, [1.0] * 6, 5.0)["sure"]
