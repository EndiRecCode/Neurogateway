import json
import secrets

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway.main import app

endpoint = "/v1/chat/completions"
body = {"model": "auto", "messages": [{"role": "user", "content": "Hello"}]}
usage = {"prompt_tokens": 12, "completion_tokens": 3}
answer = {
    "choices": [{"message": {"role": "assistant", "content": "World"}}],
    "usage": usage,
}
frame = 'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
done = "data: [DONE]\n\n"
config = {
    "model": "test",
    "priority": 1,
    "enabled": True,
    "key": "test-only-secret",
    "input_price": 1,
    "output_price": 2,
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ["NG_ADMIN", "NG_TOKEN", "NG_MASTER"]:
        monkeypatch.setenv(k, secrets.token_urlsafe(32))
    monkeypatch.setenv("NG_DB", str(tmp_path / "gateway.db"))
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434/v1")
    with TestClient(app) as c:
        c.headers["Authorization"] = "Bearer " + app.state.admin
        yield c


@pytest.fixture
def upstream(client, monkeypatch):
    class Queue:
        calls = []
        results = []

        def handle(self, request):
            self.calls.append(request)
            result = self.results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

    queue = Queue()
    test = httpx.AsyncClient(transport=httpx.MockTransport(queue.handle))
    monkeypatch.setattr(app.state, "client", test)
    yield queue
    client.portal.call(test.aclose)


def state(c):
    return c.get("/admin/state").json()


def enable(c, name="groq"):
    assert c.put("/admin/providers/" + name, json=config).is_success


def test_auth(client):
    client.headers.clear()
    assert client.get("/health").is_success
    assert client.get("/v1/models").status_code == 401
    client.headers["authorization"] = "Bearer " + app.state.token
    assert client.get("/admin/state").status_code == 401
    assert [r["id"] for r in client.get("/v1/models").json()["data"]] == [
        "auto",
        "ollama",
    ]


def test_keys(client):
    enable(client)
    db = app.state.db
    assert config["key"] not in str(state(client))
    assert (
        config["key"].encode()
        not in db.query("SELECT secret FROM providers WHERE name='groq'")[0]["secret"]
    )
    path = "/admin/providers/groq"
    assert client.put(path, json={**config, "key": None}).is_success
    assert db.secret("groq") == config["key"]
    assert client.put(path, json={**config, "key": "", "enabled": False}).is_success
    assert db.secret("groq") is None
    r = client.put(path, json={**config, "priority": 0})
    assert r.status_code == 422 and config["key"] not in r.text


@pytest.mark.parametrize(
    "name,host",
    [
        ("fireworks", "api.fireworks.ai"),
        ("openrouter", "openrouter.ai"),
        ("groq", "api.groq.com"),
    ],
)
def test_direct(client, upstream, name, host):
    enable(client, name)
    upstream.results.append(httpx.Response(200, json=answer))
    r = client.post(endpoint, json={**body, "model": name})
    assert r.json() == answer
    req = upstream.calls[0]
    assert (
        req.url.host == host
        and req.headers["authorization"] == "Bearer " + config["key"]
    )
    assert json.loads(req.content)["model"] == "test"
    totals = state(client)["stats"]["totals"]
    assert totals["cost"] == pytest.approx(0.000018)
    assert totals["tokens"] == 15


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(429),
        httpx.Response(503),
        httpx.ConnectError("offline"),
        httpx.ReadTimeout("late"),
        httpx.Response(200, json={}),
    ],
)
def test_failover(client, upstream, failure):
    enable(client)
    upstream.results.extend([failure, httpx.Response(200, json=answer)])
    r = client.post(endpoint, json=body)
    assert (
        r.headers["x-neuro-attempts"] == "2"
        and r.headers["x-neuro-provider"] == "ollama"
    )
    assert "authorization" not in upstream.calls[-1].headers
    assert state(client)["stats"]["totals"]["retries"] == 1


def test_stream(client, upstream):
    enable(client)
    upstream.results.extend(
        [
            httpx.Response(
                200, text='data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
            ),
            httpx.Response(
                200,
                text=frame
                + "data: "
                + json.dumps({"usage": usage, "choices": []})
                + "\n\n"
                + done,
            ),
        ]
    )
    r = client.post(endpoint, json={**body, "stream": True})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-neuro-provider"] == "ollama"
    assert r.text.endswith(done) and "Hello" in r.text and "usage" not in r.text
    assert state(client)["stats"]["totals"]["tokens"] == 15


def test_interrupted(client, upstream):
    enable(client)
    upstream.results.append(httpx.Response(200, text=frame))
    r = client.post(endpoint, json={**body, "stream": True})
    assert "Stream interrupted" in r.text and len(upstream.calls) == 1
    assert state(client)["stats"]["totals"]["errors"] == 1


def test_memory(client, upstream):
    path = "/admin/characters"
    character = {
        "name": "Ada",
        "prompt": "Respond briefly",
        "turns": 1,
        "memory": "My cat is Pip",
    }
    cid = client.post(path, json=character).json()["id"]
    for session, count in [("a", 2), ("a", 4), ("a", 4), ("b", 2)]:
        upstream.results.append(httpx.Response(200, json=answer))
        assert client.post(
            endpoint, json={**body, "character": cid, "session": session}
        ).is_success
        messages = json.loads(upstream.calls[-1].content)["messages"]
        assert len(messages) == count and "Pip" in messages[0]["content"]
    assert len(app.state.db.query("SELECT * FROM history")) == 2
    assert client.put(path + f"/{cid}", json={**character, "turns": 0}).is_success
    assert not app.state.db.query("SELECT * FROM history")
    assert client.delete(path + f"/{cid}").is_success
    assert not state(client)["characters"]


def test_validation(client):
    assert client.post(endpoint, json={**body, "model": "missing"}).status_code == 404
    assert client.post(endpoint, json={**body, "temperature": 3}).status_code == 422
    assert client.post(endpoint, json={**body, "session": "abc"}).status_code == 400
    assert client.post(endpoint, json={"long": "a" * 530000}).status_code == 413


def test_exhaustion(client, upstream):
    upstream.results.append(httpx.Response(401, text="secret upstream response"))
    r = client.post(endpoint, json=body)
    assert r.status_code == 502 and "secret" not in r.text


def test_limit(client):
    for _ in range(120):
        client.post(endpoint, json={**body, "model": "missing"})
    assert client.post(endpoint, json=body).status_code == 429


def test_clear_during_completion(client):
    cid = client.post("/admin/characters", json={"name": "Ada", "turns": 2}).json()[
        "id"
    ]
    db = app.state.db
    revision = db.revisions.get(cid, 0)
    client.delete(f"/admin/characters/{cid}/memory")
    db.remember(cid, "session", "question", "answer", 2, revision)
    assert db.query("SELECT * FROM history") == []


def test_usage_extension(client, upstream):
    enable(client)
    chunk = {
        "choices": [{"delta": {}, "finish_reason": "stop"}],
        "x_groq": {"usage": usage},
    }
    upstream.results.append(
        httpx.Response(200, text=frame + "data: " + json.dumps(chunk) + "\n\n" + done)
    )
    r = client.post(
        endpoint,
        json={**body, "stream": True, "stream_options": {"include_usage": True}},
    )
    assert '"prompt_tokens": 12' in r.text
    assert state(client)["stats"]["totals"]["tokens"] == 15


def test_no_cloud_fallback_when_pinned(client, upstream):
    enable(client)
    upstream.results.append(httpx.Response(500))
    assert client.post(endpoint, json={**body, "model": "ollama"}).status_code == 502
    assert len(upstream.calls) == 1
