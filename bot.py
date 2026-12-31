"""Postet "2027 is x % over." mit Fortschrittsbalken auf X."""
import base64, hashlib, hmac, json, os, secrets, sys, time, uuid
import urllib.error, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw

YEAR = 2027
TZ = ZoneInfo("Europe/Berlin")  # wann das Jahr beginnt und endet
STATE = Path("last_percent.txt")


def percent_at(now):
    """Volle Prozent des Jahres (0-100), None vor Jahresbeginn."""
    start = datetime(YEAR, 1, 1, tzinfo=TZ).timestamp()
    end = datetime(YEAR + 1, 1, 1, tzinfo=TZ).timestamp()
    t = now.timestamp()
    if t < start:
        return None
    return min(100, int((t - start) * 100 // (end - start)))


def draw_image(percent, path):
    """Weiße Fläche, dünner Rahmen, grüner Balken, Rest schwarz."""
    img = Image.new("RGB", (1270, 240), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((20, 22, 1249, 217), outline="#4b5563", width=3)
    x0, y0, x1, y1 = 50, 55, 1219, 184
    d.rectangle((x0, y0, x1, y1), fill="black")
    if percent:
        fill_end = x0 + round((x1 - x0 + 1) * percent / 100) - 1
        d.rectangle((x0, y0, fill_end, y1), fill="#00ff00")
    img.save(path)


def quote(s):
    return urllib.parse.quote(str(s), safe="-._~")


def signature(method, url, params, consumer_secret, token_secret):
    pairs = "&".join(f"{k}={v}" for k, v in sorted((quote(k), quote(v)) for k, v in params.items()))
    base = "&".join([method, quote(url), quote(pairs)])
    key = f"{quote(consumer_secret)}&{quote(token_secret)}".encode()
    return base64.b64encode(hmac.new(key, base.encode(), hashlib.sha1).digest()).decode()


def request(method, url, body=None, content_type=None):
    """Signierter Aufruf der X API (OAuth 1.0a)."""
    oauth = {
        "oauth_consumer_key": os.environ["X_API_KEY"],
        "oauth_token": os.environ["X_ACCESS_TOKEN"],
        "oauth_nonce": secrets.token_hex(16),
        "oauth_timestamp": str(int(time.time())),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_version": "1.0",
    }
    oauth["oauth_signature"] = signature(
        method, url, oauth, os.environ["X_API_SECRET"], os.environ["X_ACCESS_SECRET"])
    headers = {"Authorization": "OAuth " + ", ".join(f'{k}="{quote(v)}"' for k, v in oauth.items())}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.load(res)


def upload(path):
    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="media_category"\r\n\r\ntweet_image\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="media"; filename="p.png"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    res = request("POST", "https://api.x.com/2/media/upload", body,
                  f"multipart/form-data; boundary={boundary}")
    return res["data"]["id"]


def post(text, media_id):
    body = json.dumps({"text": text, "media": {"media_ids": [media_id]}}).encode()
    request("POST", "https://api.x.com/2/tweets", body, "application/json")


def main():
    if os.environ.get("CHECK") == "true":  # Zugangsdaten testen, ohne zu posten
        print("Angemeldet als @" + request("GET", "https://api.x.com/2/users/me")["data"]["username"])
        return
    percent = percent_at(datetime.now(TZ))
    last = int(STATE.read_text()) if STATE.exists() else -1
    if percent is None or percent <= last:
        print("Nichts zu posten.")
        return
    text = f"{YEAR} is {percent} % over."
    draw_image(percent, "progress.png")
    try:
        post(text, upload("progress.png"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        # X lehnt doppelte Texte ab: dann ist dieser Stand schon online
        if not (e.code == 403 and "duplicate" in detail.lower()):
            sys.exit(f"Fehler {e.code}: {detail}")
    STATE.write_text(str(percent))
    print("Gepostet:", text)


if __name__ == "__main__":
    main()
