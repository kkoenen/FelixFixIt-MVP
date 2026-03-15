# FelixFixIt

Issue reporting system for the **Nationaal VideoGame Museum Zoetermeer**.

Visitors open the app → camera scanner appears → scan QR code on the machine → report an issue in seconds.
Technical staff manage and resolve issues via the admin interface.

---

## Demo

Two sample games are pre-loaded. Scan these QR codes to try the visitor flow:

### Pac-Man
`https://felix.keeskoenen.com/game/pac-man`

![Pac-Man QR code](docs/qr-codes/pac-man.png)

### Space Invaders
`https://felix.keeskoenen.com/game/space-invaders`

![Space Invaders QR code](docs/qr-codes/space-invaders.png)

> **Note:** QR codes point to the configured `base_url`. When running locally, browse directly to `http://localhost:8000/game/pac-man` or `http://localhost:8000/game/space-invaders`.

Admin login: `http://localhost:8000/admin/login` — username `admin` / password `changeme123`

---

## Quick Start (Docker)

```bash
git clone <repo>
cd mms-Felix-Fix-It

# Start the application
docker-compose up --build

# App is available at http://localhost:8000

# (optional) Seed demo games and generate QR codes
docker exec felixfixit python seed_demo.py
```

Data (database, uploads, exports) is stored in a named Docker volume `felix_data` and persists across restarts.

---

## Running Locally (Development)

**Requirements:** Python 3.12+

```bash
cd app

# Create virtualenv
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Edit config.yml to use a local data path:
#   paths:
#     data_dir: ./data

# Seed demo games (creates ./data/felix.db + QR code PNGs in docs/)
python seed_demo.py

# Run
uvicorn main:app --reload
```

App starts at `http://localhost:8000`.

---

## Visitor Flow

1. Open `http://<base_url>` — camera QR scanner appears immediately
2. Point camera at QR code sticker on the arcade machine
3. App navigates to the game page: shows photos, open issues, report form
4. Select severity, optionally add description / photos / voice recording
5. Optionally check "Keep me informed" to receive email updates
6. Submit — done in under 30 seconds

**No QR code?** Tap "Zoek een spel" (Find a game) to search by name.

---

## Configuration

All settings are in `app/config.yml`. Edit this file before deploying.

### Key settings

| Setting | Description | Default |
|---|---|---|
| `base_url` | Public hostname (used in QR codes) | `felix.keeskoenen.com` |
| `museum_name` | Displayed in header and emails | `Nationaal VideoGame Museum` |
| `default_language` | `nl` or `en` | `nl` |
| `secret_key` | Session signing key — **change this!** | (weak default) |
| `admin.username` | Seed admin username | `admin` |
| `admin.password` | Seed admin password — **change this!** | `changeme123` |

### SMTP (email notifications)

```yaml
smtp:
  host: smtp.example.com
  port: 587
  username: user@example.com
  password: secret
  use_tls: true
  from_address: felix@museum.nl
  from_name: FelixFixIt
```

Email is only sent when a reporter checked "Keep me informed" and the issue status changes.

### Email templates

Configured under `email_templates.issue_update` in `config.yml`.
Available variables (use `{variable_name}` syntax):

| Variable | Description |
|---|---|
| `{game_title}` | Title of the reported game |
| `{status}` | New status (translated) |
| `{museum_name}` | Museum name from config |
| `{app_name}` | App name from config |

### Branding

Replace `app/static/images/logo.png` with your museum logo.
The logo is used in all page headers.
Recommended size: ~250×150px, PNG with transparency.

To change colours, edit `branding.primary_color` in `config.yml` (hex value).

---

## Admin Setup

The first admin account is created automatically from `config.yml` on first startup.

**Default credentials:**
```
username: admin
password: changeme123
```

Login at: `http://localhost:8000/admin/login`

**Change the password** by updating `config.yml` and deleting the existing admin user from the database, or by updating it directly in the DB.

---

## Storage Structure

```
/data/
├── felix.db                     # SQLite database
├── uploads/
│   ├── games/                   # Game photos (JPEG, auto-converted)
│   │   └── <uuid>.jpg
│   └── issues/                  # Issue photos and audio
│       ├── <uuid>.jpg
│       └── <uuid>.webm
└── exports/                     # Generated export ZIPs
    └── felix_export_YYYYMMDD_HHmmss.zip
```

In Docker, `/data` is mapped to the `felix_data` volume.
To back up, copy the volume contents or use the export feature.

---

## Export

Export all data (games, issues, media) as a ZIP:

- **Admin UI:** `/admin/export` → click "Download export"
- **API:** `GET /api/admin/export` (requires admin session)

The ZIP contains:
```
data/games.json
data/issues.json
metadata.json
media/games/<uuid>.jpg
media/issues/<uuid>.jpg
media/issues/<uuid>.webm
```

---

## API

Interactive API docs: `http://localhost:8000/api/docs`

### Public endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/games` | List all active games |
| `GET` | `/api/games?q=pac` | Search games |
| `GET` | `/api/games/{identifier}` | Get game by identifier |
| `GET` | `/api/games/{identifier}/issues` | Open issues for a game |
| `POST` | `/api/games/{identifier}/issues` | Create issue (JSON) |

### Admin endpoints (requires admin session)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/admin/login` | Login `{username, password}` |
| `POST` | `/api/admin/logout` | Logout |
| `POST` | `/api/admin/games` | Create game |
| `PATCH` | `/api/admin/games/{id}` | Update game |
| `GET` | `/api/admin/games/{id}/qr` | QR code PNG |
| `PATCH` | `/api/admin/issues/{id}/severity` | Update severity |
| `PATCH` | `/api/admin/issues/{id}/status` | Update status |
| `GET` | `/api/admin/export` | Download ZIP export |

---

## QR Code Format

```
https://<base_url>/game/<identifier>
```

Example: `https://felix.keeskoenen.com/game/pac-man`

QR codes can be downloaded as PNG from the game detail page in admin (`/admin/games/{id}`).

---

## Development Notes

- The app runs as a **single process** in one container
- Database: **SQLite** at `/data/felix.db`
- Sessions: signed cookies via `itsdangerous` (Starlette SessionMiddleware)
- Passwords: hashed with **bcrypt** via passlib
- Images: auto-converted to JPEG on upload via **Pillow**
- QR scanner: **html5-qrcode** JS library — uses device camera, falls back gracefully
- Speech input: **Browser Web Speech API** (Chrome/Edge; hidden if unsupported)
- Authentication is designed for easy replacement (single `require_admin` dependency)
