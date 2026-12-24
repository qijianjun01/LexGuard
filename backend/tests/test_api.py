def test_root_serves_frontend_page(api):
    response = api.get("/")

    assert response.status_code == 200
    assert "契盾 LexGuard" in response.text
    assert "/web/app.js" in response.text
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; base-uri 'self'; form-action 'self'; "
        "frame-ancestors 'none'; object-src 'none'; "
        "connect-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:"
    )
    assert response.headers["x-content-type-options"] == "nosniff"


def test_web_assets_are_served_with_fixed_types_and_allowlist(api):
    assets = {
        "app.js": "text/javascript",
        "shared.js": "text/javascript",
        "account.js": "text/javascript",
        "collaboration.js": "text/javascript",
        "review.js": "text/javascript",
        "import.js": "text/javascript",
        "app.css": "text/css",
        "account.css": "text/css",
        "review.css": "text/css",
        "import.css": "text/css",
    }
    for name, media_type in assets.items():
        response = api.get(f"/web/{name}")

        assert response.status_code == 200, name
        assert response.headers["content-type"].startswith(media_type), name
        assert response.headers["x-content-type-options"] == "nosniff", name
        assert response.content, name


def test_web_asset_route_rejects_unknown_paths(api):
    assert api.get("/web/not-allowed.js").status_code == 404
    assert api.get("/web/../backend/lexguard/api.py").status_code == 404
