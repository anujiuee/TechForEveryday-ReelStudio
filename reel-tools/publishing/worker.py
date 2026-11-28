"""Event-driven release queue; no social writes without complete matching QA."""
import argparse
import fcntl
import json
import time
from pathlib import Path
from common import ROOT, STATE, CONFIG, config, database, enqueue, read, save, validate_release
from platforms import youtube, instagram, Pending, Uncertain, ConnectionRequired
from staging import start_server, stage, public_base
from oauth_server import start_google_callback

def scan():
    for request in (ROOT/'reels').glob('*/publish-request.json'):
        project=request.parent
        if not (project/'release-qa.json').is_file():
            continue
        try:
            enqueue(project)
        except (ValueError,KeyError,FileNotFoundError,StopIteration) as exc:
            save(project/'publishing-status.json',{'state':'awaiting_release_qa','reason':str(exc)})

def tick():
    cfg=config()
    if not cfg.get('enabled'):
        return
    scan()
    with database() as db:
        rows=db.execute("SELECT * FROM uploads WHERE state IN ('pending','uploading','processing','retry','awaiting_connection') AND next_try<=? ORDER BY id",(time.time(),)).fetchall()
    for row in rows:
        project=Path(row['project'])
        detail=json.loads(row['detail'])
        def checkpoint(value,state='uploading'):
            with database() as db:
                db.execute('UPDATE uploads SET detail=?,state=?,updated=? WHERE id=?',
                    (json.dumps(value),state,time.time(),row['id']))
        try:
            token_path=CONFIG/(row['platform']+'-token.json')
            if not token_path.exists():
                checkpoint({**detail,'message':'Official account authorization is still required'},'awaiting_connection')
                with database() as db:
                    db.execute('UPDATE uploads SET next_try=? WHERE id=?',(time.time()+60,row['id']))
                continue
            request,fingerprint=validate_release(project,cfg)
            if fingerprint!=row['master_sha']:
                raise Uncertain('Master changed after enqueue; previous publication state must be reconciled')
            if row['platform']=='youtube':
                youtube(project,request,detail,checkpoint)
            else:
                instagram(project,request,detail,checkpoint,stage)
        except ConnectionRequired as exc:
            checkpoint({**detail,'message':str(exc)},'needs_connection')
        except Pending as exc:
            checkpoint({**detail,'message':str(exc)},'processing')
            with database() as db:
                db.execute('UPDATE uploads SET next_try=? WHERE id=?',(time.time()+60,row['id']))
        except Uncertain as exc:
            checkpoint({**detail,'message':str(exc)},'needs_reconciliation')
        except Exception as exc:
            attempt=row['attempts']+1
            # Exceptions from HTTP libraries may include tokens and URLs; retain only their type.
            message=str(exc) if type(exc) in [RuntimeError,ValueError,FileNotFoundError] else type(exc).__name__
            checkpoint({**detail,'message':message},'retry' if attempt<5 else 'blocked')
            with database() as db:
                db.execute('UPDATE uploads SET attempts=?,next_try=? WHERE id=?',
                    (attempt,time.time()+min(3600,60*2**attempt),row['id']))
        finally:
            with database() as db:
                current=db.execute('SELECT platform,state,detail FROM uploads WHERE project=?',(str(project),)).fetchall()
            # Public project receipts deliberately omit resumable/session/asset bearer URLs.
            reports={x['platform']:{k:v for k,v in json.loads(x['detail']).items()
                if k not in ['session_uri','publish_in_flight']}|{'state':x['state']} for x in current}
            save(project/'publishing-status.json',reports)

def status():
    with database() as db:
        rows=db.execute('SELECT platform,state,COUNT(*) count FROM uploads GROUP BY platform,state').fetchall()
    return {'enabled':config()['enabled'],'instagram_account':config()['instagram']['username'],
        'youtube_channel':config()['youtube']['channel_id'],
        'connections':{p:(CONFIG/(p+'-token.json')).exists() for p in ['youtube','instagram']},
        'queue':[dict(r) for r in rows]}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--status',action='store_true')
    parser.add_argument('--setup-tunnel',action='store_true')
    args=parser.parse_args()
    if args.status:
        print(json.dumps(status(),indent=2))
    else:
        STATE.mkdir(parents=True,exist_ok=True);STATE.chmod(0o700)
        lock=(STATE/'worker.lock').open('a')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        server=start_server()
        oauth_server=start_google_callback()
        try:
            if args.setup_tunnel:
                public_base()
            while True:
                tick()
                if args.once:break
                time.sleep(15)
        finally:
            server.shutdown()
            oauth_server.shutdown()
