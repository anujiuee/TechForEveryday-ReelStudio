"""Public HTTPS retrieval pinned at every hop; bounded validated redirects, no proxies/auth."""
import http.client,ipaddress,socket,ssl,urllib.parse,urllib.request

class PublicRedirect(Exception):
    def __init__(self,url):self.url=url

def fetch(url,limit=1500000,_visited=(),trace=None):
    if url in _visited or len(_visited)>=5:raise ValueError('Source redirect loop or limit exceeded')
    u=urllib.parse.urlparse(url)
    if u.scheme!='https' or u.username or u.password or not u.hostname or u.port not in [None,443]:raise ValueError('Public HTTPS sources on443 only')
    addresses={x[4][0] for x in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):raise ValueError('Private source addresses forbidden')
    if trace is not None:trace.append(url)
    approved=sorted(addresses,key=lambda x:(':' in x,x))[:3]
    class Connection(http.client.HTTPSConnection):
        def connect(self):
            if self.host.lower()!=u.hostname.lower():raise ValueError('Unexpected source connection host')
            last=None
            for address in approved:
                try:
                    raw=socket.create_connection((address,443),timeout=10)
                    if raw.getpeername()[0] not in addresses:
                        raw.close();raise ValueError('Source peer differs from validated public address')
                    self.sock=self._context.wrap_socket(raw,server_hostname=u.hostname);return
                except OSError as e:last=e
            raise last or OSError('Source unavailable')
    class Handler(urllib.request.HTTPSHandler):
        def https_open(self,req):return self.do_open(Connection,req,context=ssl.create_default_context())
    class RejectRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,request,fp,code,msg,headers,newurl):raise PublicRedirect(urllib.parse.urljoin(url,newurl))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),Handler(),RejectRedirect())
    try:
        with opener.open(urllib.request.Request(url,headers={'User-Agent':'ReelStudio/1.0 evidence retrieval'}),timeout=25) as response:
            data=response.read(limit+1)
            if len(data)>limit:raise ValueError('Source exceeds bounded retrieval size; use a focused primary endpoint')
            return data
    except PublicRedirect as redirect:
        return fetch(redirect.url,limit,_visited+(url,),trace)
