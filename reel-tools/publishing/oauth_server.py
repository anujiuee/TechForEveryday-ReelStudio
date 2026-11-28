"""Persistent loopback OAuth callback, owned by the publishing service."""
import http.server
import secrets
import threading
import time
from urllib.parse import urlparse, parse_qs
from common import STATE, read, save
from auth import finish_youtube_authorization

_callback_lock=threading.Lock()

class GoogleCallback(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def message(self,status,text):
        body=text.encode()
        self.send_response(status)
        self.send_header('Content-Type','text/plain; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path=urlparse(self.path)
        if path.path=='/connected':
            return self.message(200,'YouTube account connected to ReelStudio. You can close this tab.')
        if path.path!='/' or self.headers.get('Host') not in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}']:
            return self.message(404,'Not found')
        with _callback_lock:
            pending_path=STATE/'youtube-auth-pending.json'
            if not pending_path.exists():
                return self.message(400,'This authorization has expired or was already completed. Start a fresh connection in ReelStudio.')
            pending=read(pending_path)
            query=parse_qs(path.query)
            state=query.get('state',[''])[0]
            if time.time()>pending['expires_at'] or not secrets.compare_digest(state,pending['state']):
                return self.message(400,'Authorization state did not match the pending connection.')
            code=query.get('code',[''])[0]
            if not code:
                return self.message(400,'Google authorization was not granted. No upload access was saved.')
            try:
                result=finish_youtube_authorization(code,pending)
            except Exception as exc:
                # Never echo OAuth codes, tokens, provider response bodies or URLs.
                reason=str(exc) if type(exc) is RuntimeError else type(exc).__name__
                save(STATE/'youtube-connection-error.json',{'reason':reason,'at':time.time()})
                return self.message(400,'YouTube authorization could not be verified for the configured channel. Return to ReelStudio.')
            pending_path.unlink(missing_ok=True)
            (STATE/'youtube-authorization.json').unlink(missing_ok=True)
            (STATE/'youtube-connection-error.json').unlink(missing_ok=True)
            self.send_response(303)
            self.send_header('Location','/connected')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()

def start_google_callback(port=8876):
    server=http.server.ThreadingHTTPServer(('127.0.0.1',port),GoogleCallback)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
