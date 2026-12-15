# Deploying UMe

This repository holds two separate parts:

| Folder | What it is | Where it runs |
|---|---|---|
| `backend/` | The UMe API (Python/FastAPI) that analyses, picks and edits photos | A Linux server (cloud VM) |
| `mobile/` | The UMe app (React Native/Expo) | Android/iOS phones |

Deploy the API first, then build the app pointing at it.

---

## Part 1: Deploy the API on a server

### 1. Get a server and a domain
- A Linux VM with **4 vCPU, 8 GB RAM, 80+ GB disk**, Ubuntu 24.04. For example AWS Lightsail / EC2,
  DigitalOcean, Hetzner or Azure. Photos are stored on the server's disk; plan about 10 GB per 1,000 photos.
- A domain or subdomain for the API, for example `api.yourdomain.com`.
- In your DNS settings, add an **A record**: `api.yourdomain.com → <server's public IP>`.
- In the server's firewall / security group, allow inbound ports **22, 80 and 443** only.

### 2. Install Docker on the server
```bash
ssh ubuntu@<server-ip>
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker
```

### 3. Get the code
```bash
git clone https://github.com/Application-Saab/Hora-UMe.git
cd Hora-UMe
```

### 4. Configure
```bash
cp deploy/.env.example deploy/.env
nano deploy/.env
```
Set:
- `UME_DOMAIN`: your API domain, e.g. `api.yourdomain.com`
- `POSTGRES_PASSWORD`: a long random password (`openssl rand -hex 24` makes one)
- `UME_API_KEY`: another long random value. The app must send this key, so keep it; you'll need it in Part 2.

### 5. Start it
```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build
```
The first build takes about 5 minutes. Caddy gets an HTTPS certificate automatically.

### 6. Check it
```bash
curl https://api.yourdomain.com/health                        # {"ok":true}
curl -H "Authorization: Bearer <UME_API_KEY>" https://api.yourdomain.com/styles
```
API documentation: `https://api.yourdomain.com/docs` (needs the key for the calls themselves).

### Day-to-day
```bash
# update to the latest code
git pull && docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build
# logs
docker compose -f deploy/docker-compose.prod.yml logs -f api
# backup database and photos
docker compose -f deploy/docker-compose.prod.yml exec db pg_dump -U ume ume > ume-$(date +%F).sql
docker run --rm -v deploy_photos:/data -v $PWD:/b alpine tar czf /b/photos-$(date +%F).tgz /data
```

---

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
