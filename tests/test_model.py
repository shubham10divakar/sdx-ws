import json

import httpx2 as httpx
import pytest
from typer.testing import CliRunner

from sdx_ws import LocalModel, ModelError, Settings, cli, model

URL = "http://127.0.0.1:7731"
HELLO = [{"role": "user", "content": "private question"}]


class Server:
    def __init__(self, version="1.4.0", status=200, reply=None, title="freeaiagent"):
        self.version, self.status, self.title = version, status, title
        self.reply = reply if reply is not None else {
            "choices": [{"message": {"content": '{"answer": true}'}}],
            "freeaiagent": {"backend": "ollama", "local": True}}
        self.chats = []

    def __call__(self, request):
        if request.url.path == "/openapi.json":
            return httpx.Response(200, json={"info": {"title": self.title, "version": self.version}})
        self.chats.append(json.loads(request.content))
        return httpx.Response(self.status, json=self.reply)


def connect(server, **settings):
    s = Settings(**{"server_url": URL, **settings})
    return LocalModel(s, _transport=httpx.MockTransport(server))


def test_chat_pins_the_backend_and_asks_for_local_only():
    server = Server()
    schema = {"type": "object"}
    assert connect(server).chat(HELLO, schema=schema, max_tokens=9) == '{"answer": true}'
    sent = server.chats[0]
    assert (sent["backend"], sent["model"], sent["local_only"]) == ("ollama", "qwen2.5:7b", True)
    assert (sent["temperature"], sent["max_tokens"]) == (0, 9)
    assert sent["response_format"]["json_schema"]["schema"] == schema


@pytest.mark.parametrize("version", ["1.3.0", "1.2.9", "0.9"])
def test_old_server_never_gets_the_question(version):
    server = Server(version=version)
    with pytest.raises(ModelError, match="1.4.0 or later"):
        connect(server).chat(HELLO)
    assert server.chats == []


@pytest.mark.parametrize("version", ["1.4.0", "1.10.0", "2.0", "1.4.1rc1"])
def test_newer_servers_are_accepted(version):
    assert connect(Server(version=version)).connect() == version


def test_other_program_on_the_port_never_gets_the_question():
    server = Server(title="something else")
    with pytest.raises(ModelError, match="Something other"):
        connect(server).chat(HELLO)
    assert server.chats == []


def test_server_elsewhere_is_refused_when_local_only():
    with pytest.raises(ModelError, match="not on this computer"):
        connect(Server(), server_url="http://192.168.1.5:7731")
    connect(Server(), server_url="http://192.168.1.5:7731", local_only=False).chat(HELLO)


@pytest.mark.parametrize("ran", [{"local": False}, {"local": None}, {}])
def test_reply_must_confirm_it_was_local(ran):
    reply = {"choices": [{"message": {"content": "hi"}}], "freeaiagent": ran}
    with pytest.raises(ModelError, match="didn't confirm"):
        connect(Server(reply=reply)).chat(HELLO)
    assert connect(Server(reply=reply), local_only=False).chat(HELLO) == "hi"


def test_server_error_text_is_passed_on():
    with pytest.raises(ModelError, match="Nothing was sent"):
        connect(Server(status=503, reply={"detail": "Nothing was sent."})).chat(HELLO)


def test_missing_ollama_model_says_how_to_install_it():
    with pytest.raises(ModelError, match="ollama pull nope:1b"):
        connect(Server(status=503, reply={"detail": "model is not confirmed to run here"}),
                model="nope:1b").chat(HELLO)


@pytest.mark.parametrize("reply", [{}, {"choices": []}, [], {"choices": [{"message": {}}]}])
def test_unreadable_reply(reply):
    with pytest.raises(ModelError):
        connect(Server(reply=reply)).chat(HELLO)


def test_nothing_running_gives_a_clear_message():
    def down(request):
        raise httpx.ConnectError("refused", request=request)
    with pytest.raises(ModelError, match="freeaiagent start"):
        connect(down).chat(HELLO)


def test_timeout_gives_a_clear_message():
    server = Server()

    def slow(request):
        if request.url.path == "/openapi.json":
            return server(request)
        raise httpx.ReadTimeout("slow", request=request)
    with pytest.raises(ModelError, match="within 180 seconds"):
        connect(slow).chat(HELLO)


def test_a_server_we_start_is_stopped_again(monkeypatch):
    server, log = Server(), []

    class Proc:
        code = None
        def poll(self): return self.code
        def terminate(self): log.append("stop"); self.code = 0
        def wait(self, timeout=None): return 0

    def start(cmd, **kw):
        log.append(cmd[2:])
        return Proc()

    def reply(request):
        if not log:
            raise httpx.ConnectError("refused", request=request)
        return server(request)

    monkeypatch.setattr(model.subprocess, "Popen", start)
    monkeypatch.setattr(model, "discover_port", lambda: 7731)
    with LocalModel(Settings(), _transport=httpx.MockTransport(reply)) as m:
        m.chat(HELLO)
    assert log == [["freeaiagent", "start", "--port", "7731"], "stop"]


@pytest.mark.parametrize("text,code,shown", [
    ('{"answer": true}', 0, "Ready"), ('{"answer": false}', 0, "larger model"),
    ("Yes!", 1, "right format"), ('{"answ', 1, "right format"),
])
def test_check_command(monkeypatch, tmp_path, text, code, shown):
    server = Server(reply={"choices": [{"message": {"content": text}}],
                           "freeaiagent": {"local": True}})
    monkeypatch.setattr(cli, "LocalModel",
                        lambda s: LocalModel(s, _transport=httpx.MockTransport(server)))
    f = tmp_path / "s.toml"
    f.write_text(f'server_url = "{URL}"')
    r = CliRunner().invoke(cli.app, ["check", "--config", str(f)])
    assert r.exit_code == code
    assert shown in r.output
