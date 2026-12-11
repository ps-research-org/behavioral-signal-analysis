"""Read-only, password-protected video review catalog for hosted deployments."""

from __future__ import annotations

import base64
import hmac
import json
import os
from functools import lru_cache
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..algorithms.behavioral_deviation import CONFIG
from .web_assets import FRONTEND_ASSETS, serve_frontend
from .session_review import fixture_directory, post_review, route_review
from ..analysis.dashboard_data import DATA_ROOT, PROCESSED_SUBJECTS_DIR, load_dashboard_data
from .signal_dashboard import _DashboardHandler


def catalog() -> dict[str, Path]:
    """Discover the latest completed analysis per video inside the configured data root."""
    result: dict[str, Path] = {}
    root = PROCESSED_SUBJECTS_DIR.resolve()
    for path in root.rglob('frame_signals.parquet'):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        parts = path.relative_to(root).parts
        if len(parts)!=6 or parts[1]!='videos' or parts[3]!='expression_signals':
            continue
        if not (path.parent/'candidate_events.parquet').is_file():
            continue
        key=sha256('/'.join(parts[:3]).encode()).hexdigest()[:24]
        old=result.get(key)
        if old is None or path.stat().st_mtime>old.stat().st_mtime:
            result[key]=path
    return result


EXPERIMENT_PATH = "/experiments/" + CONFIG["id"]


def catalog_data(entries):
    videos = []
    for key, path in entries.items():
        subject, _, video, *_ = path.relative_to(PROCESSED_SUBJECTS_DIR.resolve()).parts
        videos.append({
            "id": key,
            "subject": subject.replace("-", " ").title(),
            "title": video.rsplit("--", 1)[0].replace("-", " "),
        })
    return sorted(videos, key=lambda item: (item["subject"], item["title"], item["id"]))


@lru_cache(maxsize=3)
def load_review(path: Path, modified: int) -> tuple[bytes,Path]:
    payload,video=load_dashboard_data(path)
    return json.dumps(payload,separators=(',',':')).encode('utf-8'),video


class HostedHandler(_DashboardHandler):
    def _authorize(self, *, head=False) -> bool:
        password=os.environ.get('BSA_DASHBOARD_PASSWORD')
        if not password:
            self.reply(503, b"Set BSA_DASHBOARD_PASSWORD to enable review access.",
                       "text/plain", head=head)
            return False
        username=os.environ.get('BSA_DASHBOARD_USERNAME','research')
        try:
            supplied=self.headers.get('Authorization','')
            scheme,token=supplied.split(' ',1)
            authorized=scheme.lower()=='basic' and hmac.compare_digest(base64.b64decode(token,validate=True),f'{username}:{password}'.encode())
        except (ValueError,TypeError): authorized=False
        if authorized: return True
        self.send_response(401)
        self.send_header('WWW-Authenticate','Basic realm="Behavioral Signal Review", charset="UTF-8"')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length','0')
        self.end_headers()
        return False

    def do_GET(self) -> None: self._route()
    def do_HEAD(self) -> None: self._route(head=True)

    def do_POST(self) -> None:
        if self._authorize():
            post_review(self, urlparse(self.path).path)

    def _route(self, *, head=False) -> None:
        parsed=urlparse(self.path); route=parsed.path
        if route=='/health':
            self.reply(200,b'{"status":"ok"}','application/json',head=head); return
        if not self._authorize(head=head): return
        if route_review(self, route, head=head):
            return
        if route=='/favicon.ico':
            self.reply(204,b'','image/x-icon',head=head); return
        if route in FRONTEND_ASSETS:
            serve_frontend(self, FRONTEND_ASSETS[route], head=head)
            return
        if route in {"/", "/videos", "/review", "/experiments", EXPERIMENT_PATH}:
            serve_frontend(self, "index.html", head=head)
            return
        if route == "/api/catalog":
            self.reply(200, json.dumps(catalog_data(catalog())).encode(),
                       "application/json", head=head)
            return
        if route == "/api/experiments":
            metadata = {key: CONFIG[key] for key in (
                "id", "title", "status", "version", "initiated", "sessions",
                "questions_per_category", "minimum_features", "threshold",
            )}
            metadata["synthetic_review"] = fixture_directory() is not None
            self.reply(200, json.dumps(metadata).encode(), "application/json", head=head)
            return
        key = parse_qs(parsed.query).get("analysis", [""])[0]
        path = catalog().get(key) if key and route in {"/api/data", "/video"} else None
        if path is None:
            self.reply(404, b"Analysis not found", "text/plain; charset=utf-8", head=head)
            return
        try:
            payload,self.video_path=load_review(path,path.stat().st_mtime_ns)
        except (OSError,ValueError,KeyError):
            self.reply(503,b'Analysis or source video unavailable. Check volume files.','text/plain; charset=utf-8',head=head); return
        if route=='/api/data': self.reply(200,payload,'application/json; charset=utf-8',head=head)
        else: self._send_video(include_body=not head)


def main() -> None:
    port=int(os.environ.get('PORT','8080'))
    host=os.environ.get('BSA_LISTEN_HOST','0.0.0.0')
    print(f'Hosted dashboard listening on {host}:{port}; data directory {DATA_ROOT}',flush=True)
    with ThreadingHTTPServer((host,port),HostedHandler) as server:
        server.serve_forever()


if __name__=='__main__': main()
