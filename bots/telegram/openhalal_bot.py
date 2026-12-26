"""A Telegram bot around the openhalal package (standard library only).

    export OPENHALAL_TELEGRAM_TOKEN=...    # from @BotFather; never put it in a file
    python bots/telegram/openhalal_bot.py

Send the bot a barcode (8 to 14 digits, optionally followed by ``en`` or ``fr``) and it answers with the
verdict and the words found, using the same Open Food Facts lookup as ``openhalal --barcode``.

The bot keeps nothing: no user list, no language setting, no message log. The language comes from the
message itself (``3017620422003 fr``) or from the Telegram interface language (French or English).
Replies are plain text, because product names and ingredient lists come from the internet.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

try:
    from openhalal import __version__, check
except ImportError:  # run from a source checkout: python bots/telegram/openhalal_bot.py
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
    from openhalal import __version__, check
from openhalal.__main__ import from_barcode

API_BASE = "https://api.telegram.org"
TOKEN_ENV = "OPENHALAL_TELEGRAM_TOKEN"
POLL_SECONDS = 30  # Telegram holds a getUpdates request this long when there is nothing to say
HTTP_TIMEOUT_SECONDS = POLL_SECONDS + 10
MAX_RESPONSE_BYTES = 5_000_000
MAX_INPUT_CHARS = 200
MAX_REASONS = 8
MAX_REPLY_CHARS = 4000  # Telegram refuses more than 4096
MAX_NAME_CHARS = 100
MAX_BACKOFF_SECONDS = 60

_TOKEN = re.compile(r"[0-9]{3,20}:[A-Za-z0-9_-]{20,100}")
_BARCODE = re.compile(r"([0-9]{8,14})(?:\s+(en|fr))?", re.IGNORECASE)
_COMMAND = re.compile(r"/([A-Za-z]+)(?:@\w+)?(?:\s+(.*))?", re.DOTALL)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

EMOJI = {"halal_certified": "🟢", "no_forbidden": "⚪", "doubtful": "🟠", "haram": "🔴", "unknown": "❔"}

TEXTS = {
    "en": {
        "verdicts": {
            "halal_certified": "HALAL CERTIFIED (certification label found)",
            "no_forbidden": "NO FORBIDDEN INGREDIENT FOUND (not certified)",
            "doubtful": "DOUBTFUL",
            "haram": "HARAM",
            "unknown": "UNKNOWN (no ingredient list)",
        },
        "more": "... and {n} more",
        "footer": "Based on the ingredient list on Open Food Facts. This is not a certification or a religious ruling.",
        "not_found": "Product {code} was not found on Open Food Facts.",
        "unavailable": "Open Food Facts did not answer. Please try again in a moment.",
        "hint": "Send a product barcode: 8 to 14 digits, for example 3017620422003. Send /help for more.",
        "help": (
            "Send me a product barcode (8 to 14 digits) and I will check its ingredients on Open Food Facts.\n\n"
            "Example: 3017620422003\n"
            "For answers in French add fr: 3017620422003 fr\n\n"
            "I look for pork, alcohol and ingredients that may be of animal origin. "
            "I never say halal without a certification label on the product. I store nothing about you."
        ),
    },
    "fr": {
        "verdicts": {
            "halal_certified": "CERTIFIÉ HALAL (label de certification trouvé)",
            "no_forbidden": "AUCUN INGRÉDIENT INTERDIT TROUVÉ (non certifié)",
            "doubtful": "DOUTEUX",
            "haram": "HARAM",
            "unknown": "INCONNU (pas de liste d'ingrédients)",
        },
        "more": "... et {n} autres",
        "footer": "D'après la liste d'ingrédients d'Open Food Facts. Ce n'est ni une certification ni un avis religieux.",
        "not_found": "Le produit {code} n'a pas été trouvé sur Open Food Facts.",
        "unavailable": "Open Food Facts ne répond pas. Réessayez dans un instant.",
        "hint": "Envoyez un code-barres : 8 à 14 chiffres, par exemple 3017620422003. Envoyez /help pour l'aide.",
        "help": (
            "Envoyez-moi le code-barres d'un produit (8 à 14 chiffres) et je vérifie ses ingrédients sur Open Food Facts.\n\n"
            "Exemple : 3017620422003 fr\n"
            "Pour une réponse en anglais, ajoutez en : 3017620422003 en\n\n"
            "Je cherche le porc, l'alcool et les ingrédients d'origine animale possible. "
            "Je ne dis jamais halal sans label de certification sur le produit. Je ne garde rien sur vous."
        ),
    },
}


class LookupFailed(Exception):
    """Open Food Facts could not be reached or gave an unusable answer."""


class TelegramError(Exception):
    """A Telegram API call failed. The message never contains the token."""


Lookup = Callable[[str], "dict[str, Any] | None"]


def lookup_product(code: str) -> dict[str, Any] | None:
    """Return the Open Food Facts product for ``code``, ``None`` if there is none, or raise LookupFailed.

    The lookup is ``from_barcode`` of the command line, so the bot and the CLI share one URL and one timeout.
    """
    try:
        return from_barcode(code)
    except SystemExit:  # from_barcode exits with a message when Open Food Facts has no such product
        return None
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise LookupFailed from error
    except (urllib.error.URLError, TimeoutError, ValueError, OSError, KeyError, AttributeError, TypeError) as error:
        raise LookupFailed from error


def _language(language_code: Any) -> str:
    return "fr" if isinstance(language_code, str) and language_code.lower().startswith("fr") else "en"


def _tags(product: dict, key: str) -> list[str]:
    value = product.get(key)
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def format_result(product: dict, lang: str) -> str:
    """The reply for one product: verdict, name, the words found with their explanations, a footer."""
    texts = TEXTS[lang]
    ingredients = product.get("ingredients_text")
    result = check(
        ingredients if isinstance(ingredients, str) else "",
        labels=_tags(product, "labels_tags"),
        additives=_tags(product, "additives_tags"),
        tags=_tags(product, "ingredients_tags"),
    ).to_dict(lang)
    lines = [f"{EMOJI[result['verdict']]} {texts['verdicts'][result['verdict']]}"]
    name = product.get("product_name")
    if isinstance(name, str) and name.strip():
        lines.append(_CONTROL.sub(" ", name).strip()[:MAX_NAME_CHARS])
    reasons = result["reasons"]
    for reason in reasons[:MAX_REASONS]:
        lines.append(f"- {reason['found']}: {reason['explanation']}")
    if len(reasons) > MAX_REASONS:
        lines.append(texts["more"].format(n=len(reasons) - MAX_REASONS))
    lines += ["", texts["footer"]]
    reply = "\n".join(lines)
    return reply if len(reply) <= MAX_REPLY_CHARS else reply[: MAX_REPLY_CHARS - 1] + "…"


def build_reply(text: str, language_code: Any, lookup: Lookup = lookup_product) -> str:
    """The answer to one text message (pure: no Telegram, no stored state)."""
    lang = _language(language_code)
    texts = TEXTS[lang]
    text = text.strip()
    if len(text) > MAX_INPUT_CHARS:
        return texts["hint"]
    command = _COMMAND.fullmatch(text)
    if command:
        name = command.group(1).lower()
        if name in ("start", "help"):
            return texts["help"]
        if name != "check":
            return texts["hint"]
        text = (command.group(2) or "").strip()
    barcode = _BARCODE.fullmatch(text)
    if not barcode:
        return texts["hint"]
    code = barcode.group(1)
    if barcode.group(2):
        lang = barcode.group(2).lower()
    try:
        product = lookup(code)
    except LookupFailed:
        return TEXTS[lang]["unavailable"]
    if product is None:
        return TEXTS[lang]["not_found"].format(code=code)
    return format_result(product, lang)


class TelegramClient:
    """The two Bot API calls the bot needs, over urllib."""

    def __init__(self, token: str, api_base: str = API_BASE) -> None:
        self._base = f"{api_base.rstrip('/')}/bot{token}"

    def call(self, method: str, payload: dict) -> Any:
        request = urllib.request.Request(
            f"{self._base}/{method}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": f"openhalal-telegram-bot/{__version__}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise TelegramError("response too large")
            data = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as error:  # not str(error) or error.url: they hold the token
            raise TelegramError(f"{method}: HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise TelegramError(f"{method}: no usable answer") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise TelegramError(f"{method}: refused")
        return data.get("result")

    def get_updates(self, offset: int | None) -> list:
        payload: dict[str, Any] = {"timeout": POLL_SECONDS, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        result = self.call("getUpdates", payload)
        return result if isinstance(result, list) else []

    def send_message(self, chat_id: int, text: str) -> None:
        self.call("sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})


def handle_update(client: TelegramClient, update: Any, lookup: Lookup = lookup_product) -> None:
    """Answer one update. Anything that is not a plain text message from a person is ignored or hinted at."""
    message = update.get("message") if isinstance(update, dict) else None
    if not isinstance(message, dict):
        return
    chat = message.get("chat")
    chat_id = chat.get("id") if isinstance(chat, dict) else None
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    if not isinstance(chat_id, int) or isinstance(chat_id, bool) or sender.get("is_bot") is True:
        return
    text = message.get("text")
    language_code = sender.get("language_code")
    reply = build_reply(text, language_code, lookup) if isinstance(text, str) else TEXTS[_language(language_code)]["hint"]
    client.send_message(chat_id, reply)


def log(message: str) -> None:
    """One line on stderr. Never a message, a chat id, a user or the token."""
    sys.stderr.write(f"openhalal-bot: {message}\n")
    sys.stderr.flush()


def run(
    client: TelegramClient,
    lookup: Lookup = lookup_product,
    stop: Callable[[], bool] = lambda: False,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Long-poll Telegram and answer, one update at a time, until ``stop()`` is true."""
    offset: int | None = None
    delay = 1.0
    while not stop():
        try:
            updates = client.get_updates(offset)
        except TelegramError as error:
            log(f"Telegram: {error}; retrying in {delay:g}s")
            sleep(delay)
            delay = min(delay * 2, MAX_BACKOFF_SECONDS)
            continue
        delay = 1.0
        for update in updates:
            update_id = update.get("update_id") if isinstance(update, dict) else None
            if isinstance(update_id, int) and not isinstance(update_id, bool):
                offset = update_id + 1  # moved on even if this update fails, so one bad update cannot loop
            try:
                handle_update(client, update, lookup)
            except Exception as error:  # noqa: BLE001 - keep serving everyone else
                log(f"could not answer an update ({type(error).__name__})")


def main() -> None:
    token = os.environ.get(TOKEN_ENV, "")
    if not token:
        sys.exit(f"Set {TOKEN_ENV} to the token from @BotFather (an environment variable, never a file).")
    if not _TOKEN.fullmatch(token):
        sys.exit(f"{TOKEN_ENV} does not look like a Telegram bot token.")
    log(f"{__version__} started; long polling")
    try:
        run(TelegramClient(token))
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
