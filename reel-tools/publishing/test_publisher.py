"""Behavior checks for publication guards and ambiguous network recovery. No real uploads."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import requests
import common
import platforms
import staging
import oauth_server
import auth

class Response:
    def __init__(self,data=None,status=200,headers=None):
        self.data=data or {};self.status_code=status;self.headers=headers or {};self.ok=status<400
    def json(self):return self.data

class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.project=self.base/'reels'/'new'
        self.project.mkdir(parents=True)
        self.cfg={'enabled':True,'authorized_from':100,'youtube':{'channel_id':'channel','visibility':'public',
            'playlists':{'ai_update':{'id':'playlist','name':'AI News'}}},'instagram':{'username':'example_channel','graph_version':'v27.0'}}
        self.patches=[patch.object(common,'ROOT',self.base),patch.object(common,'STATE',self.base/'state'),
            patch.object(common,'config',return_value=self.cfg),patch.object(platforms,'config',return_value=self.cfg)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def release(self):
        request={'publish':True,'preview':False,'created_at':200,'content_type':'ai_update',
            'made_for_kids':False,'contains_synthetic_media':True}
        common.save(self.project/'publish-request.json',request)
        for name in common.REQUIRED:
            (self.project/name).write_text('Title\nReviewed content')
        (self.project/'evidence.txt').write_text('Actual QA evidence fixture')
        receipt={'approved':True,'score':9.2,'category_scores':{'visual':9.1,'audio':9.2},
            'checks':dict.fromkeys(common.GATES,True),'evidence':dict.fromkeys(common.GATES,'evidence.txt'),
            'sha256':{n:common.sha(self.project/n) for n in common.REQUIRED+['publish-request.json']}}
        common.save(self.project/'release-qa.json',receipt)
        return request
    def test_changed_caption_invalidates_release(self):
        self.release()
        common.validate_release(self.project,self.cfg,probe=False)
        (self.project/'instagram_caption.txt').write_text('Edited after QA')
        with self.assertRaisesRegex(ValueError,'instagram_caption'):
            common.validate_release(self.project,self.cfg,probe=False)
    def test_preview_cannot_enter_queue(self):
        self.release()
        data=common.read(self.project/'publish-request.json');data['preview']=True
        common.save(self.project/'publish-request.json',data)
        with self.assertRaisesRegex(ValueError,'preview'):
            common.validate_release(self.project,self.cfg,probe=False)
    def test_old_release_is_excluded(self):
        self.release()
        data=common.read(self.project/'publish-request.json');data['created_at']=99
        common.save(self.project/'publish-request.json',data)
        with self.assertRaisesRegex(ValueError,'Older reels'):
            common.validate_release(self.project,self.cfg,probe=False)
    def test_enqueue_is_idempotent_for_each_account(self):
        self.release()
        with patch.object(common,'validate_release',return_value=({},'fingerprint')):
            common.enqueue(self.project);common.enqueue(self.project)
        with common.database() as db:
            rows=db.execute('SELECT platform FROM uploads').fetchall()
        self.assertEqual(sorted(r['platform'] for r in rows),['instagram','youtube'])
    def test_lost_instagram_publish_response_is_not_repeated(self):
        request=self.release();detail={'container_id':'container','publish_in_flight':True}
        with patch.object(platforms,'instagram_token',return_value='token'),patch.object(platforms,'verify_instagram',return_value={'user_id':'ig'}),patch.object(platforms.requests,'get',return_value=Response({'status_code':'PUBLISHED'})),patch.object(platforms.requests,'post',return_value=Response({'items':[{}]})) as post:
            with self.assertRaises(platforms.Uncertain):
                platforms.instagram(self.project,request,detail,lambda *a:None,lambda p:{})
            post.assert_not_called()
    def test_instagram_server_error_retains_ambiguous_flag(self):
        request=self.release();detail={'container_id':'container'}
        with patch.object(platforms,'instagram_token',return_value='token'),patch.object(platforms,'verify_instagram',return_value={'user_id':'ig'}),patch.object(platforms.requests,'get',return_value=Response({'status_code':'FINISHED'})),patch.object(platforms.requests,'post',return_value=Response(status=503)):
            with self.assertRaises(platforms.Uncertain):
                platforms.instagram(self.project,request,detail,lambda *a:None,lambda p:{})
        self.assertTrue(detail['publish_in_flight'])
    def test_youtube_completed_session_recovers_without_new_upload(self):
        request=self.release();detail={'session_uri':'https://www.googleapis.com/upload/session','playlist_id':'playlist'}
        video={'id':'video','snippet':{'channelId':'channel'},'status':{'privacyStatus':'public'},'processingDetails':{'processingStatus':'succeeded'}}
        responses=[Response({'items':[video]}),Response({'items':[{'id':'membership'}]})]
        with patch.object(platforms,'google_token',return_value='token'),patch.object(platforms,'verify_youtube'),patch.object(platforms.requests,'put',return_value=Response({'id':'video'})) as put,patch.object(platforms.requests,'get',side_effect=responses),patch.object(platforms.requests,'post',return_value=Response({'items':[{}]})) as post:
            result=platforms.youtube(self.project,request,detail,lambda *a:None)
            self.assertEqual(post.call_count,1)
            self.assertIn('/thumbnails/set',post.call_args.args[0])
            self.assertEqual(put.call_count,1)
            self.assertEqual(result['video_id'],'video')
            self.assertTrue(result['playlist_verified'])
    def test_missing_resumable_range_means_zero_not_a_crash(self):
        self.assertEqual(platforms.uploaded_offset({}),0)
        self.assertEqual(platforms.uploaded_offset({'Range':'bytes=0-99'}),100)
        with self.assertRaises(platforms.Uncertain):platforms.uploaded_offset({'Range':'malformed'})
    def test_reviewed_cover_precedes_public_visibility(self):
        request=self.release();detail={'video_id':'video','playlist_id':'playlist'}
        video={'snippet':{'channelId':'channel'},'status':{'privacyStatus':'private'},'processingDetails':{'processingStatus':'succeeded'}}
        calls=[]
        def post(url,**kwargs):
            calls.append('cover');self.assertIn('/thumbnails/set',url);return Response({'items':[{}]})
        def put(url,**kwargs):
            calls.append('public');self.assertTrue((self.project/'evidence/controller-tools/youtube-cover-acceptance.json').is_file());return Response()
        with patch.object(platforms,'google_token',return_value='token'),patch.object(platforms,'verify_youtube'),patch.object(platforms.requests,'post',side_effect=post),patch.object(platforms.requests,'put',side_effect=put),patch.object(platforms.requests,'get',side_effect=[Response({'items':[video]}),Response({'items':[{'id':'member'}]}),Response({'items':[{'status':{'privacyStatus':'public'}}]})]):
            result=platforms.youtube(self.project,request,detail,lambda *a:None)
        self.assertEqual(calls,['cover','public']);self.assertTrue(result['reviewed_cover_accepted'])
    def test_failed_cover_keeps_new_video_private(self):
        request=self.release();detail={'video_id':'video','playlist_id':'playlist'}
        video={'snippet':{'channelId':'channel'},'status':{'privacyStatus':'private'},'processingDetails':{'processingStatus':'succeeded'}}
        with patch.object(platforms,'google_token',return_value='token'),patch.object(platforms,'verify_youtube'),patch.object(platforms.requests,'post',return_value=Response(status=503)),patch.object(platforms.requests,'put') as put,patch.object(platforms.requests,'get',side_effect=[Response({'items':[video]}),Response({'items':[{'id':'member'}]})]):
            with self.assertRaises(Exception):platforms.youtube(self.project,request,detail,lambda *a:None)
            put.assert_not_called()
    def test_asset_server_has_no_directory_or_arbitrary_file_access(self):
        server=staging.start_server(0)
        try:
            base='http://127.0.0.1:'+str(server.server_port)
            self.assertEqual(requests.get(base+'/',timeout=3).status_code,404)
            self.assertEqual(requests.get(base+'/../../etc/passwd',timeout=3).status_code,404)
            media=self.project/'video_master.mp4';media.write_bytes(b'0123456789')
            token=staging.register_asset(media)
            result=requests.get(base+'/media/'+token,headers={'Range':'bytes=2-5'},timeout=3)
            self.assertEqual(result.status_code,206);self.assertEqual(result.content,b'2345')
        finally:
            server.shutdown();server.server_close()

    def test_expired_authorization_is_distinct_from_transient_failure(self):
        for response in [Response(status=401),Response({'error':{'code':190}},status=400)]:
            with self.assertRaises(platforms.ConnectionRequired):
                platforms.checked(response)

    def test_oauth_callback_rejects_wrong_state(self):
        with patch.object(staging,'STATE',self.base/'state'):
            common.save(self.base/'state/meta-auth-pending.json',{'state':'expected','expires_at':time.time()+60})
            server=staging.start_server(0)
            try:
                url='http://127.0.0.1:'+str(server.server_port)+'/oauth/meta/callback?state=wrong&code=not-a-real-code'
                self.assertEqual(requests.get(url,timeout=3).status_code,400)
                self.assertFalse((self.base/'state/meta-authorization-code.json').exists())
            finally:
                server.shutdown();server.server_close()

    def test_google_callback_survives_listener_restart(self):
        state_dir=self.base/'state'
        pending=state_dir/'youtube-auth-pending.json'
        common.save(pending,{'state':'expected','code_verifier':'private-fixture','redirect_uri':'http://127.0.0.1:8876/','expires_at':time.time()+3600})
        with patch.object(oauth_server,'STATE',state_dir),patch.object(oauth_server,'finish_youtube_authorization',return_value={'connected':'youtube'}) as finish:
            first=oauth_server.start_google_callback(0)
            first.shutdown();first.server_close()
            restarted=oauth_server.start_google_callback(0)
            try:
                result=requests.get('http://127.0.0.1:'+str(restarted.server_port)+'/?state=expected&code=fixture-code',timeout=3,allow_redirects=False)
                self.assertEqual(result.status_code,303)
                self.assertEqual(result.headers['Location'],'/connected')
                finish.assert_called_once()
                self.assertFalse(pending.exists())
                replay=requests.get('http://127.0.0.1:'+str(restarted.server_port)+'/?state=expected&code=fixture-code',timeout=3)
                self.assertEqual(replay.status_code,400)
                self.assertEqual(finish.call_count,1)
            finally:
                restarted.shutdown();restarted.server_close()

    def test_google_callback_rejects_state_before_exchanging_code(self):
        state_dir=self.base/'state'
        common.save(state_dir/'youtube-auth-pending.json',{'state':'expected','expires_at':time.time()+3600})
        with patch.object(oauth_server,'STATE',state_dir),patch.object(oauth_server,'finish_youtube_authorization') as finish:
            server=oauth_server.start_google_callback(0)
            try:
                result=requests.get('http://127.0.0.1:'+str(server.server_port)+'/?state=wrong&code=fixture-code',timeout=3)
                self.assertEqual(result.status_code,400)
                finish.assert_not_called()
            finally:
                server.shutdown();server.server_close()

    def test_masked_google_client_is_rejected_before_consent(self):
        cfg=self.base/'credentials'
        common.save(cfg/'youtube-client.json',{'installed':{'client_secret':'****masked'}})
        with patch.object(auth,'CONFIG',cfg),patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file') as create_flow:
            with self.assertRaisesRegex(RuntimeError,'masked'):
                auth.youtube_connect()
            create_flow.assert_not_called()

    def test_meta_callback_persists_and_rejects_replay(self):
        state_dir=self.base/'state'
        pending=state_dir/'meta-auth-pending.json'
        common.save(pending,{'state':'expected','redirect_uri':'https://example.invalid/oauth/meta/callback','expires_at':time.time()+3600})
        with patch.object(staging,'STATE',state_dir),patch.object(staging,'finish_meta_authorization',return_value={'connected':'instagram'}) as finish:
            first=staging.start_server(0)
            first.shutdown();first.server_close()
            restarted=staging.start_server(0)
            try:
                url='http://127.0.0.1:'+str(restarted.server_port)+'/oauth/meta/callback?state=expected&code=fixture-code'
                result=requests.get(url,timeout=3,allow_redirects=False)
                self.assertEqual(result.status_code,303)
                self.assertEqual(result.headers['Location'],'/oauth/meta/connected')
                self.assertFalse(pending.exists())
                replay=requests.get(url,timeout=3)
                self.assertEqual(replay.status_code,404)
                self.assertEqual(finish.call_count,1)
            finally:
                restarted.shutdown();restarted.server_close()

if __name__=='__main__':unittest.main()
