"""Serve the built React entry point and its fixed set of assets."""

from pathlib import Path

DIST = Path(__file__).resolve().parents[1] / "review_assets"
FRONTEND_ASSETS = {"/assets/app.js": "app.js", "/assets/app.css": "app.css"}
MEDIA_TYPES = {"index.html": "text/html", "app.js": "text/javascript", "app.css": "text/css"}


def serve_frontend(handler, name, *, head=False):
    try:
        body = (DIST / name).read_bytes()
    except OSError:
        handler.reply(503, b"Build the frontend with npm ci and npm run build.",
                      "text/plain", head=head)
        return
    handler.reply(200, body, f"{MEDIA_TYPES[name]}; charset=utf-8", head=head)
