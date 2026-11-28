"""Official OAuth/token setup; credentials never enter project packages or stdout."""
import argparse
import json
import time
import secrets
import urllib.parse
from pathlib import Path
import requests
from common import CONFIG, STATE, config, read, save, database

class ConnectionRequired(RuntimeError):
    pass

def requeue_connected(platform):
    with database() as db:
        db.execute("UPDATE uploads SET state='pending',attempts=0,next_try=0 WHERE platform=? AND state IN ('needs_connection','awaiting_connection')",(platform,))

SCOPES = ['https://www.googleapis.com/auth/youtube.upload',
          'https://www.googleapis.com/auth/youtube.force-ssl']

def google_token():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    path = CONFIG/'youtube-token.json'
    credentials = Credentials.from_authorized_user_file(path)
    if credentials.expired:
        try:
            credentials.refresh(Request())
        except Exception:
            raise ConnectionRequired('YouTube account authorization needs reconnection') from None
        save(path, json.loads(credentials.to_json()))
    if not credentials.valid:
        raise ConnectionRequired('YouTube account authorization is required')
    return credentials.token

def instagram_token():
    path = CONFIG/'instagram-token.json'
    token = read(path)
    if config()['instagram'].get('login_mode')=='unified':
        if token.get('expires_at') and token['expires_at']<=time.time():
            raise ConnectionRequired('Instagram account needs reconnection')
        return token['access_token']
    if token.get('expires_at', 0) < time.time()+14*86400:
        response = requests.get('https://graph.instagram.com/refresh_access_token',
            params={'grant_type':'ig_refresh_token','access_token':token['access_token']}, timeout=30)
        if not response.ok:
            raise ConnectionRequired('Instagram authorization expired or could not refresh')
        data = response.json()
        token.update(access_token=data['access_token'], expires_at=time.time()+data['expires_in'])
        save(path, token)
    return token['access_token']

def verify_youtube(token):
    response = requests.get('https://www.googleapis.com/youtube/v3/channels',
        params={'part':'id,snippet','mine':'true'}, headers={'Authorization':'Bearer '+token}, timeout=30)
    if not response.ok:
        if response.status_code==401:
            raise ConnectionRequired('YouTube account authorization needs reconnection')
        raise RuntimeError('YouTube channel verification failed: HTTP '+str(response.status_code))
    channels = response.json().get('items', [])
    expected = config()['youtube']['channel_id']
    channel = next((c for c in channels if c['id']==expected), None)
    if not channel:
        raise RuntimeError('Authorized Google identity is not the configured YouTube channel')
    return {'channel_id':expected, 'title':channel['snippet']['title']}

def verify_instagram(token):
    version = config()['instagram']['graph_version']
    if config()['instagram'].get('login_mode')=='unified':
        response=requests.get('https://graph.facebook.com/'+version+'/me/assigned_instagram_accounts',
            params={'fields':'id,username','limit':100},headers={'Authorization':'Bearer '+token},timeout=30)
        if not response.ok:
            raise ConnectionRequired('Instagram account authorization could not be verified')
        match=next((x for x in response.json().get('data',[]) if x.get('username','').lower()==config()['instagram']['username'].lower()),None)
        if not match:
            raise ConnectionRequired('Configured Instagram account was not shared with this app')
        return {'user_id':match['id'],'username':match['username']}
    response = requests.get('https://graph.instagram.com/'+version+'/me',
        params={'fields':'user_id,username'}, headers={'Authorization':'Bearer '+token}, timeout=30)
    if not response.ok:
        raise RuntimeError('Instagram identity verification failed: HTTP '+str(response.status_code))
    data = response.json()
    if data.get('username','').lower()!=config()['instagram']['username'].lower():
        raise RuntimeError('Instagram token belongs to a different account')
    return data

def youtube_connect():
    from google_auth_oauthlib.flow import InstalledAppFlow
    client=read(CONFIG/'youtube-client.json').get('installed',{})
    secret=client.get('client_secret','')
    if len(secret)<20 or '*' in secret or 'redacted' in secret.lower():
        raise RuntimeError('Google OAuth credential is masked or incomplete; import the downloaded client JSON')
    flow = InstalledAppFlow.from_client_secrets_file(CONFIG/'youtube-client.json', SCOPES,
        autogenerate_code_verifier=True)
    flow.redirect_uri='http://127.0.0.1:8876/'
    url,state=flow.authorization_url(access_type='offline',prompt='select_account consent')
    save(STATE/'youtube-auth-pending.json',{'state':state,'code_verifier':flow.code_verifier,
        'redirect_uri':flow.redirect_uri,'expires_at':time.time()+3600})
    save(STATE/'youtube-authorization.json',{'url':url,'expires_at':time.time()+3600})
    print('YouTube consent prepared. The persistent publisher service will receive the callback.')

def finish_youtube_authorization(code, pending):
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow=InstalledAppFlow.from_client_secrets_file(CONFIG/'youtube-client.json',SCOPES,
        code_verifier=pending['code_verifier'],state=pending['state'])
    flow.redirect_uri=pending['redirect_uri']
    flow.fetch_token(code=code)
    credentials=flow.credentials
    identity = verify_youtube(credentials.token)
    if not credentials.refresh_token:
        raise RuntimeError('No offline token was granted; persistent uploads are not connected')
    save(CONFIG/'youtube-token.json', json.loads(credentials.to_json()))
    save(STATE/'youtube-connection.json', {**identity,'verified_at':time.time()})
    requeue_connected('youtube')
    return {'connected':'youtube', **identity}

def instagram_connect(path):
    source = read(Path(path))
    if source.get('client_secret'):
        response = requests.get('https://graph.instagram.com/access_token', params={
            'grant_type':'ig_exchange_token','client_secret':source['client_secret'],
            'access_token':source['access_token']}, timeout=30)
        if not response.ok:
            raise RuntimeError('Could not exchange Instagram token: HTTP '+str(response.status_code))
        source = response.json()
    if source.get('expires_in',0) < 86400:
        raise RuntimeError('A long-lived Instagram token is required')
    identity = verify_instagram(source['access_token'])
    save(CONFIG/'instagram-token.json', {'access_token':source['access_token'],
        'expires_at':time.time()+source['expires_in'], 'user_id':identity['user_id']})
    save(STATE/'instagram-connection.json', {**identity,'verified_at':time.time()})
    requeue_connected('instagram')
    print(json.dumps({'connected':'instagram', 'username':identity['username']}))

def meta_connect():
    client=read(CONFIG/'meta-client.json')
    tunnel=read(STATE/'tunnel.json')
    redirect=tunnel['url']+'/oauth/meta/callback'
    if redirect!=client['redirect_uri']:
        raise RuntimeError('Meta redirect URL changed; update the app configuration before connecting')
    nonce=secrets.token_urlsafe(32)
    pending=STATE/'meta-auth-pending.json'
    save(pending,{'state':nonce,'redirect_uri':redirect,'expires_at':time.time()+3600})
    url='https://www.facebook.com/dialog/oauth?'+urllib.parse.urlencode({
        'client_id':client['client_id'],'config_id':client['config_id'],'redirect_uri':redirect,
        'response_type':'code','state':nonce,'display':'popup'})
    save(STATE/'meta-authorization.json',{'url':url,'expires_at':time.time()+3600})
    print('Instagram consent prepared. The persistent publisher service will receive the callback.')

def finish_meta_authorization(code,pending):
    client=read(CONFIG/'meta-client.json')
    response=requests.get('https://graph.facebook.com/'+config()['instagram']['graph_version']+'/oauth/access_token',params={
        'client_id':client['client_id'],'client_secret':client['client_secret'],
        'redirect_uri':pending['redirect_uri'],'code':code},timeout=30)
    if not response.ok:
        raise RuntimeError('Meta token exchange failed: HTTP '+str(response.status_code))
    data=response.json()
    identity=verify_instagram(data['access_token'])
    business=requests.get('https://graph.facebook.com/'+config()['instagram']['graph_version']+'/me',
        params={'fields':'client_business_id'},headers={'Authorization':'Bearer '+data['access_token']},timeout=30)
    if not business.ok:
        raise RuntimeError('Meta business identity could not be verified')
    save(CONFIG/'instagram-token.json',{'access_token':data['access_token'],
        'expires_at':time.time()+data['expires_in'] if data.get('expires_in') else None,
        'user_id':identity['user_id'],'business_id':business.json()['client_business_id'],
        'config_id':client['config_id'],'login_mode':'unified'})
    save(STATE/'instagram-connection.json',{**identity,'verified_at':time.time()})
    requeue_connected('instagram')
    return {'connected':'instagram','username':identity['username']}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('platform', choices=['youtube','instagram','meta'])
    parser.add_argument('--token-file')
    args=parser.parse_args()
    try:
        if args.platform=='youtube':
            youtube_connect()
        elif args.platform=='meta':
            meta_connect()
        elif args.token_file:
            instagram_connect(args.token_file)
        else:
            raise ValueError('Use --token-file with an owner-only file; do not paste a token into commands')
    except Exception as exc:
        # Provider exceptions can contain credential-bearing URLs; expose only our own safe errors.
        print(json.dumps({'connected':False,'error':str(exc) if isinstance(exc,(RuntimeError,FileNotFoundError,ValueError)) else type(exc).__name__}))
        raise SystemExit(1)
