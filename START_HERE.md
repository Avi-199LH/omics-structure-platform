# Running this on your own computer

This is the short version. No Docker, no PostgreSQL, no database setup.
You need two things installed: **Python 3.11 or newer** and **Node.js 18 or
newer**. Everything else the project installs for itself.

The application has two halves and **both must be running at the same time**,
in two separate terminal windows. That trips everyone up the first time, so:

- The **backend** is the Python part. It talks to KEGG, UniProt, the PDB and
  AlphaFold, and does the statistics. It runs on port 8000.
- The **frontend** is the part you look at in a browser. It runs on port 5173
  and asks the backend for everything it shows.

---

## Windows (PowerShell)

**Terminal 1 — the backend**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[science]"
python -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — the frontend**

```powershell
cd frontend
npm install
npm run dev
```

Then open **http://localhost:5173** in your browser.

> If PowerShell refuses to run the activate script, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first. That
> allows it for that one window only.

---

### Starting it again later (Windows)

The setup above is needed only once. After that, open two terminals in the
project folder and run one block in each:

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

```powershell
cd frontend
npm.cmd run dev
```

Press **Ctrl+C** in a terminal to stop it. If a backend change does not show up,
stop the backend and start it again.

---

## macOS or Linux

**Terminal 1**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[science]"
python -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2**

```bash
cd frontend
npm install
npm run dev
```

Then open **http://localhost:5173**.

---

## How do I know it worked?

1. Open http://localhost:8000/docs — this is the backend's own documentation
   page, generated from the code. If you see a list of endpoints, the backend
   is alive.
2. Open http://localhost:5173 — if the sidebar loads and **Omics Analysis**
   does *not* have a grey "N/A" beside it, the two halves are talking.

A quick end-to-end test, which takes about a minute:

1. Go to **Omics Analysis**.
2. Click the example gene list (20 cell-cycle genes).
3. Click **Map identifiers**, then **Run enrichment**.
4. "Cell cycle" should come out on top with a very small q-value.
5. Click **View map** on that row — the pathway diagram opens with your genes
   highlighted.
6. Click the highlighted TP53 box, then **View protein structure** — you land on
   its 3D structure.

That path crosses every module that is finished.

---

## Where your data is stored

In a single file, `backend/omics_platform.db`. That is SQLite. You can delete
it at any time and the application will make a new empty one when it next
starts.

For a real deployment you would point it at PostgreSQL instead by setting a
`DATABASE_URL` environment variable, which is what `docker-compose.yml` does.
You do not need that to work on the project.

---

## Things that commonly go wrong

**"N/A" next to a section in the sidebar.** That is the application telling
you a feature genuinely cannot run right now — usually because the backend is
not running, or an optional dependency is missing. It is not a bug; it is the
app being honest instead of showing you a dead button.

**The backend starts but every lookup fails.** This project calls real public
databases over the internet (KEGG, UniProt, RCSB, AlphaFold). It needs a
working connection, and those services are occasionally busy. The app retries
automatically and will tell you if it gave up.

**`pip install` fails on RDKit or similar.** Install the base set instead with
`pip install -e .` — the chemistry features will report themselves as
unavailable rather than crashing, and everything else still works.

**Port already in use.** Something else is on 8000 or 5173. Change it:
`--port 8001` for the backend, `npm run dev -- --port 5174` for the frontend.
If you change the backend port you also need to update the proxy target in
`frontend/vite.config.ts`.
