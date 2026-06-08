# seedSearch

seedSearch is a small outbound pipeline that starts with one seed domain and works outward in three steps:

1. Find lookalike companies with People Data Labs.
2. Pull verified decision-maker emails with Prospeo.
3. Send personalised outreach through Brevo after a final approval check.

The project has two entry points:

- `Backend/main.py` for the CLI flow.
- `Backend/server.py` + `Frontend/` for the browser UI.

## Project Layout

- `Backend/` contains the pipeline, API server, and email templates.
- `Frontend/` contains the React/Vite interface.
- `Backend/logs/` stores run summaries written by the CLI.

## Setup

### Backend

```bash
cd Backend
python3 -m venv ../.venv
source ../.venv/bin/activate
pip install -r requirements.txt
```

Create `Backend/.env` with these values:

```bash
PDL_API_KEY=your_key_here
PROSPEO_API_KEY=your_key_here
BREVO_API_KEY=your_key_here
SENDER_EMAIL=you@yourdomain.com
SENDER_NAME=Your Name
```

### Frontend

```bash
cd Frontend
npm install
```

If you want the Vite app to talk to a backend on a different host, set `VITE_API_BASE_URL` before starting the frontend.

## Running It

### CLI mode

From `Backend/`:

```bash
python main.py stripe.com
```

The CLI walks you through template selection, prints a summary of the contacts it found, and asks for a final `yes` before anything is sent.

### API mode

From `Backend/`:

```bash
uvicorn server:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend mode

From `Frontend/`:

```bash
npm run dev
```

The frontend expects the API on `http://localhost:8000` by default and proxies `/api` requests there during development.

## What the UI Does

The browser app mirrors the same pipeline as the CLI, but keeps the run state on screen:

- enter a seed domain
- pick a template
- watch the run progress
- approve or abort before the send step

## Templates

The built-in templates are:

- `growth`
- `problem`
- `social`
- `direct`
- `custom`

The `custom` option lets you supply your own subject line and HTML body.

## Notes

- `Backend/logs/` is written by the CLI run logger.
- The pipeline is meant for controlled outreach. Review the contact list before sending.
- If one of the API keys is missing, the run will stop early with a clear error.
