import html
import os
import socket
import sys

import segno

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv


def get_lan_ip():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(base_dir, ".env"), override=False)

    port = os.environ.get("PORT") or "3000"
    site_url = (os.environ.get("SITE_URL") or "").strip().rstrip("/")
    if not site_url:
        site_url = f"http://{get_lan_ip()}:{port}"

    target_url = f"{site_url}/floors"
    qr = segno.make(target_url)
    svg_data_uri = qr.svg_data_uri(scale=8, dark="#123B4A", light="#FFFFFF")

    poster_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>QR Poster — Campus Water Access</title>
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/css/theme.css">
  <style>
    .poster-sheet {{
      max-width: 640px;
      margin: 24px auto;
      background: #FFFFFF;
      border: 2px solid #123B4A;
      border-radius: 14px;
      padding: 32px;
      text-align: center;
    }}
    .poster-qr {{
      width: 260px;
      height: 260px;
      margin: 20px auto;
      display: block;
    }}
    .poster-url {{
      font-family: monospace;
      font-size: 14px;
      word-break: break-all;
      color: #123B4A;
    }}
  </style>
</head>
<body>
  <main class="container">
    <section class="poster-sheet">
      <h1>Bucket empty? Scan to check status or report in 5 seconds</h1>
      <p class="muted">JU School of Engineering and Technology — All Floors</p>
      <img class="poster-qr" src="{svg_data_uri}" alt="QR code to open AquaTrack Floor Map">
      <p class="poster-url">{html.escape(target_url)}</p>
      <p class="small muted">Information only. IPS academic project, FET, Jain (Deemed-to-be University).</p>
    </section>
  </main>
</body>
</html>
"""
    out_path = os.path.join(base_dir, "public", "poster.html")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(poster_html)
    print(f"Generated {out_path} -> {target_url}")


if __name__ == "__main__":
    main()
