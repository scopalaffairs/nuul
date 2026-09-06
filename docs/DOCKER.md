# Docker Setup & Dependency Management

## ⚠️ Recurring incident: search breaks after every restart/redeploy (fixed 2026-09-05)

**Symptom**: after any event that recreates the `api` container — a Pi reboot,
`docker-compose up -d --build`, `--force-recreate`, a `git pull` + redeploy —
search (and often the whole frontend) is broken for the first 30-60 seconds,
sometimes long enough that whoever's watching gives up and starts a manual
"repair session" (`docker-compose logs`, restart again, poke around) even
though nothing was actually broken — it just needed to finish booting.

**Root cause**: `api/docker-entrypoint.sh` tracked the `requirements.txt`
hash in `/tmp/.requirements_hash`. `/tmp` inside a container is only as
durable as the container itself — a **restart** (`docker restart`, `restart:
unless-stopped` after a crash) keeps it, but a **recreate** (new container:
reboot-triggered `up -d`, `--force-recreate`, an image rebuild) starts from
an empty `/tmp` every time. The entrypoint read that as "first run" and
reinstalled the full — fairly heavy, ML-library-laden — dependency set from
scratch on *every* recreate, stretching api's boot from ~5-10s to 40-60s.
Meanwhile `frontend`'s nginx had no way to know api wasn't ready yet and
would happily 502 against it, which is what actually presented as "search is
down" — the API itself was fine once it finished booting; it just took a
long time and nothing was waiting for it.

**Fix** (`api/docker-entrypoint.sh`, `docker-compose.yml`):
- Hash file moved to `/app/.requirements_hash` — `/app` is the bind-mounted
  `./api` directory, so the hash now survives container recreation and
  `pip install` only runs when `requirements.txt` actually changed. (Added to
  `.gitignore`.)
- `frontend` now declares `depends_on: api: condition: service_healthy` in
  `docker-compose.yml`, gating it on the `HEALTHCHECK` already defined in
  `api/Dockerfile` (`curl -f http://localhost:8000/health`) instead of
  starting the moment the container exists.

Together these mean a recreate is fast again (hash persists) *and*, on the
rare occasion api genuinely needs 40-60s (a real `requirements.txt` change),
frontend now waits for it instead of serving 502s in the meantime.

A second, related fix landed the same night in the frontend's command
palette (`frontend/src/components/command-palette.js`,
`frontend/src/main-focus.js`): rapid typing left every keystroke's search
request running to completion server-side even after a later keystroke
superseded it — a staleness token already stopped a stale result from being
*rendered*, but not from being *sent*. A burst of typing (or a slow/cold
backend) could leave a dozen abandoned searches competing for the same
API/DB, which independently degraded search's *own* responsiveness under
load — separate from, but easy to conflate with, the restart issue above.
Each new keystroke now aborts the previous request via `AbortController`.

**If this pattern shows up again**: check `docker-compose logs api` for
`🔄 requirements.txt changed - reinstalling dependencies...` right after a
restart when `requirements.txt` hasn't actually changed — that log line
reappearing on every recreate is the tell that a hash file has silently
started living somewhere ephemeral again.

## 🎯 Automatic Dependency Installation

Both the **API** and **frontend** containers now feature **smart entrypoint scripts** that automatically detect and install dependencies when `requirements.txt` or `package.json` changes.

### How It Works

Each container uses an intelligent entrypoint script that:

1. **Calculates a hash** of dependency files on startup
2. **Compares** with the last known hash (stored under `/app` for api, so it
   survives container recreation — see the incident note above; frontend's
   entrypoint script still writes to `/tmp`, but frontend's production
   Dockerfile doesn't run it at all, so this only matters if you're running
   frontend some other way)
3. **Installs dependencies** only if changes are detected
4. **Caches the hash** for future comparisons
5. **Starts the application** normally

This ensures:
- ✅ No manual `docker-compose build` needed when adding packages
- ✅ Fast startup when dependencies haven't changed
- ✅ Automatic installation when dependencies are updated
- ✅ No friction in development workflow

## 📦 Adding New Dependencies

### Python Dependencies (API)

```bash
# 1. Add package to requirements.txt
echo "redis==5.0.0" >> api/requirements.txt

# 2. Restart the container (dependencies auto-install)
docker-compose restart api

# OR if not running yet:
docker-compose up api
```

**What happens:**
```
🚀 Starting API container entrypoint...
🔄 requirements.txt changed - reinstalling dependencies...
📥 Installing Python dependencies...
✅ Dependencies installed successfully
🎯 Starting application: uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Node Dependencies (Frontend)

```bash
# 1. Add package to package.json
cd frontend
npm install plotly.js --save

# 2. Restart the container (dependencies auto-install)
docker-compose restart frontend

# OR if not running yet:
docker-compose up frontend
```

**What happens:**
```
🚀 Starting UI container entrypoint...
🔄 package.json or package-lock.json changed - reinstalling dependencies...
📥 Installing Node dependencies...
✅ Dependencies installed successfully
🎯 Starting application: npm run dev -- --host 0.0.0.0
```

## 🔧 Development Workflow

### First Time Setup

```bash
# Clone repository
git clone <repo-url>
cd agentic

# Start all services (dependencies auto-install on first run)
docker-compose up -d

# Check logs to see dependency installation
docker-compose logs -f api
docker-compose logs -f frontend
```

### Daily Development

```bash
# Start services
docker-compose up -d

# Make code changes (hot reload works automatically)
# Edit Python/JavaScript files → changes reflect immediately

# Add new dependency
echo "pandas==2.1.4" >> api/requirements.txt

# Restart container to install new dependency
docker-compose restart api

# Verify installation in logs
docker-compose logs api | grep "Installing Python dependencies"
```

### Clean Rebuild (if needed)

```bash
# Force rebuild containers (rarely needed now)
docker-compose build --no-cache

# Recreate containers
docker-compose up -d --force-recreate
```

## 🐛 Troubleshooting

### Dependencies Not Installing

**Symptom**: New package not available in container

**Solution**:
```bash
# Check logs for installation errors
docker-compose logs api | tail -50

# Force container restart
docker-compose restart api

# If still failing, check file permissions
ls -la api/docker-entrypoint.sh  # Should show -rwxr-xr-x
```

### Hash File Issues

**Symptom**: Dependencies reinstalling every time

**Solution**:
```bash
# Clear hash cache and restart
docker-compose exec api rm /app/.requirements_hash
docker-compose restart api
```

### Volume Mount Issues

**Symptom**: Changes not reflecting in container

**Solution**:
```bash
# Verify volume mounts
docker-compose config | grep volumes -A 5

# Recreate containers with volume refresh
docker-compose down
docker-compose up -d
```

## 📝 Entrypoint Script Details

### API Container (`api/docker-entrypoint.sh`)

- **Tracked File**: `requirements.txt`
- **Hash Storage**: `/app/.requirements_hash` (bind-mounted, survives
  container recreation — moved from `/tmp` 2026-09-05, see incident note above)
- **Install Command**: `pip install --no-cache-dir -r requirements.txt`
- **Hash Algorithm**: MD5

### Frontend Container (`frontend/docker-entrypoint.sh`)

**Dead in production**: `frontend/Dockerfile` is a two-stage build (`node:20`
builder → `nginx:alpine` runtime) with no `ENTRYPOINT`; this script is never
invoked. The details below only apply if you run the frontend some other way.

- **Tracked Files**: `package.json` + `package-lock.json`
- **Hash Storage**: `/tmp/.package_hash`
- **Install Command**: `npm install`
- **Hash Algorithm**: MD5 (combined files)

## 🚀 Performance Considerations

### First Run
- **Initial startup**: ~30-60 seconds (full dependency installation)
- **API**: Installs ~40 Python packages including ML libraries
- **UI**: Installs ~20 Node packages including D3, Vite, etc.

### Subsequent Runs
- **Startup**: ~5-10 seconds (hash check + app start)
- **No reinstallation** if dependencies unchanged

### Dependency Change
- **Startup**: ~20-40 seconds (incremental installation)
- **Only new packages** are installed (pip/npm caching)

## 🔐 Security Notes

### Hash Storage
- api's hash lives in `/app/.requirements_hash` (bind-mounted, persists across
  recreation — this used to be `/tmp`, which caused the incident above)
- frontend's entrypoint script still writes to `/tmp`, but isn't invoked in
  production (see above)

### Dependency Verification
- Both scripts use `set -e` (exit on error)
- Failed installations prevent application startup
- Logs all installation attempts for audit

## 🎓 Best Practices

### When to Rebuild vs Restart

**Restart** (fast, automatic deps):
```bash
docker-compose restart api        # New Python package added
docker-compose restart frontend # New Node package added
```

**Rebuild** (slow, full rebuild):
```bash
docker-compose build api          # Dockerfile changed
docker-compose build frontend   # System dependencies changed
```

### Checking Dependency Installation

```bash
# Verify Python packages
docker-compose exec api pip list | grep redis

# Verify Node packages
docker-compose exec frontend npm list | grep plotly

# Check installation logs
docker-compose logs api | grep "Dependencies installed"
```

### Development Tips

1. **Let entrypoint handle it**: Don't manually `pip install` or `npm install` inside containers
2. **Restart, don't rebuild**: `restart` triggers dependency check, `build` is slower
3. **Check logs first**: Entrypoint logs show exactly what's happening
4. **Trust the hash**: If dependencies match, installation is skipped (fast!)

## 📊 Monitoring Dependency Changes

### View Dependency Hashes

```bash
# API container hash
docker-compose exec api cat /app/.requirements_hash

# Manually calculate hash (for verification)
md5sum api/requirements.txt
```

### Watch for Automatic Installations

```bash
# Follow logs in real-time
docker-compose logs -f api frontend

# Look for these indicators:
# ✅ Dependencies up to date (hash: abc123)
# 🔄 requirements.txt changed - reinstalling dependencies...
# ✅ Dependencies installed successfully
```

## 🏗️ Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                     docker-compose up                        │
└────────────────────────┬────────────────────────────────────┘
                         │
        ┌────────────────┴────────────────┐
        │                                  │
        ▼                                  ▼
┌───────────────────┐            ┌───────────────────┐
│   API Container   │            │   UI Container    │
└────────┬──────────┘            └────────┬──────────┘
         │                                 │
         ▼                                 ▼
┌─────────────────────┐          ┌─────────────────────┐
│ docker-entrypoint.sh│          │ docker-entrypoint.sh│
└────────┬────────────┘          └────────┬────────────┘
         │                                 │
         ├─ Calculate Hash                ├─ Calculate Hash
         ├─ Compare with Cache            ├─ Compare with Cache
         ├─ Install if Changed            ├─ Install if Changed
         └─ Start Application             └─ Start Application
                 │                                 │
                 ▼                                 ▼
         ┌─────────────┐              ┌─────────────┐
         │   Uvicorn   │              │  Vite Dev   │
         │  (FastAPI)  │              │   Server    │
         └─────────────┘              └─────────────┘
```

## 🔄 Migration from Old Setup

If you're upgrading from a previous version without entrypoint scripts:

```bash
# 1. Pull latest code with entrypoint scripts
git pull origin main

# 2. Rebuild containers to include entrypoint scripts
docker-compose build

# 3. Restart services (entrypoint will auto-install deps)
docker-compose up -d

# 4. Verify new behavior
docker-compose logs api | grep "Starting API container entrypoint"
docker-compose logs frontend | grep "Starting UI container entrypoint"
```

---

**Platform Engineering Best Practice**: These entrypoint scripts follow the **"convention over configuration"** principle, making dependency management invisible to developers while ensuring consistency across environments.
