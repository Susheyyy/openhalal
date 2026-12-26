# OpenHalal Telegram bot

Send the bot a product barcode and it answers with the OpenHalal verdict and the words it found. It uses the Python standard library only, so there is nothing to install, and it looks the product up on [Open Food Facts](https://world.openfoodfacts.org) exactly like `openhalal --barcode`.

```text
you:  3017620422003
bot:  <verdict line>
      <product name>
      - <word found>: <why it matters>
      ...
      Based on the ingredient list on Open Food Facts. This is not a certification or a religious ruling.
```

The bot never says halal without a certification label on the product. A product with no forbidden ingredient found is reported as "not certified", and the last line of every answer says that the result is not a certification or a religious ruling.

## Run it

1. In Telegram, talk to [@BotFather](https://t.me/BotFather), send `/newbot`, and copy the token it gives you.
2. Give the token to the bot as an environment variable. Do not write it in a file or a command history you share, and never commit it.

   Linux and macOS:

   ```bash
   export OPENHALAL_TELEGRAM_TOKEN='<your token>'
   python bots/telegram/openhalal_bot.py
   ```

   Windows PowerShell:

   ```powershell
   $env:OPENHALAL_TELEGRAM_TOKEN = '<your token>'
   python bots/telegram/openhalal_bot.py
   ```

3. Open your bot in Telegram and send a barcode, for example `3017620422003`. Stop the bot with Ctrl+C.

If a token has been shown anywhere by mistake, revoke it with `/revoke` in BotFather and use the new one.

## What it understands

| You send | The bot answers |
|---|---|
| a barcode of 8 to 14 digits | the verdict for that product |
| a barcode and `fr` or `en`, for example `3017620422003 fr` | the same, in that language |
| `/check 3017620422003` | the same (useful in groups) |
| `/start` or `/help` | a short help text |
| anything else | a hint about what to send |

The language is the one written after the barcode, or else the Telegram interface language when it is French; otherwise English. Photos of barcodes are not read yet.

## Privacy and safety

- The bot stores nothing about people: no user list, no language setting, no message log. The only things it writes are a few status lines on stderr (start, stop, errors), never a message, a chat id or the token.
- Replies are plain text. Product names and ingredient lists come from the internet, so they are shortened, cleaned of control characters and never interpreted as formatting.
- It answers one message at a time with long polling, so there is no open port and no webhook to protect. Messages from other bots, edited messages and non-text messages are ignored or answered with a hint.
- If Telegram or Open Food Facts do not answer, it waits (1 second, doubling up to 60) or tells the user to try again.

## Tests

```bash
pip install pytest
python -m pytest -q bots/telegram/tests
```

The tests run the whole bot loop against a fake Telegram server on a free local port, with a stub in place of Open Food Facts, so they need no network and no token. They cover one product for each verdict (haram, doubtful, certified, no forbidden ingredient, unknown), both languages, errors, and that the token never appears in a log or an error message.
