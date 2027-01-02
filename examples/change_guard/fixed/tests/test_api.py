def test_create_task(client):
    response = client.post("/api/tasks", params={"title": "demo"})
    assert response.status_code == 200
