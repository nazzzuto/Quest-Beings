import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_login_page_loads(client):
    assert client.get("/login").status_code == 200


def test_signup_page_loads(client):
    assert client.get("/signup").status_code == 200


def test_privacy_page_loads(client):
    assert client.get("/privacy").status_code == 200


def test_admin_blocked_for_guests(client):
    response = client.get("/admin")
    assert response.status_code in (302, 401, 403)