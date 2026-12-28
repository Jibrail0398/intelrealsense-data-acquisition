"""Tests verifying that FastAPI serves the built Vue SPA alongside `/api/v1`."""

from app.core.config import resolve_frontend_dist


def test_frontend_dist_is_discovered():
    dist = resolve_frontend_dist()
    assert dist is not None
    assert (dist / "index.html").is_file()


def test_spa_routes_and_static_assets_served(client):
    # Root and Vue Router history-mode paths return index.html
    for route in ("/", "/capture", "/history", "/settings/camera"):
        res = client.get(route)
        assert res.status_code == 200, f"{route} returned {res.status_code}"
        assert "text/html" in res.headers["content-type"]
        assert '<div id="app"></div>' in res.text

    # Public static file in dist/
    fav = client.get("/favicon.svg")
    assert fav.status_code == 200
    assert "image/svg+xml" in fav.headers["content-type"]

    # Compiled JS asset has proper application/javascript MIME type
    dist = resolve_frontend_dist()
    assert dist is not None
    js_files = list((dist / "assets").glob("*.js"))
    assert js_files, "Expected built JS assets in frontend/dist/assets"
    asset_res = client.get(f"/assets/{js_files[0].name}")
    assert asset_res.status_code == 200
    assert "javascript" in asset_res.headers["content-type"]


def test_unknown_api_route_still_returns_json_404(client):
    res = client.get("/api/v1/does-not-exist")
    assert res.status_code == 404
    body = res.json()
    assert body["error"]["code"] == "not_found"
