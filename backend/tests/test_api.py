def test_root_serves_frontend_page(api):
    response = api.get("/")

    assert response.status_code == 200
    assert "契盾 LexGuard" in response.text
    assert "tasks" in response.text
