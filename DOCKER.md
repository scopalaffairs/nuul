# Docker Setup & Dependency Management

## 🎯 Automatic Dependency Installation

Both the **API** and **frontend** containers now feature **smart entrypoint scripts** that automatically detect and install dependencies when `requirements.txt` or `package.json` changes.

### How It Works

Each container uses an intelligent entrypoint script that:

1. **Calculates a hash** of dependency files on startup
2. **Compares** with the last known hash (stored in `/tmp`)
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
docker-compose exec api rm /tmp/.requirements_hash
docker-compose exec agentic-ui rm /tmp/.package_hash
docker-compose restart api agentic-ui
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
- **Hash Storage**: `/tmp/.requirements_hash`
- **Install Command**: `pip install --no-cache-dir -r requirements.txt`
- **Hash Algorithm**: MD5

### Frontend Container (`frontend/docker-entrypoint.sh`)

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
- Hashes stored in `/tmp` (ephemeral, cleared on container restart)
- **Not persisted** between container removals (intentional)
- Forces dependency check on fresh container creation

### Dependency Verification
- Both scripts use `set -e` (exit on error)
- Failed installations prevent application startup
- Logs all installation attempts for audit

## 🎓 Best Practices

### When to Rebuild vs Restart

**Restart** (fast, automatic deps):
```bash
docker-compose restart api        # New Python package added
docker-compose restart agentic-ui # New Node package added
```

**Rebuild** (slow, full rebuild):
```bash
docker-compose build api          # Dockerfile changed
docker-compose build agentic-ui   # System dependencies changed
```

### Checking Dependency Installation

```bash
# Verify Python packages
docker-compose exec api pip list | grep redis

# Verify Node packages
docker-compose exec agentic-ui npm list | grep plotly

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
docker-compose exec api cat /tmp/.requirements_hash

# Frontend container hash
docker-compose exec frontend cat /tmp/.package_hash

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
docker-compose logs agentic-ui | grep "Starting UI container entrypoint"
```

---

**Platform Engineering Best Practice**: These entrypoint scripts follow the **"convention over configuration"** principle, making dependency management invisible to developers while ensuring consistency across environments.
