"""The 3D part viewer is plain static files: check the server hands them out."""
import pytest
from fastapi.testclient import TestClient

from src.web.server import app

client = TestClient(app)

VIEWER_FILES = [
    ("/static/viewer/partviewer.js", "javascript"),
    ("/static/viewer/part-cv-joint.js", "javascript"),
    ("/static/viewer/parts.js", "javascript"),
    ("/static/viewer/recording.js", "javascript"),
    ("/static/viewer/open.js", "javascript"),
    ("/static/viewer/partviewer.css", "css"),
    ("/static/vendor/three/three.module.min.js", "javascript"),
    ("/static/vendor/three/addons/controls/OrbitControls.js", "javascript"),
    ("/static/vendor/three/addons/environments/RoomEnvironment.js", "javascript"),
]


@pytest.mark.parametrize("path,kind", VIEWER_FILES)
def test_viewer_static_files_are_served(path, kind):
    r = client.get(path)
    assert r.status_code == 200
    assert kind in r.headers["content-type"]
    assert len(r.content) > 100


def test_viewer_page_is_served_and_loads_three_locally():
    r = client.get("/viewer?part=cv-joint")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    html = r.text
    assert "/static/vendor/three/three.module.min.js" in html   # no CDN at runtime
    assert "partviewer.js" in html
    assert "cdn" not in html.lower() and "googleapis" not in html


def test_main_page_still_served():
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("query", [
    "part=unknown", "part=", "part=%3Cscript%3E", "part=cv-joint&view=nope", "part=__proto__",
    "part=cv-joint&t=abc", "view=%00", "part=" + "x" * 500,
])
def test_viewer_page_returns_200_for_odd_query_values(query):
    r = client.get("/viewer?" + query)
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_unknown_part_and_view_have_a_fallback_path():
    page = client.get("/viewer?part=unknown").text
    assert "Unknown part" in page                      # the page shows a message, not a blank
    js = client.get("/static/viewer/partviewer.js").text
    assert "part.defaultView" in js and "Object.hasOwn(part.views, options.view)" in js


def test_no_innerhtml_assignment_uses_a_dynamic_value():
    """innerHTML may only take literals/templates built from the part's own constants,
    never anything from the address bar, an error, or the network."""
    import re
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "src" / "web" / "static"
    files = [static / "viewer.html", *(static / "viewer").glob("*.js")]
    risky = re.compile(r"location|\.search|URLSearchParams|\bq\.get|\bq\.has|\.message|\berr\.|\bfetch\b|document\.cookie|\.hash|\.href")
    found = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"\.innerHTML\s*=(?!=)", text):
            found += 1
            stmt = text[m.end(): text.index(";\n", m.end())] if ";\n" in text[m.end():] else text[m.end():]
            assert not risky.search(stmt), f"{f.name}: innerHTML assigned from a non-constant: {stmt[:120]!r}"
    assert found > 0
