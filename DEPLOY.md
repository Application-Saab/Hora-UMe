# Deploying UMe

This repository holds two separate parts:

| Folder | What it is | Where it runs |
|---|---|---|
| `backend/` | The UMe API (Python/FastAPI) that analyses, picks and edits photos | A Linux server (cloud VM) |
| `mobile/` | The UMe app (React Native/Expo) | Android/iOS phones |

Deploy the API first, then build the app pointing at it. Docker is optional; the main steps below don't use it.

---

## Run the API on your own computer (Windows, no Docker)

You need **Python 3.12 or 3.13** from https://www.python.org/downloads/. During setup, tick
**"Add python.exe to PATH"**. No database install is needed: UMe uses a built-in SQLite file by default.

In PowerShell, from the folder where you cloned the repo (for example `C:\m`):
```powershell
cd C:\m\backend
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # lets this window run the activate script
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python download_models.py
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000/health. It should show `{"ok":true}`. Leave the window open while you use the app.
Next time, you only need the `cd`, `Set-ExecutionPolicy`, `Activate.ps1` and `uvicorn` lines.

- Photos and the database are saved in `backend\data`. Delete that folder to start fresh.
- To use the app on a phone, allow Python through Windows Firewall when Windows asks. In the app's
  Profile tab, set the server to `http://<your PC's IPv4 address>:8000` (find it with `ipconfig`).
- macOS/Linux: the same steps with `python3 -m venv .venv` and `source .venv/bin/activate`.

---

## Part 1: Deploy the API on a server (no Docker)

Tested on Ubuntu 24.04. The API runs as a normal service (systemd) behind nginx, with a free HTTPS
certificate from Let's Encrypt.

### 1. Get a server and a domain
- A Linux VM with **4 vCPU, 8 GB RAM, 80+ GB disk**, Ubuntu 24.04. For example AWS Lightsail / EC2,
  DigitalOcean, Hetzner or Azure. Photos are stored on the server's disk; plan about 10 GB per 1,000 photos.
- A domain or subdomain for the API, for example `api.yourdomain.com`.
- In your DNS settings, add an **A record**: `api.yourdomain.com → <server's public IP>`.
- In the server's firewall / security group, allow inbound ports **22, 80 and 443** only.

### 2. Install system packages
```bash
ssh ubuntu@<server-ip>
sudo apt update
sudo apt install -y git python3-venv python3-pip nginx certbot python3-certbot-nginx libegl1 libgles2
```
(`libegl1` and `libgles2` are needed by the face-analysis library.)

### 3. Get the code and install the API
```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin ume
sudo git clone https://github.com/Application-Saab/Hora-UMe.git /opt/ume
sudo chown -R ume:ume /opt/ume
cd /opt/ume/backend
sudo -u ume python3 -m venv .venv
sudo -u ume .venv/bin/pip install -r requirements.txt
sudo -u ume .venv/bin/python download_models.py
sudo mkdir -p /var/lib/ume && sudo chown ume:ume /var/lib/ume
```

### 4. Configure
```bash
sudo mkdir -p /etc/ume
sudo cp /opt/ume/deploy/ume.env.example /etc/ume/ume.env
sudo nano /etc/ume/ume.env          # set UME_API_KEY to a long random value (openssl rand -hex 24)
sudo chmod 600 /etc/ume/ume.env
```
The app must send this key, so keep it; you'll need it in Part 2.
The database is SQLite in `/var/lib/ume`, which is fine for one server. The file shows how to switch to PostgreSQL later.

### 5. Start the API as a service
```bash
sudo cp /opt/ume/deploy/ume-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ume-api
curl http://127.0.0.1:8000/health          # {"ok":true}
```

### 6. Put nginx and HTTPS in front
```bash
sudo cp /opt/ume/deploy/nginx-ume.conf /etc/nginx/sites-available/ume
sudo sed -i 's/api.example.com/api.yourdomain.com/' /etc/nginx/sites-available/ume
sudo ln -s /etc/nginx/sites-available/ume /etc/nginx/sites-enabled/ume
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d api.yourdomain.com         # free HTTPS, renews automatically
```

### 7. Check it
```bash
curl https://api.yourdomain.com/health                                   # {"ok":true}
curl -H "Authorization: Bearer <UME_API_KEY>" https://api.yourdomain.com/styles
```

### Day-to-day
```bash
# update to the latest code
cd /opt/ume && sudo -u ume git pull
sudo -u ume backend/.venv/bin/pip install -r backend/requirements.txt
sudo systemctl restart ume-api
# logs
sudo journalctl -u ume-api -f
# backup photos and database
sudo tar czf ume-backup-$(date +%F).tgz /var/lib/ume
```
Run the API as **one process**, as the service file does. Photo processing runs in background threads inside it.

### Managed hosting instead of your own server
Render, Railway and similar platforms run the API without you managing a server, but two things matter:
they need a **persistent disk** for photos (a paid add-on on both), and the build needs the `libegl1` and
`libgles2` system packages. Without those packages UMe still runs, but falls back to a simpler face detector
that can't tell smiles or closed eyes. Both platforms package the app as a container behind the scenes, so the
own-server route above is usually simpler and cheaper for this app.

## Part 2: Build the Android APK

Builds run on Expo's build service (EAS), so you don't need Android Studio. The free plan is enough.

### 1. One-time setup (on your computer)
- Install Node.js 20 or newer.
- Create a free account at https://expo.dev.
```bash
cd mobile
npm install
npx eas-cli@latest login
npx eas-cli@latest init        # links the app to your Expo account (adds a projectId to app.json)
```

### 2. Point the app at your API
In `mobile/eas.json`, make the `preview` profile build an APK and carry your API address.
Create the file if it doesn't exist:
```json
{
  "cli": { "appVersionSource": "remote" },
  "build": {
    "development": { "developmentClient": true, "distribution": "internal" },
    "preview": {
      "distribution": "internal",
      "android": { "buildType": "apk" },
      "env": { "EXPO_PUBLIC_API_URL": "https://api.yourdomain.com" }
    },
    "production": {
      "env": { "EXPO_PUBLIC_API_URL": "https://api.yourdomain.com" }
    }
  }
}
```
Don't put the API key in this file, because it is committed to the repository. Enter it once in the app instead
(Profile → Access key). Or store it as an EAS secret:
`npx eas-cli@latest env:create --name EXPO_PUBLIC_API_KEY --value <UME_API_KEY> --environment preview --visibility sensitive`.

### 3. Build
```bash
npx eas-cli@latest build -p android --profile preview
```
The build takes about 10 to 20 minutes. When it finishes, the terminal and expo.dev show a link and a QR code.
Open it on an Android phone to download and install the APK (allow "Install unknown apps" when asked).

### 4. First launch
Open UMe → **Profile** → check that the server address is `https://api.yourdomain.com` → enter the access key →
**Save and test**. It should say "Connected ✓".

### Notes
- **Use HTTPS.** Android release builds block plain `http://` addresses, so an `http://IP:8000` server won't connect.
  The Caddy setup in Part 1 gives you HTTPS.
- **Expo Go is not enough** once the native UMe Camera is included (`react-native-vision-camera`). Use the APK above,
  or a development build (`--profile development`) while coding.
- **Play Store:** build with `--profile production` (it makes an `.aab`), then `npx eas-cli@latest submit -p android`.
- **iOS:** `npx eas-cli@latest build -p ios --profile preview` needs an Apple Developer account ($99/year).

---

## Appendix: deploy with Docker instead

If you later prefer Docker, `deploy/docker-compose.prod.yml` runs PostgreSQL, the API and Caddy (automatic HTTPS):
```bash
curl -fsSL https://get.docker.com | sudo sh
git clone https://github.com/Application-Saab/Hora-UMe.git && cd Hora-UMe
cp deploy/.env.example deploy/.env && nano deploy/.env    # domain, database password, API key
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build
```
