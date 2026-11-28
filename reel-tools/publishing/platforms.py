"""Official publishing APIs with persisted upload sessions and per-platform receipts."""
import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse
import requests
from auth import google_token, instagram_token, verify_youtube, verify_instagram, ConnectionRequired
from common import CONFIG, config, read, sha, save

class Pending(RuntimeError):
    pass

class Uncertain(RuntimeError):
    pass

def checked(response):
    if not response.ok:
        try:
            token_expired=response.json().get('error',{}).get('code')==190
        except (ValueError,AttributeError):
            token_expired=False
        if response.status_code==401 or token_expired:
            raise ConnectionRequired('Platform authorization needs reconnection')
        # Never include provider bodies or URLs: they may echo tokens/session IDs.
        raise RuntimeError('Publishing API returned HTTP '+str(response.status_code))
    return response.json()

def resolve_playlist(headers, route):
    base='https://www.googleapis.com/youtube/v3/playlists'
    data=checked(requests.get(base,headers=headers,params={'part':'snippet','id':route['id']},timeout=30))
    if data.get('items') and data['items'][0]['snippet']['title']==route['name']:
        return route['id']
    found=[]
    page=None
    for _ in range(10):
        params={'part':'snippet','mine':'true','maxResults':50}
        if page: params['pageToken']=page
        data=checked(requests.get(base,headers=headers,params=params,timeout=30))
        found += [x['id'] for x in data.get('items',[]) if x['snippet']['title']==route['name']]
        page=data.get('nextPageToken')
        if not page: break
    if len(found)!=1:
        raise RuntimeError('Configured playlist is missing or ambiguous; no new playlist was created')
    return found[0]

def youtube(project, request, detail, checkpoint):
    cfg=config()['youtube']
    token=google_token()
    verify_youtube(token)
    headers={'Authorization':'Bearer '+token}
    base='https://www.googleapis.com/youtube/v3'
    if not detail.get('playlist_id'):
        detail['playlist_id']=resolve_playlist(headers,cfg['playlists'][request['content_type']])
        checkpoint(detail)
    master=project/'video_master.mp4'
    total=master.stat().st_size
    copy=(project/'youtube_title_description.txt').read_text().strip()
    title,_,description=copy.partition('\n')
    if not detail.get('video_id'):
        if not detail.get('session_uri'):
            metadata={'snippet':{'title':title,'description':description.strip(),'categoryId':'28',
                'defaultLanguage':'en','defaultAudioLanguage':'en'},
                'status':{'privacyStatus':'private','selfDeclaredMadeForKids':request['made_for_kids'],
                'containsSyntheticMedia':request['contains_synthetic_media']}}
            response=requests.post('https://www.googleapis.com/upload/youtube/v3/videos',
                params={'uploadType':'resumable','part':'snippet,status'},headers={**headers,
                'X-Upload-Content-Length':str(total),'X-Upload-Content-Type':'video/mp4'},json=metadata,timeout=45)
            if not response.ok:
                checked(response)
            uri=response.headers.get('Location','')
            parsed=urlparse(uri)
            if parsed.scheme!='https' or parsed.hostname!='www.googleapis.com' or not parsed.path.startswith('/upload/'):
                raise RuntimeError('Provider returned an unexpected upload-session URL')
            detail['session_uri']=uri
            checkpoint(detail)
        # Status query recovers a completion response lost after the final PUT.
        response=requests.put(detail['session_uri'],headers={**headers,'Content-Range':f'bytes */{total}'},data=b'',timeout=45,allow_redirects=False)
        if response.status_code in [200,201]:
            detail['video_id']=checked(response)['id']
            checkpoint(detail)
        elif response.status_code==404:
            raise Uncertain('YouTube upload session expired; reconcile the channel before starting another upload')
        elif response.status_code==308:
            offset=uploaded_offset(response.headers)
            with master.open('rb') as source:
                source.seek(offset)
                while offset<total:
                    chunk=source.read(8*1024*1024)
                    end=offset+len(chunk)-1
                    response=requests.put(detail['session_uri'],headers={**headers,'Content-Type':'video/mp4',
                        'Content-Range':f'bytes {offset}-{end}/{total}'},data=chunk,timeout=120,allow_redirects=False)
                    if response.status_code in [200,201]:
                        detail['video_id']=checked(response)['id']
                        checkpoint(detail)
                        break
                    if response.status_code!=308:
                        checked(response)
                        raise RuntimeError('Unexpected resumable upload response')
                    acknowledged=uploaded_offset(response.headers)
                    if acknowledged!=end+1:
                        raise Pending('YouTube acknowledged a different offset; next run will query its session')
                    offset=acknowledged
                    detail['uploaded_bytes']=offset
                    checkpoint(detail)
        else:
            checked(response)
            raise RuntimeError('Unexpected upload-status response')
    video_id=detail['video_id']
    data=checked(requests.get(base+'/videos',headers=headers,params={'part':'snippet,status,processingDetails','id':video_id},timeout=30))
    if len(data.get('items',[]))!=1 or data['items'][0]['snippet']['channelId']!=cfg['channel_id']:
        raise RuntimeError('Uploaded video channel could not be verified')
    video=data['items'][0]
    processing=video.get('processingDetails',{}).get('processingStatus')
    if processing in ['failed','terminated'] or video['status'].get('uploadStatus') in ['failed','rejected']:
        raise RuntimeError('YouTube rejected or failed to process this video')
    if processing!='succeeded':
        raise Pending('YouTube is processing the private upload')
    params={'part':'id','playlistId':detail['playlist_id'],'videoId':video_id}
    membership=checked(requests.get(base+'/playlistItems',headers=headers,params=params,timeout=30))
    if not membership.get('items'):
        checked(requests.post(base+'/playlistItems',headers=headers,params={'part':'snippet'},json={
            'snippet':{'playlistId':detail['playlist_id'],'resourceId':{'kind':'youtube#video','videoId':video_id}}},timeout=30))
        membership=checked(requests.get(base+'/playlistItems',headers=headers,params=params,timeout=30))
        if not membership.get('items'):
            raise Pending('Playlist membership is not yet visible')
    # A reviewed cover must be accepted AFTER processing and BEFORE public visibility.
    cover_hash=sha(project/'thumbnail.jpg')
    acceptance=project/'evidence/controller-tools/youtube-cover-acceptance.json'
    if detail.get('reviewed_cover_sha256')!=cover_hash:
        accepted=checked(requests.post('https://www.googleapis.com/upload/youtube/v3/thumbnails/set',
            params={'videoId':video_id,'uploadType':'media'},headers={**headers,'Content-Type':'image/jpeg'},
            data=(project/'thumbnail.jpg').read_bytes(),timeout=60))
        save(acceptance,{'at':time.time(),'video_id':video_id,'cover_sha256':cover_hash,
            'processing_status_before_submission':processing,'visibility_before_submission':video['status']['privacyStatus'],
            'accepted':True,'response':accepted,'actual_player_grid':'unassessed'})
        detail.update(reviewed_cover_sha256=cover_hash,reviewed_cover_accepted=True)
        checkpoint(detail)
    if video['status']['privacyStatus']!=cfg['visibility']:
        checked(requests.put(base+'/videos',headers=headers,params={'part':'status'},json={'id':video_id,
            'status':{'privacyStatus':cfg['visibility'],'selfDeclaredMadeForKids':request['made_for_kids'],
            'containsSyntheticMedia':request['contains_synthetic_media']}},timeout=30))
        verified=checked(requests.get(base+'/videos',headers=headers,params={'part':'status','id':video_id},timeout=30))
        if verified.get('items',[{}])[0].get('status',{}).get('privacyStatus')!=cfg['visibility']:
            raise Pending('YouTube visibility update is not yet verified')
    detail.update(url='https://www.youtube.com/watch?v='+video_id,processing='succeeded',
        playlist_verified=True,visibility=cfg['visibility'],cover_method='Reviewed JPEG accepted by official thumbnail API; actual player/grid checks separate',
        playback_review='unverified',state='published_unverified')
    checkpoint(detail,'published_unverified')
    return detail

def uploaded_offset(headers):
    value=headers.get('Range')
    if value is None:return 0
    match=re.fullmatch(r'bytes=0-([0-9]+)',value.strip())
    if not match:raise Uncertain('Unrecognized resumable upload acknowledgement; query the existing session')
    return int(match.group(1))+1

def instagram(project, request, detail, checkpoint, stage):
    cfg=config()['instagram']
    token=instagram_token()
    identity=verify_instagram(token)
    host='graph.facebook.com' if cfg.get('login_mode')=='unified' else 'graph.instagram.com'
    base='https://'+host+'/'+cfg['graph_version']
    headers={'Authorization':'Bearer '+token}
    if detail.get('media_id'):
        result=checked(requests.get(base+'/'+detail['media_id'],headers=headers,params={'fields':'id,permalink,media_type'},timeout=30))
        detail.update(url=result['permalink'],state='published_unverified',playback_review='unverified')
        checkpoint(detail,'published_unverified')
        return detail
    if not detail.get('container_id'):
        urls=stage(project)
        result=checked(requests.post(base+'/'+str(identity['user_id'])+'/media',headers=headers,data={
            'media_type':'REELS','video_url':urls['video'],'cover_url':urls['cover'],
            'caption':(project/'instagram_caption.txt').read_text().strip(),'share_to_feed':'true'},timeout=60))
        detail.update(container_id=result['id'],container_created_at=time.time(),cover_method='API cover_url from reviewed thumbnail.jpg')
        checkpoint(detail)
    container=checked(requests.get(base+'/'+detail['container_id'],headers=headers,params={'fields':'status_code'},timeout=30))
    status=container.get('status_code')
    if detail.get('publish_in_flight'):
        # Lost publish responses cannot be safely repeated without reconciling the media ID.
        raise Uncertain('Instagram publication response was interrupted; reconcile this container before retrying')
    if status in ['ERROR','EXPIRED']:
        raise RuntimeError('Instagram container processing failed or expired')
    if status!='FINISHED':
        raise Pending('Instagram is processing its media container')
    detail['publish_in_flight']=True
    checkpoint(detail)
    response=requests.post(base+'/'+str(identity['user_id'])+'/media_publish',headers=headers,
        data={'creation_id':detail['container_id']},timeout=60)
    if not response.ok:
        if response.status_code>=500:
            raise Uncertain('Instagram returned a server error during publication; reconcile before retrying')
        # A definite rejected API response is safe to distinguish from a lost response.
        detail['publish_in_flight']=False
        checkpoint(detail)
        checked(response)
    detail['media_id']=response.json()['id']
    detail['publish_in_flight']=False
    checkpoint(detail)
    return instagram(project,request,detail,checkpoint,stage)
