# Production Deployment Guide

A complete, production-grade guide for deploying the **Library Management & Book Recommendation System** using Docker, Docker Compose, PostgreSQL 16, Redis 7, Django (Gunicorn + WhiteNoise), and React (Nginx reverse proxy).

---

## 1. Architecture Overview

In production, the application is deployed as four containerized services running on an isolated Docker bridge network:

```
                            Internet / Clients
                                   │
                                   ▼ [Port 80 / 443]
                     ┌───────────────────────────┐
                     │   library_frontend        │
                     │   (Nginx Alpine Reverse   │
                     │    Proxy + React SPA)     │
                     └─────────────┬─────────────┘
                                   │
                     ┌─────────────┴─────────────┐
                     │ /api/ & /admin/           │
                     ▼                           │
       ┌───────────────────────────┐             │
       │   library_backend         │             │
       │   (Django 6 + Gunicorn    │             │
       │    WSGI 3 Workers)        │             │
       └─────┬───────────────┬─────┘             │
             │               │                   │
             ▼               ▼                   │
┌──────────────────────────┐ ┌───────────────────┴───────┐
│   library_db             │ │   library_redis           │
│   (PostgreSQL 16 Alpine) │ │   (Redis 7 Alpine Cache)  │
└──────────────────────────┘ └───────────────────────────┘
```

---

## 2. Server Requirements & Sizing

### Recommended Server Specifications
* **OS**: Ubuntu 22.04 LTS or 24.04 LTS (64-bit)
* **Compute**: 2 vCPUs, 2 GB RAM (e.g., AWS EC2 `t3.small`, DigitalOcean Droplet, Hetzner CX22)
* **Storage**: 20+ GB SSD
* **Open Ports**: `22` (SSH), `80` (HTTP), `443` (HTTPS)

### Enable Swap Memory (Crucial for 1–2 GB RAM instances)
Vite asset compilation and Python ML package initialization can consume RAM during builds. Adding 2 GB of swap prevents Out-Of-Memory (OOM) errors:
```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

---

## 3. Server Preparation & Docker Installation

Connect to your production VPS via SSH:
```bash
ssh root@YOUR_SERVER_IP
```

### Install Docker Engine & Docker Compose
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y curl git ufw

# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# Enable Docker on startup
sudo systemctl enable docker
sudo systemctl start docker

# Configure UFW Firewall
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
```

---

## 4. Clone & Environment Configuration

### 1. Clone the Repository
```bash
git clone https://github.com/siddharthghode/Recommondation_system.git
cd Recommondation_system
```

### 2. Configure Production `.env`
Copy the template files:
```bash
cp .env.example .env
cp backend/.env.example backend/.env
```

### 3. Generate a Secure Secret Key
Run this Python one-liner to generate a cryptographically strong secret key:
```bash
python3 -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 4. Edit `.env` and `backend/.env`
Open `.env` in an editor (`nano .env`):
```env
# ==============================================================================
# DATABASE CONFIGURATION (Local PostgreSQL Docker Service)
# ==============================================================================
POSTGRES_DB=library_recommondation
POSTGRES_USER=postgres
POSTGRES_PASSWORD=pass@123
POSTGRES_HOST=db
POSTGRES_PORT=5432
POSTGRES_PORT_HOST=5433
POSTGRES_SSLMODE=disable

# Note: In production or cloud deployments, specify your remote host or DATABASE_URL:
# POSTGRES_HOST=your-remote-db-host
# POSTGRES_SSLMODE=require

# ==============================================================================
# DJANGO SETTINGS
# ==============================================================================
DEBUG=False
DJANGO_SECRET_KEY=paste-your-generated-50-character-secret-key-here
DJANGO_ENV=production
ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com,YOUR_SERVER_IP,backend,frontend
CORS_ALLOWED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
CSRF_TRUSTED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com

# ==============================================================================
# SERVER / PORT CONFIGURATION
# ==============================================================================
FRONTEND_PORT=80

# ==============================================================================
# GOOGLE OAUTH CONFIGURATION (Optional)
# ==============================================================================
GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com
VITE_GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com

# ==============================================================================
# EMAIL CONFIGURATION (Brevo HTTP API - Required for OTPs)
# ==============================================================================
EMAIL_BACKEND=anymail.backends.brevo.EmailBackend
BREVO_API_KEY=xkeysib-your-v3-api-key-here
DEFAULT_FROM_EMAIL=your-verified-brevo-email@example.com

# ==============================================================================
# REDIS CONFIGURATION (Caching & Session Storage)
# ==============================================================================
REDIS_URL=redis://redis:6379/1
REDIS_PORT_HOST=6379
```

> **Brevo HTTP API (Port 443 HTTPS)**: 
> We use Brevo's REST API via `django-anymail[brevo]` instead of SMTP. This runs directly over HTTPS port 443 and works reliably in containerized and cloud environments like Render without encountering outbound SMTP port blocks.
> Get your v3 API key from [Brevo SMTP & API](https://app.brevo.com/settings/keys/api) and verify your sender email under Senders.

---

## 5. Build and Launch

Build and start the application in detached mode:
```bash
docker compose up --build -d
```

### Verification Commands
```bash
# Check running containers (all 4 should be Up / healthy: frontend, backend, db, redis)
docker compose ps

# Verify Redis caching connectivity
docker compose exec redis redis-cli ping
docker compose exec backend python manage.py check_redis

# View live application logs
docker compose logs -f backend
docker compose logs -f frontend

# Test backend health endpoint
curl http://localhost/api/health/
```

---

## 6. Initial Super Admin & Data Setup

### 1. Create Initial Super Admin
```bash
docker compose exec backend python manage.py createsuperuser
```
Follow the interactive prompts to set your username, email, and secure password.

### 2. (Optional) Seed 6,000 Book Catalog
```bash
docker compose exec backend python manage.py import_books
```

### 3. Log in to Django Admin
Visit `http://YOUR_SERVER_IP/admin/` or `https://yourdomain.com/admin/`:
1. Navigate to **Accounts > Departments** and add your academic departments (e.g., *Computer Science*, *Mechanical Engineering*, *History*).
2. Navigate to **Accounts > Users** to create librarian accounts and assign them to departments.

---

## 7. Domain & SSL / HTTPS Setup (Let's Encrypt)

### Option A: Using Certbot & Host Nginx
If you wish to terminate SSL at the host level:
1. Point your Domain's **A Record** (`@` and `www`) to `YOUR_SERVER_IP`.
2. Change `FRONTEND_PORT=8080` in `.env` and recreate containers:
   ```bash
   docker compose up -d --force-recreate frontend
   ```
3. Install host Nginx & Certbot:
   ```bash
   sudo apt install -y nginx certbot python3-certbot-nginx
   ```
4. Configure `/etc/nginx/sites-available/yourdomain.com`:
   ```nginx
   server {
       server_name yourdomain.com www.yourdomain.com;

       location / {
           proxy_pass http://127.0.0.1:8080;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
5. Enable site and issue SSL:
   ```bash
   sudo ln -s /etc/nginx/sites-available/yourdomain.com /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl restart nginx
   sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com
   ```

### Option B: Using Cloudflare SSL
1. Set nameservers to Cloudflare.
2. In Cloudflare SSL/TLS settings, set mode to **Full (Strict)** or **Flexible**.
3. Create an **A Record** pointing to your server's public IP with Proxy status enabled (Orange Cloud).

---

## 7A. Google OAuth 2.0 Production Configuration

This application uses **Google Identity Services (GIS)** ID token verification (no OAuth Client Secret is required on the server). Follow these steps to enable "Sign in with Google" in production:

### 1. Create OAuth Credentials in Google Cloud Console
1. Open [Google Cloud Console](https://console.cloud.google.com/) and select or create your project.
2. Go to **APIs & Services > OAuth consent screen**:
   - Choose **External** (or **Internal** if restricting strictly to a Google Workspace university domain).
   - Fill in **App name**, **User support email**, **Authorized domains** (e.g., `yourdomain.com`), and **Developer contact information**.
   - Scopes: only the default non-sensitive scopes (`openid`, `email`, `profile`) are required.
   - **Important for Production**: Under **Publishing status**, click **Publish App** (leave it in *Testing* only while testing with up to 100 listed test emails).
3. Go to **APIs & Services > Credentials > Create Credentials > OAuth client ID**:
   - **Application type**: **Web application**
   - **Authorized JavaScript origins** (must match exact scheme, host, and port with **no trailing slash**):
     - Production domain: `https://yourdomain.com` and `https://www.yourdomain.com`
     - Render static site (if using Render): `https://library-frontend.onrender.com`
     - Local development (optional): `http://localhost:5173`, `http://localhost`
   - **Authorized redirect URIs**: Not required for GIS button/One Tap popup flow, though adding your origin URL is harmless.
4. Copy the generated **Client ID** (`xxxx.apps.googleusercontent.com`).

### 2. Configure Production Environment Variables

#### Option A: Docker Compose / VPS
Set the Client ID in the root `.env` file:
```env
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
VITE_GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
```
Then rebuild and restart both services so the frontend bundle receives `VITE_GOOGLE_CLIENT_ID` at build time and the backend validates token audiences against `GOOGLE_CLIENT_ID`:
```bash
docker compose up -d --build backend frontend
```
> **Note**: Even if the frontend image was pre-built without `VITE_GOOGLE_CLIENT_ID`, the frontend automatically queries `/api/auth/google/config/` at runtime to pick up `GOOGLE_CLIENT_ID` from the backend. If `GOOGLE_CLIENT_ID` is unset on the backend, `/api/auth/google/` fails closed (`503`) and the Google Sign-In button is automatically hidden.

#### Option B: Render (`render.yaml`)
In the Render Dashboard:
1. Set `GOOGLE_CLIENT_ID` on the **`library-backend`** service.
2. Set `VITE_GOOGLE_CLIENT_ID` to the exact same Client ID on the **`library-frontend`** static site and trigger a rebuild.

### 3. Reverse Proxy Headers (HTTPS)
If you terminate SSL on a host Nginx / load balancer in front of `library_frontend`, ensure it preserves:
- `Cross-Origin-Opener-Policy: same-origin-allow-popups` (do **not** force `same-origin`, which blocks Google Sign-In popups)
- `Referrer-Policy: strict-origin-when-cross-origin` (required by GIS to verify the request origin)

---

## 8. Database Backups & Maintenance

> Replace `postgres` and `library_recommondation` below if you changed `POSTGRES_USER` or `POSTGRES_DB` in `.env`.

### 1. Create a Database Backup
```bash
docker compose exec db pg_dump -U postgres -d library_recommondation > backup_$(date +%Y%m%d_%H%M%S).sql
```

### 2. Restore Database from Backup
```bash
cat backup_20260822_120000.sql | docker compose exec -T db psql -U postgres -d library_recommondation
```

### 3. Automated Daily Cron Backup
Add a cron job (`crontab -e`):
```bash
0 2 * * * cd /root/Recommondation_system && docker compose exec db pg_dump -U postgres -d library_recommondation > /root/backups/db_$(date +\%F).sql 2>&1
```

---

## 9. Production Troubleshooting

| Issue | Likely Cause | Fix |
| :--- | :--- | :--- |
| **`CSRF verification failed` (403)** | Missing domain in CSRF whitelist | Add `https://yourdomain.com` to `CSRF_TRUSTED_ORIGINS` in `.env` and run `docker compose up -d backend`. |
| **`DisallowedHost` (400)** | Domain not in allowed hosts | Add your domain to `ALLOWED_HOSTS` in `.env`. |
| **OTP Email not sending** | Invalid Brevo API key or unverified sender | Verify `BREVO_API_KEY` and ensure `DEFAULT_FROM_EMAIL` matches a verified sender in Brevo. Check logs with `docker compose logs backend`. |
| **Google Sign-In `origin_mismatch`** | Google Cloud Console origin missing | Add `https://yourdomain.com` (and `https://www.yourdomain.com`, without trailing slashes) to **Authorized JavaScript origins** in Google Cloud Console. |
| **Google Sign-In `403: access_denied` for other users** | OAuth consent screen still in *Testing* mode | Go to Google Cloud Console > **OAuth consent screen** and click **Publish App**. |
| **Google Sign-In button hidden or returns `503`** | `GOOGLE_CLIENT_ID` not configured on backend | Set `GOOGLE_CLIENT_ID` in `.env` (or Render backend env) and restart `backend`: `docker compose up -d backend`. |
| **Google token audience mismatch (`400`)** | Frontend & backend Client IDs differ | Ensure `VITE_GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_ID` use the exact same Web Client ID, then rebuild `frontend` if set at build time. |
| **Out of Memory during build** | RAM exhausted during `npm run build` | Add a 2GB swap file as documented in Section 2. |
| **Redis connection failure** | Redis container not running or URL mismatch | Run `docker compose ps` to ensure `library_redis` is healthy. Test with `docker compose exec backend python manage.py check_redis`. (Django gracefully falls back if Redis is offline with `IGNORE_EXCEPTIONS=True`). |
