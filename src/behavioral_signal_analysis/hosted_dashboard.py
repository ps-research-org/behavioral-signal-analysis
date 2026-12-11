"""Read-only, password-protected video review catalog for hosted deployments."""

from __future__ import annotations

import base64
import hmac
import json
import os
from functools import lru_cache
from hashlib import sha256
from html import escape
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .research_pages import EXPERIMENT_LIST, EXPERIMENT_PATH, OVERVIEW, PILOT
from .session_review import REVIEW_PATH, fixture_directory, post_review, route_review
from .signal_dashboard import (
    DATA_ROOT, PAGE, PROCESSED_SUBJECTS_DIR, _DashboardHandler, load_dashboard_data,
)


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


def catalog_page(entries: dict[str, Path]) -> str:
    groups: dict[str,list[str]]={}
    for key,path in entries.items():
        subject,_,video,*_=path.relative_to(PROCESSED_SUBJECTS_DIR.resolve()).parts
        groups.setdefault(subject,[]).append(f'<li><a href="/review?analysis={key}">{escape(video.rsplit("--",1)[0].replace("-"," "))}</a></li>')
    content=''.join(f'<section><h2>{escape(subject.replace("-"," ").title())}</h2><ul>{"".join(sorted(links))}</ul></section>' for subject,links in sorted(groups.items()))
    if not content:
        content='<section><h2>No research videos available yet</h2><p>The service is running. Mount a persistent data volume, then add the source videos and their processed analysis folders. Refresh this page when the data is ready.</p></section>'
    return simple_page('<h2>Video Analysis</h2>' + content)


def simple_page(content: str) -> str:
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Behavioral Signal Review</title><style>body{margin:0;background:#101217;color:#f3f5f9;'
            'font:16px/1.5 system-ui}main{max-width:780px;margin:48px auto;padding:0 20px}'
            'h1{font-size:26px}section{background:#191d25;border:1px solid #2b303a;border-radius:12px;'
            'padding:18px 22px;margin:16px 0}h2{font-size:18px;margin-top:0}a{color:#87d7ca}'
            'li{margin:12px 0}</style><main><h1>Behavioral Signal Review</h1>'
            '<nav aria-label="Main navigation"><a href="/">Overview</a> · '
            '<a href="/videos">Video Analysis</a> · '
            '<a href="/experiments">Research Experiments</a></nav>'+content+'</main></html>')


@lru_cache(maxsize=3)
def load_review(path: Path, modified: int) -> tuple[bytes,Path]:
    payload,video=load_dashboard_data(path)
    return json.dumps(payload,separators=(',',':')).encode('utf-8'),video


class HostedHandler(_DashboardHandler):
    def _reply(self, status: int, body: bytes, content_type: str, *, head=False) -> None:
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','private, no-store')
        self.end_headers()
        if not head:
            try: self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError): pass

    def _authorize(self, *, head=False) -> bool:
        password=os.environ.get('BSA_DASHBOARD_PASSWORD')
        if not password:
            self._reply(503,simple_page('<section><h2>Set up access</h2><p>Set the BSA_DASHBOARD_PASSWORD service variable to enable review access.</p></section>').encode(), 'text/html; charset=utf-8',head=head)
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
            self._reply(200,b'{"status":"ok"}','application/json',head=head); return
        if not self._authorize(head=head): return
        if route_review(self, route, head=head):
            return
        if route=='/favicon.ico':
            self._reply(204,b'','image/x-icon',head=head); return
        research_pages = {'/': OVERVIEW, '/experiments': EXPERIMENT_LIST, EXPERIMENT_PATH: PILOT}
        if route in research_pages:
            content = research_pages[route]
            if route == EXPERIMENT_PATH and fixture_directory() is not None:
                content += f'<section><a href="{REVIEW_PATH}">Open synthetic session review</a></section>'
            page = simple_page(content)
            self._reply(200, page.encode(), 'text/html; charset=utf-8', head=head)
            return
        entries=catalog()
        if route=='/videos':
            self._reply(200,catalog_page(entries).encode(),'text/html; charset=utf-8',head=head); return
        key=parse_qs(parsed.query).get('analysis',[''])[0]
        path=entries.get(key)
        if path is None or route not in ('/review','/api/data','/video'):
            self._reply(404,b'Analysis not found','text/plain; charset=utf-8',head=head); return
        if route=='/review':
            page=PAGE.replace('src="/video"',f'src="/video?analysis={key}"').replace("fetch('/api/data')",f"fetch('/api/data?analysis={key}')")
            page=page.replace('<h1>Behavioral Signal Review</h1>','<h1>Behavioral Signal Review</h1><a href="/videos" style="color:var(--accent)">← Video library</a>')
            self._reply(200,page.encode(),'text/html; charset=utf-8',head=head); return
        try:
            payload,self.video_path=load_review(path,path.stat().st_mtime_ns)
        except (OSError,ValueError,KeyError):
            self._reply(503,b'Analysis or source video unavailable. Check volume files.','text/plain; charset=utf-8',head=head); return
        if route=='/api/data': self._reply(200,payload,'application/json; charset=utf-8',head=head)
        else: self._send_video(include_body=not head)


def main() -> None:
    port=int(os.environ.get('PORT','8080'))
    host=os.environ.get('BSA_LISTEN_HOST','0.0.0.0')
    print(f'Hosted dashboard listening on {host}:{port}; data directory {DATA_ROOT}',flush=True)
    with ThreadingHTTPServer((host,port),HostedHandler) as server:
        server.serve_forever()


if __name__=='__main__': main()
