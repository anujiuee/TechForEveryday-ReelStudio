"""Bounded subprocess transport so keepalive bytes cannot extend a model deadline."""
import json,subprocess,sys
from pathlib import Path
class RouterHTTPFailure(Exception):
 def __init__(self,info):self.info=info;super().__init__('Router HTTP '+str(info['status']))
def request(payload,config_path,timeout,worker=None):
 worker=worker or Path(__file__).with_name('http_worker.py')
 process=subprocess.Popen([sys.executable,str(worker),str(config_path),str(timeout)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
 try:output,_=process.communicate(json.dumps(payload,ensure_ascii=False).encode(),timeout=timeout)
 except subprocess.TimeoutExpired:
  process.kill();process.communicate();raise TimeoutError('Model wall deadline exceeded; request cancelled') from None
 if process.returncode:raise RuntimeError('Private router transport exited unsuccessfully')
 result=json.loads(output)
 if 'http_error' in result:raise RouterHTTPFailure(result['http_error'])
 if 'failure_type' in result:
  if result['failure_type'] in ['TimeoutError','URLError']:raise TimeoutError('Router transport timeout/unavailable')
  raise RuntimeError('Router transport failed: '+result['failure_type'])
 return result['result']
