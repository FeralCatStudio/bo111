# Miller Ton — Telegram giveaway bot

## Files
- `bot.py` — bot source code
- `requirements.txt` — Python dependencies
- `Procfile` — Railway start command
- `.env.example` — example environment variables
- `.gitignore` — excludes secrets and local database

## Deploy to Railway
1. Upload this project to a GitHub repository (or deploy the project folder using Railway's supported upload flow).
2. In Railway, create a new project and deploy the repository.
3. Open the service's **Variables** tab and add:
   - `BOT_TOKEN` — token from @BotFather
   - `ADMIN_ID` — `7987319415`
   - `CHANNEL_ID` — channel ID, usually starts with `-100`
   - `DATA_DIR` — `/data` (recommended when a Railway Volume is mounted at `/data`)
4. Add a Railway **Volume** and mount it at `/data` so the SQLite database survives redeploys/restarts.
5. The start command is provided by `Procfile`: `python bot.py`.
6. Make the bot an administrator of the channel and allow it to post messages.

## Important
- Never publish your real bot token or commit it to GitHub.
- The bot uses polling; run only one live instance of this bot at a time.
- The current implementation has a channel post button (“Участвовать”) that opens the bot with a giveaway-specific deep link, a math captcha, per-giveaway duplicate protection, manual winner drawing, and a public delivery-photo gallery.
- It does not currently verify channel subscription.
- A delivery is saved only when the admin sends a photo with the delivery flow.
- Results are posted as a separate message in the channel; the original giveaway post is not edited.

## Run locally
```bash
python -m pip install -r requirements.txt
```
Set environment variables, then run:
```bash
python bot.py
```
