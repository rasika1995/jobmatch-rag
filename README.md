# JobMatch RAG

Paste a job description (text, PDF, Word or screenshot) and get **open jobs that match it**, each with the skills
that match, the skills you're missing, and a link to the real posting.

- `rag/` is the API (Python). `web/` is the website (Next.js).
- Full requirements: [docs/JobMatch-RAG-Build-Brief.md](docs/JobMatch-RAG-Build-Brief.md).
  All settings and advanced commands: [docs/configuration.md](docs/configuration.md).

## What you need

- **Docker Desktop**, running (whale icon in the system tray). That's the only software you need: Python, the
  Python packages and Node all run inside the containers.
- An **OpenRouter API key**: <https://openrouter.ai/keys>. Without credits you get **50 requests a day**, enough
  for a small 400-job index. Buy 10 credits once to get **1,000 a day** for the full 5,000-job index; free models
  don't spend them.
- A **Kaggle account and API token**, for the job dataset

## Setup (once)

Run everything from the `jobmatch-rag` folder in PowerShell.

**1. Create the settings file and add your key**
```powershell
copy rag\.env.example rag\.env
notepad rag\.env
```
In Notepad, put your key after `OPENROUTER_API_KEY=` (no quotes or spaces), and change `ADMIN_TOKEN=change-me` to
any random text. Save.

**2. Start everything** (the first build takes a few minutes; it installs all the Python and Node packages)
```powershell
docker compose up -d --build
```

**3. Download the job dataset (about 500 MB)**

Skip this if `rag\data\raw\linkedin_kaggle\postings.csv` already exists.

On kaggle.com, go to **Settings → API → Generate New Token** and copy the token. Then run the download inside the
API container; the files land in `rag\data\raw\linkedin_kaggle` on your machine.
```powershell
$env:KAGGLE_API_TOKEN = "paste-your-token-here"
docker compose run --rm -e KAGGLE_API_TOKEN api kaggle datasets download -d arshkon/linkedin-job-postings -p data/raw/linkedin_kaggle --unzip
```
(`-e KAGGLE_API_TOKEN` passes the token from your terminal into the container. It only lasts for this terminal
window and isn't saved anywhere.)

**4. Check the models, then build the job index**
```powershell
docker compose run --rm api python scripts/check_models.py
```
Every model should say **OK** (about 5 requests). Then build the index. Pick the line that matches your OpenRouter
key:

| Your key | Command | Requests | Time |
|---|---|---|---|
| **No credits** (50 a day) | `docker compose run --rm api python scripts/build_index.py --reset --sources dataset --limit 400 --no-llm` | ~26 | ~2 min |
| **10+ credits** (1,000 a day) | `docker compose run --rm api python scripts/build_index.py --reset --sources dataset --limit 5000` | ~550 | ~30–60 min |

`--no-llm` skips the AI skill extraction, so skill tags come from the built-in dictionary only and are thinner.
Everything is cached in `rag\data\cache`, so going from the small build to the full one later only pays for the new
jobs. Each search in the app uses about 3 requests.

**5. Open the app: <http://127.0.0.1:3000>**

The status badge should say **Healthy**. API docs are at <http://127.0.0.1:8000/docs>.

## Everyday commands

| To… | Run |
|---|---|
| Start | `docker compose up -d` |
| Stop | `docker compose down` |
| Apply a change to `rag\.env` | `docker compose up -d --force-recreate api` |
| Apply a code change | `docker compose up -d --build` |
| See API logs | `docker compose logs -f api` |
| Run the tests | needs local Python, see "Without Docker" below; then `cd rag; .\.venv\Scripts\python -m pytest` |

## Troubleshooting

| You see | Fix |
|---|---|
| `open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified` | Docker Desktop isn't running. Start it and wait for the whale icon to settle. |
| `Cannot GET /` at `localhost:8000` | Another program is using `localhost`. Always use **`127.0.0.1`** instead of `localhost`. |
| `ModuleNotFoundError: No module named 'six'` during the download | Your API image is older than the fix. Run `docker compose up -d --build api`, then repeat step 3. |
| Kaggle "Authentication required" or `401 Unauthorized` | The token isn't set in this terminal, or it expired. Set `$env:KAGGLE_API_TOKEN` again (step 3), or generate a new token on kaggle.com. |
| `check_models.py` says **FAIL … 404 No endpoints found** | That free model was retired. Pick another in `rag\.env` ([list in section 6 of the brief](docs/JobMatch-RAG-Build-Brief.md#6--models-and-tools)), then `docker compose up -d --force-recreate api`. |
| Status badge **Degraded**: "No index has been built yet" | Run step 4. |
| Status badge **Degraded**: "Index built with … config says …" | You changed the embedding model. Rerun the `build_index.py --reset` command. |
| `429` / rate-limit errors, or a build stops partway | Daily limit reached: 50 a day without credits, 1,000 with. Wait until tomorrow and rerun (cached work isn't repeated), or buy 10 credits. |

## Without Docker (optional)

Only needed if you don't want Docker, or to run the tests. You need Python 3.11+ and Node 20+. Stop the Docker
stack first (`docker compose down`), because it uses the same ports. Without Docker the API uses a built-in index
instead of Qdrant, so build the index again here. Do setup step 1, then:
```powershell
# Once: install packages, create the website's settings file, download the dataset (skip if already there)
cd rag
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
$env:KAGGLE_API_TOKEN = "paste-your-token-here"
.\.venv\Scripts\kaggle.exe datasets download -d arshkon/linkedin-job-postings -p data/raw/linkedin_kaggle --unzip
cd ..
copy web\.env.example web\.env.local

# Terminal 1: API (use --limit 400 --no-llm if your key has no credits)
cd rag
.\.venv\Scripts\python scripts\build_index.py --reset --sources dataset --limit 5000
.\.venv\Scripts\uvicorn app.server:app --port 8000

# Terminal 2: website
cd web
npm install
npm run dev
```

Nothing in this project fetches linkedin.com. LinkedIn jobs come from the dataset or from licensed job APIs (see
[docs/configuration.md](docs/configuration.md)).
