import dataclasses
import uuid

from fastapi.testclient import TestClient

from jedalen.api import create_app
from jedalen.auth.passwords import hash_password, verify_password
from jedalen.auth.throttle import LoginThrottle
from jedalen.config import load_settings
from jedalen.container import build_container


def test_password_hash_and_verify():
    h = hash_password("tajne-heslo-123")
    assert verify_password("tajne-heslo-123", h)
    assert not verify_password("zle-heslo", h)


def test_login_throttle_blocks_after_five_failures():
    t = LoginThrottle()
    for _ in range(5):
        assert not t.blocked("u@tuke.sk")
        t.record_failure("u@tuke.sk")
    assert t.blocked("u@tuke.sk")
    t.reset("u@tuke.sk")
    assert not t.blocked("u@tuke.sk")


def test_auth_and_ownership_flow(pg_url):
    settings = dataclasses.replace(load_settings(), database_url=pg_url)
    container = build_container(settings)
    app = create_app(container)
    suffix = uuid.uuid4().hex[:8]
    email_a = f"test-a-{suffix}@example.com"
    email_b = f"test-b-{suffix}@example.com"

    with TestClient(app) as client:
        # neprihlásený hosť môže prezerať košík aj odporúčanie, ale nie /api/me či /api/auth/demo
        assert client.get("/api/me").status_code == 401
        assert client.get("/api/auth/demo").status_code == 404
        assert client.post("/api/cart", json={"items": []}).status_code == 200
        assert client.post("/api/recommend", json={"tier": "1"}).status_code == 200

        # registrácia
        r = client.post("/api/auth/register", json={"email": email_a, "name": "Test A", "password": "heslo1234"})
        assert r.status_code == 201
        assert r.json()["name"] == "Test A"

        # duplicitný e-mail -> 409
        r = client.post("/api/auth/register", json={"email": email_a, "name": "Test A2", "password": "heslo1234"})
        assert r.status_code == 409

        # pridanie vlastného nákupu
        r = client.post("/api/ledger", json={"date": "2026-11-28", "amount": 4.5, "canteen": "Bufet TUKE (Letná 9)"})
        assert r.status_code == 200
        entry_id = r.json()["entries"][0]["id"]

        # oprava vlastného ručného nákupu (4,50 -> 4,30): prepočíta denný súčet, záznam ostane jeden
        r = client.put(f"/api/ledger/{entry_id}",
                       json={"date": "2026-11-28", "amount": 4.30, "canteen": "Bufet TUKE (Letná 9)"})
        assert r.status_code == 200
        updated = r.json()
        assert [e["id"] for e in updated["entries"]] == [entry_id]
        assert updated["entries"][0]["amount"] == 4.30 and updated["eligible"] == 4.30

        # odhlásenie a registrácia druhého používateľa
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/me").status_code == 401
        r = client.post("/api/auth/register", json={"email": email_b, "name": "Test B", "password": "heslo1234"})
        assert r.status_code == 201

        # cudzí nákup sa nedá zmazať ani upraviť
        r = client.delete(f"/api/ledger/{entry_id}")
        assert r.status_code == 200
        assert r.json()["ok"] is False
        r = client.put(f"/api/ledger/{entry_id}",
                       json={"date": "2026-11-28", "amount": 9.99, "canteen": "Bufet TUKE (Letná 9)"})
        assert r.status_code == 403

        # zlé heslo 5x -> 401, potom 429
        client.post("/api/auth/logout")
        for _ in range(5):
            assert client.post("/api/auth/login", json={"email": email_a, "password": "zle-heslo"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": email_a, "password": "zle-heslo"}).status_code == 429

        # úspešné prihlásenie
        r = client.post("/api/auth/login", json={"email": email_b, "password": "heslo1234"})
        assert r.status_code == 200
        assert r.json()["email"] == email_b

        # zmena avatara
        assert client.put("/api/me/avatar", json={"avatar_url": "not-an-image"}).status_code == 422
        r = client.put("/api/me/avatar", json={"avatar_url": "data:image/png;base64,AAAA"})
        assert r.status_code == 200 and r.json()["avatar_url"] == "data:image/png;base64,AAAA"
        r = client.put("/api/me/avatar", json={"avatar_url": None})
        assert r.status_code == 200 and r.json()["avatar_url"] is None

        # zmena e-mailu (zlé heslo -> 401, duplicitný -> 409, platný -> 200)
        assert client.patch("/api/me/email", json={"email": f"new-{email_b}", "password": "zle"}).status_code == 401
        assert client.patch("/api/me/email", json={"email": email_a, "password": "heslo1234"}).status_code == 409
        new_email_b = f"new-{email_b}"
        r = client.patch("/api/me/email", json={"email": new_email_b, "password": "heslo1234"})
        assert r.status_code == 200 and r.json()["email"] == new_email_b

        # zmena hesla
        assert client.patch("/api/me/password", json={"current_password": "zle", "new_password": "noveheslo123"}).status_code == 401
        assert client.patch("/api/me/password", json={"current_password": "heslo1234", "new_password": "noveheslo123"}).status_code == 200
        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"email": new_email_b, "password": "noveheslo123"}).status_code == 200


def test_recommend_rate_limit(pg_url):
    settings = dataclasses.replace(load_settings(), database_url=pg_url, ai_rate_limit=2)
    app = create_app(build_container(settings))
    with TestClient(app) as client:
        assert client.post("/api/recommend", json={"tier": "1"}).status_code == 200
        assert client.post("/api/recommend", json={"tier": "1"}).status_code == 200
        assert client.post("/api/recommend", json={"tier": "1"}).status_code == 429
