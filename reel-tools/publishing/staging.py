"""Serve only explicitly staged, expiring release assets; never serve a directory."""
import http.server
import mimetypes
import re
import secrets
import subprocess
import threading
import time
from urllib.parse import urlparse, parse_qs
from common import STATE, config, database, private_dir, save, sha, read
from auth import finish_meta_authorization

PORT=8790
_tunnel=None
_url=None
_oauth_lock=threading.Lock()

def init_assets():
    with database() as db:
        db.execute('CREATE TABLE IF NOT EXISTS assets(token TEXT PRIMARY KEY,path TEXT,sha TEXT,expires REAL)')

class Assets(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self,body):
        if urlparse(self.path).path=='/oauth/meta/connected':
            text=b'Instagram account connected to ReelStudio. You can close this tab.'
            self.send_response(200);self.send_header('Content-Type','text/plain')
            self.send_header('Content-Length',str(len(text)));self.send_header('Cache-Control','no-store')
            self.end_headers()
            if body:self.wfile.write(text)
            return
        if urlparse(self.path).path=='/oauth/meta/callback':
            return self.oauth_callback(body)
        token=urlparse(self.path).path.removeprefix('/media/')
        if not self.path.startswith('/media/') or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
            self.send_error(404)
            return
        with database() as db:
            asset=db.execute('SELECT * FROM assets WHERE token=? AND expires>?',(token,time.time())).fetchone()
        if not asset:
            self.send_error(404)
            return
        from pathlib import Path
        path=Path(asset['path'])
        if not path.is_file() or sha(path)!=asset['sha']:
            self.send_error(410)
            return
        size=path.stat().st_size
        start,end=0,size-1
        status=200
        requested=self.headers.get('Range')
        if requested:
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',requested)
            if not match:
                self.send_error(416)
                return
            start=int(match[1]);end=min(end,int(match[2])) if match[2] else end
            if start>end:
                self.send_error(416)
                return
            status=206
        self.send_response(status)
        self.send_header('Content-Type',mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length',str(end-start+1))
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        if status==206:
            self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if body:
            try:
                with path.open('rb') as source:
                    source.seek(start);remaining=end-start+1
                    while remaining:
                        chunk=source.read(min(65536,remaining))
                        if not chunk:break
                        self.wfile.write(chunk);remaining-=len(chunk)
            except (BrokenPipeError,ConnectionResetError):
                pass

    def oauth_callback(self,body):
        with _oauth_lock:
            return self.finish_oauth_callback(body)

    def finish_oauth_callback(self,body):
        pending=STATE/'meta-auth-pending.json'
        if not body or not pending.exists():
            self.send_error(404);return
        data=read(pending)
        query=parse_qs(urlparse(self.path).query)
        nonce=query.get('state',[''])[0]
        code=query.get('code',[''])[0]
        if data['expires_at']<time.time() or not secrets.compare_digest(nonce,data['state']) or not code:
            self.send_error(400,'Authorization did not match the pending connection');return
        try:
            finish_meta_authorization(code,data)
        except Exception as exc:
            reason=str(exc) if type(exc) is RuntimeError else type(exc).__name__
            save(STATE/'instagram-connection-error.json',{'reason':reason,'at':time.time()})
            self.send_error(400,'Instagram authorization could not be verified for the configured account');return
        pending.unlink(missing_ok=True)
        (STATE/'meta-authorization.json').unlink(missing_ok=True)
        (STATE/'instagram-connection-error.json').unlink(missing_ok=True)
        self.send_response(303);self.send_header('Location','/oauth/meta/connected')
        self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()

def start_server(port=PORT):
    init_assets()
    server=http.server.ThreadingHTTPServer(('127.0.0.1',port),Assets)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server

def public_base():
    global _tunnel,_url
    configured=config()['instagram'].get('public_base_url','').rstrip('/')
    if configured:
        if urlparse(configured).scheme!='https':
            raise RuntimeError('Instagram staging requires HTTPS')
        return configured
    if _tunnel is not None and _tunnel.poll() is None and _url:
        return _url
    private_dir(STATE)
    log=STATE/'tunnel.log'
    log.write_text('');log.chmod(0o600)
    output=log.open('a')
    _tunnel=subprocess.Popen([str(STATE/'cloudflared'),'tunnel','--no-autoupdate','--url',
        f'http://127.0.0.1:{PORT}'],stdout=output,stderr=output)
    deadline=time.monotonic()+35
    while time.monotonic()<deadline:
        match=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com',log.read_text())
        if match:
            _url=match[0]
            save(STATE/'tunnel.json',{'url':_url,'pid':_tunnel.pid,'created_at':time.time()})
            return _url
        if _tunnel.poll() is not None:break
        time.sleep(.25)
    _tunnel.terminate()
    raise RuntimeError('Temporary HTTPS media tunnel could not start')

def register_asset(path):
    token=secrets.token_urlsafe(32)
    with database() as db:
        db.execute('DELETE FROM assets WHERE expires<?',(time.time(),))
        db.execute('INSERT INTO assets VALUES(?,?,?,?)',(token,str(path.resolve()),sha(path),time.time()+24*3600))
    return token

def stage(project):
    base=public_base()
    return {'video':base+'/media/'+register_asset(project/'video_master.mp4'),
        'cover':base+'/media/'+register_asset(project/'thumbnail.jpg')}
