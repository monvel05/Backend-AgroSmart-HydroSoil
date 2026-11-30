# AgroSmart Hydro-Soil — Backend API

FastAPI REST backend (`v1.0.0`) for **AgroSmart Hydro-Soil**, an integrated agricultural management platform supporting furrow/drip soil irrigation (`rodado`) and hydroponic (`hidroponico`) systems.

It provides JWT-authenticated user APIs, dual **MongoDB Atlas / local JSON** persistence across **7 collections**, **4 scikit-learn AI models** (NLP phytosanitary log classification + neural network irrigation forecasting) with automatic heuristic/lexicon fallbacks, **multi-circuit ESP32 IoT** telemetry/command endpoints with a dynamic Arduino `.ino` firmware generator, and per-user **Conpot / Dozzle ICS/SCADA honeypot** configuration and event monitoring.

> **Companion Repository:** The Ionic + Angular + Capacitor web/Android client lives in the separate repository [`Frontend-AgroSmart-HydroSoil`](https://github.com/monvel05/Frontend-AgroSmart-HydroSoil.git).

---

## Architecture & Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| **Web Framework** | FastAPI `>=0.110.0`, Pydantic `>=2.9.0` | App version `1.0.0`, permissive CORS enabled (`allow_origins=["*"]`) |
| **ASGI Server** | Uvicorn (`uvicorn[standard]>=0.29.0`) | Serves API + Swagger (`/docs`) and ReDoc (`/redoc`) |
| **Runtime** | Python `>=3.11` | Verified on Python `3.14.2` |
| **Persistence** | PyMongo `>=4.6.0` + `dnspython>=2.7.0,<3.0.0` | MongoDB Atlas / local MongoDB with automatic `local_db_store.json` fallback |
| **AI / ML** | `scikit-learn==1.9.1`, `numpy>=2.0.0`, `scipy>=1.10.0`, `joblib>=1.6.0` | 4 `.joblib` artifacts in `ai_models/` + built-in lexicon/heuristic fallbacks |
| **Security** | Python stdlib (`hashlib`, `hmac`, `secrets`) | PBKDF2-HMAC-SHA256 (`100,000` iterations) + HS256 JWT + per-device `X-Device-Token` |
| **Config / HTTP** | `python-dotenv>=1.0.1`, `httpx>=0.27.0` | Loads `.env` at startup; `httpx` supports `TestClient` / optional HTTP integrations |

### Repository Layout

```text
Backend-AgroSmart-HydroSoil/
├── app/
│   ├── __init__.py
│   ├── config.py                # Reads all 11 environment variables from .env
│   ├── database.py              # DatabaseManager (MongoDB Atlas + local_db_store.json fallback)
│   ├── main.py                  # FastAPI app, CORS, and all 30 custom /api/* endpoints
│   ├── models.py                # Pydantic request/response schemas
│   ├── security.py              # PBKDF2-HMAC-SHA256 hashing & HS256 JWT helpers
│   ├── seed_data.py             # Demo users & initial seed records for all 7 collections
│   └── services/
│       └── ai_service.py        # Model 1 (NLP pests) & Model 2 (MLP irrigation) + fallbacks
├── ai_models/
│   ├── README_COLAB.md          # Colab training & .joblib export guide
│   ├── modelo_plagas_nlp.joblib # Model 1: LogisticRegression (18 pest/anomaly classes)
│   ├── vectorizador_plagas.joblib # Model 1: TfidfVectorizer (160 Spanish agricultural terms)
│   ├── modelo_categoria_plagas.joblib # Model 1: LogisticRegression (4 phytosanitary categories)
│   └── modelo_prevision_riego.joblib  # Model 2: dict (MLPRegressor + StandardScalers)
├── .env.example                 # Safe environment variable template (all 11 variables)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prerequisites

- **Python `>=3.11`** (verified on Python **`3.14.2`**) and `pip`.
- **Optional:** A **MongoDB Atlas** cluster (or local MongoDB server). No database installation is required for quick local testing—if `MONGODB_URI` is left empty or unreachable, the backend automatically initializes and persists data in `local_db_store.json`.

---

## Installation (From Zero)

### 1. Clone the repository

```bash
git clone https://github.com/monvel05/Backend-AgroSmart-HydroSoil.git
cd Backend-AgroSmart-HydroSoil
```

### 2. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

*(If PowerShell blocks script activation, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` once.)*

**macOS / Linux (bash/zsh):**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> **Dependency Notes ([requirements.txt](requirements.txt)):**
> - `scikit-learn==1.9.1` is pinned to match the exact serialization version of all 4 `.joblib` artifacts in `ai_models/` and prevent `InconsistentVersionWarning` or deserialization errors.
> - `numpy>=2.0.0` is required because the `.joblib` files reference `numpy._core.multiarray`.
> - `dnspython>=2.7.0,<3.0.0` is declared explicitly so `mongodb+srv://` Atlas SRV connections work across all `pymongo>=4.6.0` releases.

---

## Environment Configuration (`.env`)

Create your local `.env` file from [`.env.example`](.env.example) before starting the server (`.env` is gitignored—**never commit real secrets**):

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

[app/config.py](app/config.py) reads **11** environment variables from `.env` (using `BASE_DIR = Backend-AgroSmart-HydroSoil/`):

| # | Variable | Default in `app/config.py` | Default in `.env.example` | Description |
|---|---|---|---|---|
| 1 | `MONGODB_URI` | `""` | `""` (empty) | MongoDB Atlas SRV (`mongodb+srv://...`) or local URI. Leaving it empty (or keeping `<usuario>` / `tu_usuario`) activates automatic `local_db_store.json` persistence. |
| 2 | `DATABASE_NAME` | `"agrosmart_hydrosoil"` | `agrosmart_hydrosoil` | Target MongoDB database name. |
| 3 | `JWT_SECRET_KEY` | *(dev fallback in `app/config.py`)* | `cambia-esta-clave-secreta-en-produccion` | HMAC-SHA256 secret key used to sign JWT access tokens. Generate a strong secret in production (`python -c "import secrets; print(secrets.token_hex(32))"`). |
| 4 | `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | `1440` | JWT lifetime in minutes (`1440` = 24 hours). |
| 5 | `AI_MODELS_DIR` | `"ai_models"` | `ai_models` | Base directory for `.joblib` model artifacts relative to repository root. |
| 6 | `PLAGUE_MODEL_FILE` | `"ai_models/modelo_plagas_nlp.joblib"` | `ai_models/modelo_plagas_nlp.joblib` | Model 1 pest/anomaly `LogisticRegression` classifier (18 classes). |
| 7 | `PLAGUE_VECTORIZER_FILE` | `"ai_models/vectorizador_plagas.joblib"` | `ai_models/vectorizador_plagas.joblib` | Model 1 `TfidfVectorizer` (160 Spanish agricultural terms). |
| 8 | `PLAGUE_CATEGORY_MODEL_FILE` | `"ai_models/modelo_categoria_plagas.joblib"` | `ai_models/modelo_categoria_plagas.joblib` | Model 1 phytosanitary category `LogisticRegression` classifier (4 classes). |
| 9 | `IRRIGATION_MODEL_FILE` | `"ai_models/modelo_prevision_riego.joblib"` | `ai_models/modelo_prevision_riego.joblib` | Model 2 neural network bundle (`dict` containing `MLPRegressor` + `StandardScaler`s). |
| 10 | `EXTERNAL_PLAGUE_API_URL` | `""` | `""` | Reserved optional URL for delegating plague inference externally (**currently unused** in `app/`). |
| 11 | `EXTERNAL_IRRIGATION_API_URL` | `""` | `""` | Reserved optional URL for delegating irrigation inference externally (**currently unused** in `app/`). |

---

## Database & Seed Data (7 Collections)

### Dual Persistence Mode ([app/database.py](app/database.py))

At startup, `DatabaseManager.connect()` inspects `MONGODB_URI`:

1. **MongoDB Mode:** If `MONGODB_URI` is populated (and does not contain `<usuario>` or `tu_usuario`), PyMongo connects with `serverSelectionTimeoutMS=4000` (`maxPoolSize=20`, `minPoolSize=2`) and pings `admin`. On success, it creates indexes and seeds any empty collection automatically.
2. **Local JSON Fallback Mode:** If `MONGODB_URI` is empty or MongoDB fails to respond (e.g., offline or DNS error), the backend automatically loads `local_db_store.json` (gitignored). If `local_db_store.json` does not exist yet, it creates and seeds it automatically.

### The 7 Official Collections

| # | Collection Name | Key Indexes | Initial Seed Count | Purpose |
|---|---|---|---|---|
| 1 | `usuarios` | `email` | 2 | Farmer/operator accounts (PBKDF2-SHA256 hashed passwords) |
| 2 | `dispositivos_seguridad` | `agricultor_id`, `dispositivo_id` | 3 | Registered ESP32 circuits, GPIO sensor lists, valve states, `X-Device-Token`s, intrusion counters |
| 3 | `lecturas_sensores` | `agricultor_id` | 5 | Telemetry readings (`humedad_suelo`, `ph`, `electroconductividad`, `evaporacion_predicha`, `temperatura_amb`, `humedad_amb`, `lluvia_detectada`, `caudal_lpm`) |
| 4 | `rutinas_riego` | `agricultor_id` | 3 | Manual and AI-optimized irrigation routines (`Programado`, `En Curso`, `Manual Activo`, `Completado`, `Cancelado`) |
| 5 | `bitacoras_sensores` | `agricultor_id` | 3 | Field observations (`texto_raw`) enriched with Model 1 NLP `procesamiento_ia` metadata |
| 6 | `honeypot_configs` | `agricultor_id` | 1 | Per-user Conpot + Dozzle VM host IP and port settings |
| 7 | `honeypot_eventos` | `agricultor_id` | 4 | Captured ICS/SCADA honeypot intrusion events (Modbus, S7comm, HTTP, etc.) |

### Automatic Seeding & Manual Reset

- **No manual seed script is needed.** All 7 collections from [app/seed_data.py](app/seed_data.py) are populated automatically on first startup.
- To wipe and restore all 7 collections to their clean demo state at any time, send an authenticated `POST /api/seed` request (or click **Restore Demo Data (Seed)** in the frontend **desktop left sidebar** under the connection status panel, hidden on `<= 1024px` mobile viewports).

### Demo Credentials

| Email | Password | Name | Role | `agricultor_id` | Seeded Resources |
|---|---|---|---|---|---|
| `admin@agrosmart.mx` | `admin123` | Ing. Monserrat Valdivia | `Administradora de Riego e IA` | `AGR-UTC-01` | `ESP32-CIRCUITO-01` (`rodado`), `ESP32-CIRCUITO-02` (`hidroponico`), Conpot/Dozzle honeypot config & 4 events |
| `campo@agrosmart.mx` | `campo123` | Carlos Mendoza | `Operador de Campo y Fitosanidad` | `AGR-UTC-02` | `ESP32-CIRCUITO-03` (`rodado`, seeded in `"Alerta Seguridad"` state) |

---

## AI Models Setup (`ai_models/*.joblib`)

The repository includes all 4 pre-trained `.joblib` artifacts in `ai_models/`, loaded at startup by [app/services/ai_service.py](app/services/ai_service.py):

### Model 1 — NLP Pest & Anomaly Classification (3 Artifacts)

1. `ai_models/vectorizador_plagas.joblib` — `TfidfVectorizer` (160 Spanish agricultural terms; **required** by both classifiers).
2. `ai_models/modelo_plagas_nlp.joblib` — `LogisticRegression` predicting 18 pest, disease, hydraulic, or healthy crop classes.
3. `ai_models/modelo_categoria_plagas.joblib` — `LogisticRegression` predicting 4 high-level categories (`Deficiencia_Hidrica`, `Enfermedad_Hongos`, `Estado_Optimo`, `Plaga`).

Before vectorizing `texto_raw`, `AIService.analizar_bitacora_plagas()` strips explicit Spanish negations (`sin`, `no hay`, `libre de`, etc.) and stopwords, then reconciles TF-IDF + LogisticRegression outputs with a built-in Spanish phytosanitary lexicon (`catalogo_plagas`).

### Model 2 — Irrigation & Evaporation Forecasting (1 Artifact)

4. `ai_models/modelo_prevision_riego.joblib` — Python `dict` containing:
   - `"model"`: `MLPRegressor(hidden_layer_sizes=(64, 32))`
   - `"scaler_X"`, `"scaler_y"`: `StandardScaler` instances for 7 inputs (`['temp', 'hum_aire', 'hum_suelo', 'luz', 'ph', 'ec', 'kc_planta']`) and 2 outputs (`['humedad_futura', 'evaporacion']`)
   - `"source_notebook"`: `'MODELO_RIEGO_UNIVERSAL_AGROSMART.ipynb'`

When not passed explicitly by `app/main.py`, `AIService.optimizar_riego()` defaults `temperatura=26.0`, `humedad_aire=55.0`, and `luz=650.0`. Downstream duration (`duracion_minutos`), water volume (`volumen_agua_litros`), and A/B fertigation dosing (`mezcla_fertirriego`) are computed from the predicted evaporation and crop system (`rodado` vs `hidroponico`).

### Fallbacks & Retraining

- **Automatic Fallback:** If any `.joblib` file is missing or fails to load, `ai_service.py` seamlessly falls back to its built-in Spanish lexicon engine and heuristic evaporation/irrigation formulas so the API stays operational.
- **External URLs:** `EXTERNAL_PLAGUE_API_URL` and `EXTERNAL_IRRIGATION_API_URL` are reserved configuration variables and are currently unused.
- **Colab Retraining Guide:** See [ai_models/README_COLAB.md](ai_models/README_COLAB.md) for exact Google Colab package pins (`"scikit-learn==1.9.1"`) and export snippets.

---

## Running the Server

Start the FastAPI development server (binding `0.0.0.0` so Android emulators, physical phones, and ESP32 devices on your LAN can connect):

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Once running:
- **Health Check:** `http://localhost:8000/api/status`
- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`

---

## API Reference (30 Custom Endpoints)

Authentication schemes used across [app/main.py](app/main.py):
- **Public:** No header required.
- **Bearer JWT:** `Authorization: Bearer <access_token>` (obtained from `/api/auth/login` or `/api/auth/register`).
- **`X-Device-Token`:** `X-Device-Token: <ags_tok_...>` (per-circuit hardware token for ESP32 nodes).
- **Optional Bearer JWT:** Accepts `agricultor_id` in the JSON body, falls back to Bearer JWT user if present, or defaults to `"AGR-UTC-01"`.

### 1. System & Authentication (4)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/status` | Public | System status, active persistence mode (MongoDB vs `local_db_store.json`), and loaded AI models |
| `POST` | `/api/seed` | Bearer JWT | Reset and re-seed all 7 database collections (`reset_seed_data()`) |
| `POST` | `/api/auth/login` | Public | Authenticate with `{ email, password }`; returns HS256 `access_token` + `usuario` profile |
| `POST` | `/api/auth/register` | Public | Register a new `usuarios` record (PBKDF2 hashed) and return `access_token` + `usuario` |

### 2. Dashboard & Sensor Telemetry (3)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/dashboard` | Bearer JWT | Consolidated user-scoped summary, latest reading, circuits, routines, logs, honeypot, and AI/DB status (`?dispositivo_id`, `?tipo_cultivo`) |
| `GET` | `/api/lecturas` | Bearer JWT | List user's sensor readings (`lecturas_sensores`) sorted newest-first (`?dispositivo_id`, `?tipo_cultivo`) |
| `POST` | `/api/lecturas/simular` | Bearer JWT | Save a simulated web telemetry reading for a circuit with Model 2 `evaporacion_predicha` |

### 3. Irrigation Routines: Manual & AI (5)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/rutinas` | Bearer JWT | List user's irrigation routines (`rutinas_riego`, optional `?dispositivo_id`) |
| `POST` | `/api/rutinas/manual` | Bearer JWT | Create a manual routine; opens circuit valve (`En Riego Manual`) when `ejecutar_ahora=true` |
| `POST` | `/api/rutinas/optimizar-ia` | Bearer JWT | Run Model 2 (`optimizar_riego`) from latest circuit telemetry or input values and save routine |
| `PATCH` | `/api/rutinas/{rutina_id}/estado` | Bearer JWT | Update routine status (`?estado=...`) and sync circuit `valvula_abierta` state |
| `DELETE` | `/api/rutinas/{rutina_id}` | Bearer JWT | Delete a user-owned irrigation routine |

### 4. Pest NLP Field Logs (4)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/bitacoras` | Bearer JWT | List user's field logs (`bitacoras_sensores`) sorted newest-first |
| `POST` | `/api/ia/analizar-texto` | Bearer JWT | Live-preview Model 1 NLP pest classification on `{ texto_raw }` without saving |
| `POST` | `/api/bitacoras` | Bearer JWT | Analyze `{ texto_raw }` with Model 1 and persist log to `bitacoras_sensores` |
| `DELETE` | `/api/bitacoras/{bitacora_id}` | Bearer JWT | Delete a user-owned field log |

### 5. Multi-Circuit ESP32 & `.ino` Firmware Generator (8)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/circuitos` | Bearer JWT | List user's registered ESP32 circuits (`dispositivos_seguridad`) |
| `POST` | `/api/circuitos` | Bearer JWT | Register a new ESP32 circuit, generate `ags_tok_<20hex>` token, and insert an initial reading |
| `POST` | `/api/circuitos/{dispositivo_id}/valvula` | Bearer JWT | Directly open or close a solenoid valve (`"Manual Activo"` routine created when opened) |
| `POST` | `/api/circuitos/{dispositivo_id}/rotar-token` | Bearer JWT | Rotate `X-Device-Token`, reset `intentos_no_autorizados` to `0`, and restore `"Activo"` status |
| `POST` | `/api/circuitos/{dispositivo_id}/simular-intruso` | Bearer JWT | Simulate a failed unauthorized attempt; transitions circuit to `"Alerta Seguridad"` at `>= 3` attempts |
| `PUT` | `/api/circuitos/{dispositivo_id}` | Bearer JWT | Update circuit metadata, assigned IP, coverage area (`m2`), and active `sensores` list |
| `GET` | `/api/circuitos/{dispositivo_id}/codigo-ino` | Bearer JWT | Generate a custom C++ Arduino `.ino` sketch embedding host LAN IP (`detect_local_lan_ip()`), token, and GPIO pins |
| `DELETE` | `/api/circuitos/{dispositivo_id}` | Bearer JWT | Delete a user-owned ESP32 circuit |

### 6. Hardware IoT for ESP32 Nodes (2)

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/iot/telemetria` | `X-Device-Token` | Ingest live ESP32 sensor telemetry, update heartbeat/IP, and return Model 2 recommendation (`403` increments unauthorized attempts) |
| `GET` | `/api/iot/comando/{dispositivo_id}` | `X-Device-Token` | Poll valve command (`abrir_valvula`, duration, volume, fertigation mix) and update `ultimo_heartbeat_iot` |

### 7. ICS/SCADA Honeypot: Conpot & Dozzle (4)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/honeypot/eventos` | Bearer JWT | Retrieve user's Conpot/Dozzle VM config, 9 monitored ICS protocols, and captured events |
| `POST` | `/api/honeypot/config` | Bearer JWT | Save or update Conpot/Dozzle VM IP and ports (`dozzle_port`, `technodrome_port`) |
| `DELETE` | `/api/honeypot/config` | Bearer JWT | Remove user's Conpot/Dozzle configuration |
| `POST` | `/api/honeypot/ingestar` | Optional Bearer JWT | Ingest an external ICS/SCADA honeypot intrusion event into `honeypot_eventos` |

---

## IoT (ESP32) & Honeypot Notes

- **Dynamic `.ino` Sketch Generation:** Requesting `GET /api/circuitos/{dispositivo_id}/codigo-ino` auto-detects the backend machine's LAN IPv4 address (`detect_local_lan_ip()`), injects the circuit's `X-Device-Token`, and maps only the selected hardware peripherals (`humedad_suelo` -> GPIO 34, `ph` -> GPIO 35, `ec` -> GPIO 32, `dht11` -> GPIO 4, `lluvia` -> GPIO 33, `flujo` -> GPIO 27, `valvula` -> GPIO 26).
- **Conpot + Dozzle Honeypot:** Each user can link an external Conpot/Dozzle VM via `/api/honeypot/config` and push ICS/SCADA alerts into `/api/honeypot/ingestar`.

---

## Troubleshooting

### 1. MongoDB Atlas DNS / Connection Fallback & Stale `local_db_store.json`
- **Symptom:** Startup logs show fallback to `local_db_store.json` even when `MONGODB_URI` is set, or an old local JSON store is missing `honeypot_configs` / `honeypot_eventos`.
- **Cause:** `DatabaseManager` falls back to `local_db_store.json` if `MONGODB_URI` fails SRV DNS resolution or times out (`serverSelectionTimeoutMS=4000`). If an older `local_db_store.json` already exists on disk, it is loaded as-is.
- **Fix:** Verify Atlas IP Allowlist, internet/DNS connectivity, and credentials in `.env`. To refresh a stale `local_db_store.json`, call `POST /api/seed` (authenticated) or delete `local_db_store.json` and restart Uvicorn.

### 2. `scikit-learn` / `.joblib` Deserialization Errors or Warnings
- **Symptom:** `InconsistentVersionWarning`, `ModuleNotFoundError: No module named 'numpy._core'`, or AI status reporting heuristic fallback despite `.joblib` files existing.
- **Cause:** Running outside `.venv` or with mismatched `scikit-learn` / `numpy` versions.
- **Fix:** Ensure Python `>=3.11` and install exact versions inside `.venv` using `pip install -r requirements.txt` (`scikit-learn==1.9.1`, `numpy>=2.0.0`). Always launch Uvicorn from the activated `.venv`.

### 3. Windows Firewall / LAN Port `8000` Unreachable from ESP32 or Phone
- **Symptom:** `http://localhost:8000/docs` works on the host PC, but physical Android devices or ESP32 boards time out (`ERR_CONNECTION_TIMED_OUT`).
- **Fix:**
  1. Confirm Uvicorn was started with `--host 0.0.0.0 --port 8000` (not `127.0.0.1`).
  2. Allow inbound TCP port `8000` on your **Private** Wi-Fi/LAN network profile in Windows Defender Firewall.
  3. Confirm the host PC, phone, and ESP32 are on the same LAN subnet (no client isolation).

### 4. ESP32 `403` Responses / `"Alerta Seguridad"` Lockout
- **Symptom:** `POST /api/iot/telemetria` or `GET /api/iot/comando/{dispositivo_id}` returns `403`, and/or the circuit status switches to `"Alerta Seguridad"`.
- **Cause:** A missing or invalid `X-Device-Token` increments `intentos_no_autorizados` and returns `403`. Specifically, `POST /api/iot/telemetria` (and `POST /api/circuitos/{dispositivo_id}/simular-intruso`) transitions `estado_actual` to `"Alerta Seguridad"` once unauthorized attempts reach `>= 3`, whereas `GET /api/iot/comando/{dispositivo_id}` returns `403` and increments `intentos_no_autorizados` without altering `estado_actual`.
- **Fix:** Call `POST /api/circuitos/{dispositivo_id}/rotar-token` (or click **Rotar Token** in the frontend), copy the newly generated `.ino` sketch (`GET /api/circuitos/{dispositivo_id}/codigo-ino`), and re-flash the ESP32.
