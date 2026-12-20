"""The local model only words the audio verdict; it can never change it."""
from src.sound import explain
from src.sound.diagnosis import BASIS, diagnose
from tests.test_audio import clicky, post, wav_bytes, wheel_clicks


class FakeModel:
    def __init__(self, reply="A worn joint fits.", boom=False):
        self.reply, self.boom, self.calls = reply, boom, []

    def complete(self, system, messages, max_tokens=4096, **kw):
        if self.boom:
            raise TimeoutError("slow")
        self.calls.append((system, messages[0]["content"]))
        return self.reply


def _sure():
    n = 14
    clicks = [0.5 + i * 0.35 for i in range(n)]
    d = diagnose(clicks, [5.0] * n, 6.0)
    assert d["sure"]
    return d


def test_prompt_contains_the_features_and_the_verdict(monkeypatch):
    d, m = _sure(), FakeModel()
    monkeypatch.setattr(explain, "_local_provider", lambda: m)
    explain.explanation(d)
    prompt = m.calls[0][1]
    assert d["verdict"] in prompt and f"{d['features']['clicks']} in" in prompt
    assert f"{d['features']['rate']:.1f} per second" in prompt and str(d["confidence"]) in prompt


def test_model_text_is_added_and_says_based_solely_on_the_recording(monkeypatch):
    monkeypatch.setattr(explain, "_local_provider", lambda: FakeModel("<think>x</think> A worn joint fits."))
    text = explain.with_explanation(_sure())["explanation"]
    assert text.startswith("A worn joint fits.") and BASIS in text and "think" not in text


def test_model_cannot_change_part_or_confidence(monkeypatch):
    d = _sure()
    monkeypatch.setattr(explain, "_local_provider",
                        lambda: FakeModel("It is the engine, confidence 99. " + BASIS))
    out = explain.with_explanation(d)
    assert {k: v for k, v in out.items() if k != "explanation"} == d


def test_fallback_when_ollama_is_down_or_times_out(monkeypatch):
    d = _sure()
    monkeypatch.setattr(explain, "_local_provider", lambda: FakeModel(boom=True))
    assert explain.with_explanation(d) == d
    monkeypatch.setattr(explain, "_local_provider", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert explain.with_explanation(d) == d
    monkeypatch.setattr(explain, "_local_provider", lambda: FakeModel("  "))
    assert explain.with_explanation(d) == d


def test_unsure_result_never_calls_the_model(monkeypatch):
    m = FakeModel()
    monkeypatch.setattr(explain, "_local_provider", lambda: m)
    d = diagnose([1.0, 4.0], [5.0, 5.0], 8.0)
    assert explain.with_explanation(d) == d and not m.calls


def test_endpoint_adds_explanation_and_keeps_the_verdict(monkeypatch):
    wav = wav_bytes(clicky(wheel_clicks()))
    plain = post("/api/audio/diagnose", wav).json()["diagnosis"]
    assert "explanation" not in plain
    monkeypatch.setattr(explain, "_local_provider", lambda: FakeModel())
    d = post("/api/audio/diagnose", wav).json()["diagnosis"]
    assert d.pop("explanation").startswith("A worn joint")
    assert d == plain


def _reply(monkeypatch, text):
    monkeypatch.setattr(explain, "_local_provider", lambda: FakeModel(text))
    return explain.with_explanation(_sure())


def _numbers():
    d = _sure()
    f = d["features"]
    return d, f


def test_correct_numbers_pass(monkeypatch):
    d, f = _numbers()
    text = (f"It found {f['clicks']} clicks in {f['duration']:.1f} seconds, about {f['rate']:.1f} "
            f"a second, and {round(f['regular'] * 100)}% of gaps were regular. Confidence {d['confidence']} out of 80.")
    assert _reply(monkeypatch, text).get("explanation", "").startswith("It found")


def test_rounded_numbers_and_number_words_pass(monkeypatch):
    d, f = _numbers()
    words = {14: "fourteen"}
    n = words.get(f["clicks"], str(f["clicks"]))
    out = _reply(monkeypatch, f"It heard {n} clicks in about {round(f['duration'])} seconds.")
    assert "explanation" in out


def test_wrong_click_count_is_discarded(monkeypatch):
    d, f = _numbers()
    assert _reply(monkeypatch, f"It found {f['clicks'] + 5} clicks.") == d
    assert _reply(monkeypatch, "It found twenty clicks.") == d


def test_wrong_duration_is_discarded(monkeypatch):
    d, f = _numbers()
    assert _reply(monkeypatch, f"{f['clicks']} clicks in {f['duration'] + 3:.1f} seconds.") == d


def test_invented_percentage_is_discarded(monkeypatch):
    d, f = _numbers()
    assert _reply(monkeypatch, f"{round(f['regular'] * 100) - 30}% of gaps were regular.") == d
    assert _reply(monkeypatch, "About 37% of the sound was clicking.") == d


def test_vague_intensity_claims_are_discarded(monkeypatch):
    d = _sure()
    for t in ("This shows a high click rate.", "The clicking is very fast.",
              "It is a severe problem.", "Clicks came rapidly."):
        assert _reply(monkeypatch, t) == d


def test_text_without_numbers_still_passes(monkeypatch):
    assert "explanation" in _reply(monkeypatch, "A worn joint fits. Have a mechanic check it.")
