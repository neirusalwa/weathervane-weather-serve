# weather-serve — Dockerized Open-Meteo → MSN weather API replacement

Serves `https://api.msn.com/weather/*` from **Open-Meteo** in the exact response
schema the built-in Windows weather widget expects (see `research/WEATHER_API.md`),
so the taskbar/board weather renders our data with its own icons. No proxy on the
Windows client needed — just DNS (hosts) + trust.

## Deploy on the ZimaOS (Docker) host

```sh
cd weather-serve
./gen-certs.sh                 # creates certs/ca.crt + certs/server.crt (for api.msn.com)
docker compose up -d --build   # listens on :443
```

## Point Windows clients at it

1. Install the CA on each client (admin PowerShell):
   ```powershell
   Import-Certificate -FilePath C:\path\to\certs\ca.crt -CertStoreLocation Cert:\LocalMachine\Root
   ```
2. Add to `C:\Windows\System32\drivers\etc\hosts`:
   ```
   <zimaos-host-ip>  api.msn.com www.api.msn.com ppe-api.msn.com
   ```
3. Open the Widgets board / taskbar weather — it now shows Open-Meteo data.

## Endpoints

- `GET /weather/overview?lat=..&lon=..` → `{responses:[{weather:[...]}], units}` (MSN overview shape)
- `GET /weather/locations/search?q=..` → MSN location-search shape (via Open-Meteo geocoding)
- `GET /healthz` → `{"ok":true}`

WMO condition codes are mapped to MSN skycodes + Fluent icon names in `server.py`
(`WMO_TO_MSN`), which is what makes the built-in icons work.
