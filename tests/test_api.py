from unittest.mock import Mock

import api
from config import set_api_host


class DummyResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.text = text

    def json(self):
        return self._json


def test_download_client_update_includes_new_credentials(monkeypatch):
    set_api_host("localhost")
    existing = [
        {
            "id": 7,
            "implementation": "QBittorrent",
            "name": "qBittorrent",
            "fields": [{"name": "host", "value": "old-host"}],
        }
    ]
    schema = [
        {
            "implementation": "QBittorrent",
            "fields": [
                {"name": "host", "value": ""},
                {"name": "port", "value": 0},
                {"name": "username", "value": ""},
                {"name": "password", "value": ""},
                {"name": "tvCategory", "value": ""},
                {"name": "movieCategory", "value": ""},
            ],
        }
    ]
    put_calls = []

    def fake_get(url, **kwargs):
        if url.endswith("/downloadclient"):
            return DummyResponse(200, existing)
        if url.endswith("/downloadclient/schema"):
            return DummyResponse(200, schema)
        raise AssertionError(url)

    def fake_put(url, json=None, **kwargs):
        put_calls.append((url, json))
        return DummyResponse(202)

    monkeypatch.setattr(api.requests, "get", fake_get)
    monkeypatch.setattr(api.requests, "put", fake_put)
    monkeypatch.setattr(
        api.requests, "post", Mock(side_effect=AssertionError("POST not expected"))
    )

    ok, message = api.configure_download_client(
        "sonarr", "api-key", "admin", "new-password"
    )

    assert ok is True
    assert message == "Updated"
    assert put_calls[0][0].endswith("/api/v3/downloadclient/7")
    payload = put_calls[0][1]
    fields = {field["name"]: field["value"] for field in payload["fields"]}
    assert fields["host"] == "qbittorrent"
    assert fields["port"] == 8080
    assert fields["username"] == "admin"
    assert fields["password"] == "new-password"
    assert fields["tvCategory"] == "tv"


def test_download_client_creation_uses_categories(monkeypatch):
    set_api_host("localhost")
    schema = [
        {
            "implementation": "QBittorrent",
            "fields": [
                {"name": "host", "value": ""},
                {"name": "port", "value": 0},
                {"name": "username", "value": ""},
                {"name": "password", "value": ""},
                {"name": "movieCategory", "value": ""},
            ],
        }
    ]
    posted = []

    def fake_get(url, **kwargs):
        if url.endswith("/downloadclient"):
            return DummyResponse(200, [])
        if url.endswith("/downloadclient/schema"):
            return DummyResponse(200, schema)
        raise AssertionError(url)

    def fake_post(url, json=None, **kwargs):
        posted.append(json)
        return DummyResponse(201)

    monkeypatch.setattr(api.requests, "get", fake_get)
    monkeypatch.setattr(api.requests, "post", fake_post)

    ok, message = api.configure_download_client(
        "radarr", "api-key", "admin", "password123"
    )

    assert ok is True
    assert message == ""
    fields = {field["name"]: field["value"] for field in posted[0]["fields"]}
    assert fields["host"] == "qbittorrent"
    assert fields["movieCategory"] == "movies"
    assert fields["username"] == "admin"


def test_prowlarr_link_uses_internal_container_urls(monkeypatch):
    set_api_host("localhost")
    schema = [
        {
            "implementation": "Sonarr",
            "fields": [
                {"name": "prowlarrUrl", "value": ""},
                {"name": "baseUrl", "value": ""},
                {"name": "apiKey", "value": ""},
            ],
        }
    ]
    posted = []

    def fake_get(url, **kwargs):
        if url.endswith("/applications"):
            return DummyResponse(200, [])
        if url.endswith("/applications/schema"):
            return DummyResponse(200, schema)
        raise AssertionError(url)

    def fake_post(url, json=None, **kwargs):
        posted.append(json)
        return DummyResponse(201)

    monkeypatch.setattr(api.requests, "get", fake_get)
    monkeypatch.setattr(api.requests, "post", fake_post)

    ok, message = api.configure_prowlarr_app(
        "prowlarr-key", "sonarr", "sonarr-key"
    )

    assert ok is True
    assert message == ""
    assert posted[0]["name"] == "Sonarr"
    fields = {field["name"]: field["value"] for field in posted[0]["fields"]}
    assert fields["prowlarrUrl"] == "http://prowlarr:9696"
    assert fields["baseUrl"] == "http://sonarr:8989"
    assert fields["apiKey"] == "sonarr-key"


def test_servarr_credentials_put_uses_api_version(monkeypatch):
    set_api_host("localhost")
    put_calls = []

    def fake_get(url, **kwargs):
        if url.endswith("/api/v1/config/host"):
            return DummyResponse(200, {"id": 3})
        raise AssertionError(url)

    def fake_put(url, json=None, **kwargs):
        put_calls.append((url, json))
        return DummyResponse(202)

    monkeypatch.setattr(api.requests, "get", fake_get)
    monkeypatch.setattr(api.requests, "put", fake_put)

    ok, message = api.set_servarr_credentials(
        "prowlarr", "api-key", "admin", "password123"
    )

    assert ok is True
    assert message == ""
    assert put_calls[0][0].endswith("/api/v1/config/host/3")
    assert put_calls[0][1]["username"] == "admin"
    assert put_calls[0][1]["password"] == "password123"
    assert put_calls[0][1]["authenticationMethod"] == "forms"
