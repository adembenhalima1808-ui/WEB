"""Isolates every test run. app.settings reads its environment on import, so this has to run before any test module can
import the app: without it a run would load the real .env and write to the real data folder."""
import os
import tempfile

os.environ.update(DATA_DIR=tempfile.mkdtemp(), ENV_FILE="", ADMIN_PASSWORD="correct horse", SARA_PASSPHRASE="sara-key-123",
                  EGI_PASSPHRASE="egi-key-456", COOKIE_SECURE="0", SECRET_KEY="test-secret", MISTRAL_API_KEY="x",
                  TELEGRAM_TOKEN="", TELEGRAM_CHAT_ID="", DISCORD_WEBHOOK="", GITHUB_TOKEN="")
