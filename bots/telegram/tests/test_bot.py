"""Test the bot against a fake Telegram server and a stub for Open Food Facts: no network, no real token."""
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openhalal_bot as bot
import pytest
from openhalal import check

TOKEN = "123456789:AAFakeTokenForTestsOnly_0123456789abcdef"

# One product per verdict, as in the issue: haram, doubtful, certified, no issue, unknown.
PRODUCTS = {
    "30000001": {"product_name": "Gummy bears", "ingredients_text": "sugar, pork gelatin, water"},
    "30000002": {"product_name": "Marshmallows", "ingredients_text": "sugar, gelatin, water"},
    "30000003": {"product_name": "Certified sweets", "ingredients_text": "sugar, salt", "labels_tags": ["en:halal"]},
    "30000004": {"product_name": "Plain biscuits", "ingredients_text": "wheat flour, sugar, salt"},
    "30000005": {"product_name": "Mystery box", "ingredients_text": ""},
    "30000006": {"product_name": "Evil \x00\x1b[31mname\n" + "x" * 300, "ingredients_text": "wine, beer, rum, vodka, whisky, "
                 "pork, bacon, ham, lard, brandy, gin, sake, mead, cider"},
    "30000007": {"ingredients_text": 12, "labels_tags": "en:halal", "additives_tags": [1, "en:e120"]},
}


def stub_lookup(code):
    if code == "40000000":
        raise bot.LookupFailed
    return PRODUCTS.get(code)


class FakeTelegram:
    """Serves scripted updates once, records every sendMessage, and says when the bot has caught up."""

    def __init__(self, updates, token=TOKEN, fail_first=0):
        self.updates = updates
        self.token = token
        self.fail_first = fail_first
        self.sent = []
        self.offsets = []
        self.done = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                status, body = fake.handle(self.path, payload)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def handle(self, path, payload):
        if path.split("/")[1] != f"bot{self.token}":
            return 401, {"ok": False, "description": "Unauthorized"}
        method = path.rsplit("/", 1)[1]
        if method == "getUpdates":
            if self.fail_first > 0:
                self.fail_first -= 1
                return 502, {"ok": False}
            self.offsets.append(payload.get("offset"))
            ids = [u.get("update_id") for u in self.updates if isinstance(u, dict)]
            last = max((i for i in ids if isinstance(i, int)), default=0)
            if payload.get("offset") is not None and payload["offset"] > last:
                self.done.set()
                return 200, {"ok": True, "result": []}
            return 200, {"ok": True, "result": self.updates}
        if method == "sendMessage":
            self.sent.append(payload)
            return 200, {"ok": True, "result": {}}
        return 404, {"ok": False}

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def message(update_id, text, chat_id=1, language_code="en", **extra):
    sender = {"id": chat_id, "is_bot": False, "language_code": language_code}
    return {"update_id": update_id, "message": {"chat": {"id": chat_id}, "from": sender, "text": text, **extra}}


def guarded_stop(fake, limit=100):
    """Stop when the bot has caught up; fail, rather than hang, if it never acknowledges its updates."""
    calls = []

    def stop():
        calls.append(1)
        assert len(calls) < limit, "the bot keeps polling without acknowledging updates"
        return fake.done.is_set()

    return stop


def run_bot(fake, sleep=lambda seconds: None, token=TOKEN):
    bot.run(bot.TelegramClient(token, fake.url), stub_lookup, stop=guarded_stop(fake), sleep=sleep)


def answers(updates, **options):
    with FakeTelegram(updates, **options) as fake:
        run_bot(fake)
    return fake


# --- the five cases of the issue, through the whole loop ----------------------------------------------------


@pytest.mark.parametrize(
    "code, verdict",
    [
        ("30000001", "haram"),
        ("30000002", "doubtful"),
        ("30000003", "halal_certified"),
        ("30000004", "no_forbidden"),
        ("30000005", "unknown"),
    ],
)
def test_bot_answers_each_verdict(code, verdict):
    fake = answers([message(1, code)])
    assert len(fake.sent) == 1
    reply = fake.sent[0]["text"]
    assert reply.startswith(f"{bot.EMOJI[verdict]} {bot.TEXTS['en']['verdicts'][verdict]}")
    assert PRODUCTS[code]["product_name"] in reply
    assert bot.TEXTS["en"]["footer"] in reply
    assert fake.sent[0]["chat_id"] == 1


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_certified_is_the_only_halal_answer(lang):
    for code in PRODUCTS:
        first_line = bot.build_reply(f"{code} {lang}", "en", stub_lookup).splitlines()[0]
        if code == "30000003":
            assert "HALAL" in first_line and "CERTIFI" in first_line, first_line
        else:
            assert "HALAL" not in first_line.upper().replace("HARAM", ""), first_line


def test_reasons_come_from_the_engine():
    reply = bot.build_reply("30000001", "en", stub_lookup)
    expected = check("sugar, pork gelatin, water").to_dict("en")["reasons"][0]
    assert f"- {expected['found']}: {expected['explanation']}" in reply


def test_french_by_suffix_and_by_telegram_language():
    suffix = bot.build_reply("30000001 fr", "en", stub_lookup)
    interface = bot.build_reply("30000001", "fr-CA", stub_lookup)
    assert suffix == interface
    assert suffix.startswith("🔴 HARAM")
    assert bot.TEXTS["fr"]["footer"] in suffix
    assert "interdite" in suffix  # the French explanation of the engine
    assert bot.build_reply("30000001 EN", "fr", stub_lookup) == bot.build_reply("30000001", "en", stub_lookup)


def test_unknown_language_falls_back_to_english():
    for code in (None, "", "ar", 5, ["fr"]):
        assert bot.build_reply("30000004", code, stub_lookup).startswith("⚪ NO FORBIDDEN")


def test_not_found_and_open_food_facts_down():
    assert bot.build_reply("99999999", "en", stub_lookup) == bot.TEXTS["en"]["not_found"].format(code="99999999")
    assert bot.build_reply("40000000", "en", stub_lookup) == bot.TEXTS["en"]["unavailable"]
    assert bot.build_reply("40000000 fr", "en", stub_lookup) == bot.TEXTS["fr"]["unavailable"]


def test_commands():
    assert bot.build_reply("/start", "en") == bot.TEXTS["en"]["help"]
    assert bot.build_reply("/help@openhalal_bot", "fr") == bot.TEXTS["fr"]["help"]
    assert bot.build_reply("/check 30000001", "en", stub_lookup).startswith("🔴")
    assert bot.build_reply("/check@openhalal_bot 30000001 fr", "en", stub_lookup).startswith("🔴")
    assert bot.build_reply("/check", "en", stub_lookup) == bot.TEXTS["en"]["hint"]
    assert bot.build_reply("/lang fr", "en", stub_lookup) == bot.TEXTS["en"]["hint"]


@pytest.mark.parametrize(
    "text",
    ["", "hello", "1234567", "123456789012345", "3000 0001", "30000001; rm -rf", "30000001 de", "٣٠٠٠٠٠٠١", "x" * 5000, "/" * 10],
)
def test_anything_else_gets_the_hint_and_no_lookup(text):
    def never(code):
        raise AssertionError("the lookup must not run")

    assert bot.build_reply(text, "en", never) == bot.TEXTS["en"]["hint"]


def test_lookup_is_given_digits_only():
    seen = []
    bot.build_reply("  30000004   fr ", "en", lambda code: seen.append(code))
    assert seen == ["30000004"]


def test_untrusted_product_data_is_tamed():
    reply = bot.build_reply("30000006", "en", stub_lookup)
    assert len(reply) <= bot.MAX_REPLY_CHARS
    assert "\x00" not in reply and "\x1b" not in reply
    name_line = reply.splitlines()[1]
    assert len(name_line) <= bot.MAX_NAME_CHARS
    assert "more" in reply  # more reasons than the bot shows
    assert reply.count("\n- ") == bot.MAX_REASONS


def test_odd_product_data_does_not_break_the_reply():
    reply = bot.build_reply("30000007", "en", stub_lookup)
    assert reply.startswith(("🟢", "🟠", "⚪", "❔", "🔴"))


def test_reply_is_cut_to_the_telegram_limit(monkeypatch):
    monkeypatch.setattr(bot, "MAX_REASONS", 1000)
    monkeypatch.setitem(bot.TEXTS["en"], "footer", "f" * 5000)
    reply = bot.build_reply("30000006", "en", stub_lookup)
    assert len(reply) == bot.MAX_REPLY_CHARS and reply.endswith("…")


# --- the loop and Telegram -------------------------------------------------------------------------------------


def test_every_update_is_answered_once_and_acknowledged():
    updates = [message(10, "30000001"), message(11, "30000004", chat_id=2), message(12, "/start")]
    fake = answers(updates)
    assert [(m["chat_id"]) for m in fake.sent] == [1, 2, 1]
    assert fake.offsets == [None, 13]  # the bot asks for 13 only after answering up to 12


def test_updates_that_are_not_plain_text_from_a_person():
    sticker = {"update_id": 1, "message": {"chat": {"id": 5}, "from": {"id": 5, "is_bot": False}, "sticker": {}}}
    other_bot = message(2, "30000001")
    other_bot["message"]["from"]["is_bot"] = True
    edited = {"update_id": 3, "edited_message": {"chat": {"id": 5}, "text": "30000001"}}
    no_chat = {"update_id": 4, "message": {"text": "30000001"}}
    bad_chat = {"update_id": 5, "message": {"chat": {"id": True}, "from": {}, "text": "30000001"}}
    junk = ["text", None, 7, {"update_id": "x"}]
    fake = answers([sticker, other_bot, edited, no_chat, bad_chat, *junk, message(20, "30000001")])
    texts = [m["text"] for m in fake.sent]
    assert texts[0] == bot.TEXTS["en"]["hint"]  # only the sticker gets a hint
    assert texts[-1].startswith("🔴")
    assert len(texts) == 2


def test_one_failing_update_does_not_stop_the_others(capsys):
    def exploding(code):
        if code == "30000001":
            raise RuntimeError("secret detail 30000001")
        return stub_lookup(code)

    with FakeTelegram([message(1, "30000001"), message(2, "30000004")]) as fake:
        bot.run(bot.TelegramClient(TOKEN, fake.url), exploding, stop=guarded_stop(fake), sleep=lambda s: None)
    assert [m["text"][:1] for m in fake.sent] == ["⚪"]
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "secret detail" not in err and "30000001" not in err


def test_telegram_errors_back_off_and_recover(capsys):
    pauses = []
    with FakeTelegram([message(1, "30000004")], fail_first=3) as fake:
        run_bot(fake, sleep=pauses.append)
    assert pauses == [1, 2, 4]
    assert len(fake.sent) == 1
    assert "HTTP 502" in capsys.readouterr().err


def test_backoff_is_capped():
    pauses = []

    class AlwaysDown(bot.TelegramClient):
        def get_updates(self, offset):
            if len(pauses) >= 9:
                raise KeyboardInterrupt
            raise bot.TelegramError("down")

    with pytest.raises(KeyboardInterrupt):
        bot.run(AlwaysDown(TOKEN, "http://127.0.0.1:9"), stub_lookup, sleep=pauses.append)
    assert max(pauses) == bot.MAX_BACKOFF_SECONDS
    assert pauses[:7] == [1, 2, 4, 8, 16, 32, 60]


def test_token_never_reaches_the_logs_or_errors(capsys):
    wrong = "999999999:AAWrongTokenWrongTokenWrongToken00"
    with FakeTelegram([message(1, "30000001")]) as fake:
        client = bot.TelegramClient(wrong, fake.url)
        with pytest.raises(bot.TelegramError) as raised:
            client.get_updates(None)
        assert "HTTP 401" in str(raised.value)
        assert wrong not in str(raised.value) and TOKEN not in str(raised.value)
        assert raised.value.__cause__ is None and raised.value.__suppress_context__
        pauses = []

        class OneTry(bot.TelegramClient):
            def get_updates(self, offset):
                if pauses:
                    raise KeyboardInterrupt
                return super().get_updates(offset)

        with pytest.raises(KeyboardInterrupt):
            bot.run(OneTry(wrong, fake.url), stub_lookup, sleep=pauses.append)
    err = capsys.readouterr().err
    assert wrong not in err and TOKEN not in err


def test_unreachable_telegram_is_a_clean_error():
    with pytest.raises(bot.TelegramError) as raised:
        bot.TelegramClient(TOKEN, "http://127.0.0.1:9").call("getUpdates", {})
    assert TOKEN not in str(raised.value)


def test_refused_and_malformed_answers(monkeypatch):
    class Reply:
        def __init__(self, raw):
            self.raw = raw

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit=-1):
            return self.raw if limit < 0 else self.raw[:limit]

    for raw in (b'{"ok": false}', b"[]", b"not json", b'{"ok": true, "result": 5}'):
        monkeypatch.setattr(bot.urllib.request, "urlopen", lambda request, timeout, raw=raw: Reply(raw))
        client = bot.TelegramClient(TOKEN)
        if raw.endswith(b"5}"):
            assert client.get_updates(None) == []
        else:
            with pytest.raises(bot.TelegramError):
                client.get_updates(None)
    monkeypatch.setattr(bot, "MAX_RESPONSE_BYTES", 10)
    monkeypatch.setattr(bot.urllib.request, "urlopen", lambda request, timeout: Reply(b'{"ok": true, "result": []}'))
    with pytest.raises(bot.TelegramError, match="too large"):
        bot.TelegramClient(TOKEN).call("getUpdates", {})


def test_requests_ask_telegram_for_messages_only(monkeypatch):
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit=-1):
            return b'{"ok": true, "result": []}'

    def fake_urlopen(request, timeout):
        seen["body"] = json.loads(request.data)
        seen["timeout"] = timeout
        return Reply()

    monkeypatch.setattr(bot.urllib.request, "urlopen", fake_urlopen)
    bot.TelegramClient(TOKEN).get_updates(7)
    assert seen["body"] == {"timeout": bot.POLL_SECONDS, "allowed_updates": ["message"], "offset": 7}
    assert seen["timeout"] > bot.POLL_SECONDS


# --- the real lookup, with from_barcode stubbed ----------------------------------------------------------------


def test_lookup_product_reuses_from_barcode(monkeypatch):
    monkeypatch.setattr(bot, "from_barcode", lambda code: {"ingredients_text": code})
    assert bot.lookup_product("30000004") == {"ingredients_text": "30000004"}


@pytest.mark.parametrize(
    "error, expected",
    [
        (SystemExit("Product 1 not found on Open Food Facts."), None),
        (urllib.error.HTTPError("u", 404, "nf", {}, None), None),
        (urllib.error.HTTPError("u", 500, "boom", {}, None), bot.LookupFailed),
        (urllib.error.URLError("no network"), bot.LookupFailed),
        (TimeoutError(), bot.LookupFailed),
        (json.JSONDecodeError("bad", "x", 0), bot.LookupFailed),
        (KeyError("product"), bot.LookupFailed),
    ],
)
def test_lookup_product_errors(monkeypatch, error, expected):
    def fail(code):
        raise error

    monkeypatch.setattr(bot, "from_barcode", fail)
    if expected is None:
        assert bot.lookup_product("30000004") is None
    else:
        with pytest.raises(expected):
            bot.lookup_product("30000004")


# --- starting up -----------------------------------------------------------------------------------------------


def test_main_needs_a_token_and_never_prints_it(monkeypatch):
    monkeypatch.delenv(bot.TOKEN_ENV, raising=False)
    with pytest.raises(SystemExit) as raised:
        bot.main()
    assert bot.TOKEN_ENV in str(raised.value)
    secret = "not-a-token-but-secret-looking-text"
    monkeypatch.setenv(bot.TOKEN_ENV, secret)
    with pytest.raises(SystemExit) as raised:
        bot.main()
    assert secret not in str(raised.value)


def test_main_runs_with_a_valid_token_and_stops_on_ctrl_c(monkeypatch, capsys):
    monkeypatch.setenv(bot.TOKEN_ENV, TOKEN)

    def interrupted(client, *args, **kwargs):
        assert isinstance(client, bot.TelegramClient)
        raise KeyboardInterrupt

    monkeypatch.setattr(bot, "run", interrupted)
    bot.main()
    err = capsys.readouterr().err
    assert "stopped" in err and TOKEN not in err
