# 🦊 Kitsune Agent

My portfolio, with an AI agent docked beside it. The page shows projects, experience and skills. The agent answers questions about them, and when it does, the part of the page it is talking about lights up so the visitor can check the answer.

Live at <https://adem.ben-halima.com>.

**Stack:** Python (Starlette, Uvicorn, Jinja) · plain HTML/CSS/JS (no framework, no build step, no third-party requests) · Mistral AI for chat and embeddings · Telegram for alerts and the owner login code.

![The portfolio with the agent answering a question](frontend/screenshot.jpg)

## Features

- **Answers with evidence:** a RAG chatbot that answers only from the CV and a curated knowledge file, streams its reply, and links it to the matching sections of the page (plain word matching, no extra model call).
- **Live project figures:** a traffic simulation that compares shortest-path and congestion-aware routing in the browser, the 50 graded test answers behind the agent's score, and the customer segments of the churn project.
- **Job check:** paste a job description and each requirement gets a yes, partly or no with its evidence. A missing must-have caps the score. It can also draft a cover letter or interview questions.
- **Company context:** a visitor can say where they are from. The agent uses it, and the skills list is reordered for them (the model picks the order, never the content).
- **Direct messages:** visitors message my phone through Telegram, and I reply from there.
- **Owner command center:** analytics, chat logs, a CMS for all site text, CV upload with AI-drafted copy, and a knowledge-base editor.
- **Private areas:** themed spaces for family, each behind its own passphrase.
- **Test report:** `/report` shows how the agent was evaluated.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then fill in the values
export COOKIE_SECURE=0 DEV_PRINT_OTP=1   # local http only; prints the owner code in the terminal
python -m uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. Run the tests with `python -m unittest discover -t . -s tests`. They use a temporary data folder and never read `.env`.

### Docker

```bash
docker build -t kitsune .
docker run -p 8000:8000 --env-file .env -v kitsune-data:/data kitsune
```

## Configuration

All secrets come from environment variables or `.env`, which is never committed. See [`.env.example`](.env.example).

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Session signing key (long, random) |
| `ADMIN_PASSWORD` | Owner console password |
| `MISTRAL_API_KEY` | LLM and embeddings |
| `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` | Owner login codes, alerts, Comm-Link replies |
| `SARA_PASSPHRASE`, `EGI_PASSPHRASE` | Private areas (leave empty to disable) |
| `ADMIN_TRIGGER` | Phrase that opens the owner login (default `sudo override`) |
| `COOKIE_SECURE` | `1` in production (HTTPS), `0` for local http |
| `GITHUB_TOKEN` | Optional. Only raises the GitHub API rate limit for the Projects section |
| `TRUST_PROXY` | `1` behind Render, Fly or nginx so rate limits see real IPs |
| `LABELER_PASSPHRASE` | Passphrase for the hidden labelling desk at `/derja` (unset = desk disabled) |
| `DERJA_XLSX` | Excel file the desk appends to (columns `text, intent, script`). Default `DATA_DIR/messages.xlsx` |

## Labelling desk (`/derja`)

A hidden page for typing labelled support messages straight into an Excel file. It is not linked from the public site, and it needs `LABELER_PASSPHRASE`. Each save appends one row (`text`, `intent`, `script`), refuses duplicates, and writes atomically. Script can be left on auto-detect (Arabic letters = `arabic`, Latin = `arabizi`, both = `mixed`). Before saving, the text is cleaned: invisible characters copied from WhatsApp or Messenger are removed and extra spaces are collapsed. The duplicate check ignores case, punctuation, harakat and tatweel. Types typed under **Other** join the dropdown, so the same type is never spelled two ways. The desk shows how many examples each type has (types under 20 are highlighted), and the newest row can be removed if it was a mistake. **Download Excel** returns the current file. **Download JSONL** returns the same rows as one JSON object per line, ready for fine-tuning. Point `DERJA_XLSX` at a folder synced by iCloud or OneDrive to keep a copy on your own machine. The workbook holds private messages, so it is git-ignored and must never be committed.

## How the doors work

The public page needs no login. The private areas open from the "Visiting from" box at the top of the agent, then ask their question at `/door`.

- **A company name** gives the agent context and reorders the skills list.
- **`sudo override`** (or your `ADMIN_TRIGGER`) asks for `ADMIN_PASSWORD`, then a 6-digit code sent to Telegram. The phrase alone grants nothing.
- **`wife` / `egi`** (or `SARA_TRIGGER` / `EGI_TRIGGER`) shows that door's riddle. The answer must match its passphrase.

## Editing the page from the owner console

Log in with `sudo override`, open **CMS & Identity**, then press **Inject Overrides** to save. Lists are plain text, one item per line, and a line that does not parse is skipped:

| Setting | Format |
| --- | --- |
| **Facts** | `Label: value` |
| **Work**, **Studies** | `from \| to \| title \| place \| detail`, with dates like `2023-08`, `2023` or `now` |
| **The slot you want to fill** | `from \| to \| title`, drawn across the whole timeline |
| **Skills** | `Skill \| where you used it`. A skill without a proof goes to the closing "I also work with" line |

Each section (work, skills, recommendations, messages) can be switched off there too.

## Managing projects

Project cards live in the console's **Projects** tab. Each card points at any public GitHub repo, including ones shared with you (`owner/name`), and adds your own title, role, pitch, up to three key numbers, tech badges, a cover image (`/static/projects/*.jpg`, 16:9) and an optional extra button. Empty fields fall back to the repo's GitHub name, description, topics and website. Links, language, stars and last update come from GitHub, refreshed hourly.

With no cards, the page lists your own public repos instead (choose which under **CMS & Identity**). The whole section can be hidden there too.

The homepage features the first three cards. Every card, in order, is always at `/projects`. A few repos get a live figure instead of their cover image (`DEMOS` in `app/pages.py`).

## Editing content

- **CV:** edit `tools/resume.yaml`, then run `python tools/build_resume.py` (needs `pyyaml` and `reportlab`) to rebuild `data/resume.txt` and `data/resume.pdf`. You can also upload a CV from the console's **Profile Sync** tab.
- **Site text, personas, colours:** editable live in **CMS & Identity**.
- **Chatbot knowledge:** `data/my_brain.txt`, or the **Vector Brain Injection** tab.

## Security

- Server-side sessions with HttpOnly, SameSite=Strict cookies
- CSRF origin checks, rate limits and a strict Content Security Policy
- Two-step owner login: 5 tries per code, codes expire after 5 minutes
- Secrets only from the environment

Run exactly **one** worker, because sessions and codes live in memory, and serve it behind HTTPS.

## Project layout

```
app/        Starlette backend (API, RAG, resume, security, Telegram) and the page templates
frontend/   css/, js/, fonts/, the /report page and the signed-in shell (door.html)
data/       CV, knowledge base and runtime state (private files are git-ignored)
tools/      CV YAML and the PDF builder
tests/      integration tests (Mistral and Telegram are stubbed)
```
