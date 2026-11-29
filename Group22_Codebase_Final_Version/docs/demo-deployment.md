# Running the demo for groupmates

The app is a single Streamlit process plus a stdio MCP subprocess. It needs Python 3.12, the `.venv`, a SQLite file, and a chat model: local Ollama or an OpenAI-compatible endpoint. Configure models through environment variables or **Developer portal → Models**, according to `MODEL_CONFIG_SOURCE`; see the README.

## Before you choose an option

- **There is no real authentication.** Sign-in is username-only, and the Developer portal is open to anyone who reaches the URL. That is fine for a private demo and unacceptable on the public internet without a gate — see the security checklist.
- **Demo data only.** Use a separate database so the demo never touches other records:

  ```powershell
  $env:SUPPORT_DB = "C:\demo\contoso-demo.db"
  .\run-demo.ps1 -Port 8501
  ```

- **Model choice.** Configure the selected chat provider for the host. Dense and hybrid retrieval separately require the configured embedding service; a local Ollama endpoint must be reachable from the host running the app.

## Option A — Same room or same network (simplest)

Run the app on all interfaces and share your LAN address:

```powershell
.\run-demo.ps1
```

It prints `http://127.0.0.1:8501` and one or more `http://<your-ip>:8501` addresses. Groupmates on the same Wi-Fi open the network address.

Allow the port once (elevated PowerShell):

```powershell
New-NetFirewallRule -DisplayName "Contoso demo 8501" -Direction Inbound -LocalPort 8501 -Protocol TCP -Action Allow
```

## Option B — Cloudflare Tunnel (remote, recommended)

No router changes, HTTPS, and you can put an identity gate in front of it.

Quick tunnel (temporary URL, anyone with the link can open it):

```powershell
winget install --id Cloudflare.cloudflared
cloudflared tunnel --url http://127.0.0.1:8501
```

For a demo you can share safely, use a named tunnel with **Cloudflare Access**:

1. Add your domain to Cloudflare and create a tunnel: `cloudflared tunnel create contoso-demo`.
2. Route it: `cloudflared tunnel route dns contoso-demo demo.your-domain.com`.
3. Run it: `cloudflared tunnel run contoso-demo`.
4. In **Cloudflare Zero Trust → Access → Applications**, add a self-hosted app for `demo.your-domain.com` with an **email one-time-PIN** policy listing your group's addresses.

Only those addresses can reach the app; everything else is blocked before Streamlit sees it.

## Option C — ngrok

```powershell
ngrok http 8501 --basic-auth "demo:choose-a-password"
```

Basic auth is enough to keep casual visitors out during a short demo. Free tunnels show an interstitial page.

## Option D — Streamlit Community Cloud

Works if the repository can be shared and the app uses a **cloud model**:

1. Push the project to GitHub (do not commit `.env`).
2. On <https://share.streamlit.io>, create an app pointing at `app.py`.
3. Add `LANGSMITH_*` and model keys as Streamlit **secrets**, and set `OBSERVABILITY_PROVIDER`.
4. Configure the chat provider using the selected configuration mode. Do not assume a local Ollama embedding service is available on Community Cloud.
5. Expect an ephemeral filesystem: `data/support.db` resets on redeploy/restart. Seed demo content on first run or mount an external database.

## Option E — Small VM (most control)

```bash
git clone <your-repo> && cd <repo>
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export SUPPORT_DB=/srv/contoso/demo.db
streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
```

Put Caddy or nginx in front for TLS, expose only 443, and use the VM's firewall. Configure the chat and embedding providers for services reachable from the VM.

## Security checklist

- [ ] The URL is protected by Cloudflare Access, ngrok basic auth, or a private Tailscale network — not left open.
- [ ] `SUPPORT_DB` points at a demo database; no real staff data, tickets, or screenshots.
- [ ] `.env` is not committed and API keys are rotated or removed after the demo.
- [ ] LangSmith tracing is intentional; traces include prompts, answers, and images.
- [ ] The demo window is short, and you stop the tunnel and the app afterwards.
- [ ] Groupmates know the sign-in is a simulation: any username can be typed, so use demo names.

## Known limits for a shared demo

- SQLite is single-writer. A handful of simultaneous viewers is fine; heavy parallel use is not.
- Chat history is per browser session and is lost when the tab closes.
- The live status fragment refreshes every five seconds per viewer.
- `--server.address 0.0.0.0` overrides the localhost default in `.streamlit/config.toml`; use `run-demo.ps1` rather than editing the config so local runs stay on localhost.
