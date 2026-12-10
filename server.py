#!/usr/bin/env python3
"""Weathervane weather-serve: drop-in replacement for the MSN weather data API.

Serves https://api.msn.com/weather/* from Open-Meteo (open data, no API key),
reshaped into the schema the Windows Widgets weather card expects, so the
built-in widget renders our data with its own icons.

Designed to run in Docker on a LAN host (e.g. ZimaOS); Windows clients point
api.msn.com at it via hosts + a locally trusted CA (see README.md).

Endpoints:
  GET /weather/overview?...        -> MSN overview shape {responses:[{weather:[...]}], units}
  GET /weather/locations/search?q= -> MSN location-search shape
  GET /healthz                     -> "ok"
"""
import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_GEO = "https://geocoding-api.open-meteo.com/v1/search"

CACHE_TTL = 600  # seconds
_cache = {}

# WMO weather code -> MSN skycode (int) + Fluent icon glyph name used by the board.
WMO_TO_MSN = {
    0:  (32, "Sunny"), 1: (32, "Sunny"), 2: (30, "PartlyCloudyDay"), 3: (28, "Cloudy"),
    45: (16, "Fog"), 48: (16, "Fog"),
    51: (39, "RainShowersDay"), 53: (39, "RainShowersDay"), 55: (41, "Rain"),
    56: (46, "RainSnow"), 57: (46, "RainSnow"),
    61: (39, "RainShowersDay"), 63: (40, "Rain"), 65: (41, "Rain"),
    66: (46, "RainSnow"), 67: (46, "RainSnow"),
    71: (42, "Snow"), 73: (43, "Snow"), 75: (45, "BlowingSnow"), 77: (42, "Snow"),
    80: (39, "RainShowersDay"), 81: (40, "Rain"), 82: (41, "Rain"),
    85: (44, "SnowShowerDay"), 86: (45, "BlowingSnow"),
    95: (47, "Thunderstorms"), 96: (47, "Thunderstorms"), 99: (47, "Thunderstorms"),
}


def http_get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "weathervane-serve/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def cached(key, fn):
    now = time.time()
    if key in _cache and now - _cache[key][0] < CACHE_TTL:
        return _cache[key][1]
    val = fn()
    _cache[key] = (now, val)
    return val


def fetch_open_meteo(lat, lon):
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m,pressure_msl,visibility",
        "hourly": "temperature_2m,weather_code,precipitation_probability,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,wind_speed_10m_max,uv_index_max",
        "forecast_days": 7, "timezone": "auto",
    })
    return http_get_json(f"{OPEN_METEO}?{q}")


def msn_weather_payload(lat, lon, location_name):
    d = cached(f"wx:{lat:.3f},{lon:.3f}", lambda: fetch_open_meteo(lat, lon))
    cur = d.get("current", {})
    daily = d.get("daily", {})
    hourly = d.get("hourly", {})

    code = int(cur.get("weather_code", 0))
    sky, icon_name = WMO_TO_MSN.get(code, (32, "Sunny"))

    days = []
    for i in range(min(7, len(daily.get("time", [])))):
        dc = int(daily["weather_code"][i])
        dsky, dicon = WMO_TO_MSN.get(dc, (32, "Sunny"))
        days.append({
            "day": daily["time"][i],
            "high": daily["temperature_2m_max"][i],
            "low": daily["temperature_2m_min"][i],
            "icon": dsky, "skycode": dsky, "pvdrIcon": dicon,
            "precip": daily.get("precipitation_probability_max", [0] * 7)[i],
            "sunrise": daily.get("sunrise", [""] * 7)[i],
            "sunset": daily.get("sunset", [""] * 7)[i],
            "windSpd": daily.get("wind_speed_10m_max", [0] * 7)[i],
            "uv": daily.get("uv_index_max", [0] * 7)[i],
        })

    hours = []
    times = hourly.get("time", [])[:24]
    for i, t in enumerate(times):
        hc = int(hourly["weather_code"][i])
        hsky, hicon = WMO_TO_MSN.get(hc, (32, "Sunny"))
        hours.append({
            "time": t, "temp": hourly["temperature_2m"][i],
            "icon": hsky, "skycode": hsky, "pvdrIcon": hicon,
            "precip": hourly.get("precipitation_probability", [0] * len(times))[i],
        })

    weather = {
        "location": {
            "DisplayName": location_name, "Latitude": lat, "Longitude": lon,
            "Name": location_name,
        },
        "currentContent": {
            "temperature": cur.get("temperature_2m"), "unit": "C",
            "icon": sky, "skycode": sky, "pvdrIcon": icon_name,
            "humidity": cur.get("relative_humidity_2m"),
            "windSpd": cur.get("wind_speed_10m"), "windDir": cur.get("wind_direction_10m"),
            "pressure": cur.get("pressure_msl"), "visibility": cur.get("visibility"),
            "observedTime": cur.get("time"),
        },
        "forecast": {"days": days, "hourly": hours, "unit": "C"},
        "profile": {"home": {"Latitude": lat, "Longitude": lon, "DisplayName": location_name}},
    }
    # MSN overview envelope
    return {"responses": [{"weather": [weather], "source": "Open-Meteo"}], "units": {"temperature": "C"}}


def msn_locations(query):
    q = urllib.parse.urlencode({"name": query, "count": 5, "language": "en", "format": "json"})
    try:
        d = http_get_json(f"{OPEN_METEO_GEO}?{q}")
    except Exception:
        return {"locations": []}
    out = []
    for r in d.get("results", []):
        out.append({
            "DisplayName": f"{r.get('name')}, {r.get('admin1') or r.get('country')}",
            "Latitude": r["latitude"], "Longitude": r["longitude"],
            "Name": r.get("name"), "Country": r.get("country"),
        })
    return {"locations": out}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path == "/healthz":
                return self._json({"ok": True})
            if u.path == "/weather/locations/search":
                return self._json(msn_locations(q.get("q", [""])[0]))
            if u.path in ("/weather/overview", "/weather/forecast", "/weather"):
                lat = float(q.get("lat", ["47.6062"])[0])
                lon = float(q.get("lon", ["-122.3321"])[0])
                name = q.get("locationName", [f"{lat:.2f},{lon:.2f}"])[0]
                return self._json(msn_weather_payload(lat, lon, name))
            return self._json({"error": "not found", "path": u.path}, 404)
        except Exception as e:
            return self._json({"error": str(e)}, 500)


def main():
    port = int(os.environ.get("PORT", "443"))
    cert = os.environ.get("TLS_CERT", "/certs/server.crt")
    key = os.environ.get("TLS_KEY", "/certs/server.key")
    if not (os.path.exists(cert) and os.path.exists(key)):
        raise SystemExit(f"TLS cert/key missing ({cert}, {key}) — run ./gen-certs.sh first")
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    print(f"weathervane weather-serve listening on :{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
