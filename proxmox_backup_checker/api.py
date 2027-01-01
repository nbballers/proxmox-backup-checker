"""Fixed-route read-only REST transport: HTTPS only, bounded response, no redirects."""
import http.client,json,re,ssl
from urllib.parse import urlsplit,urlencode
from .core import ident
MAX_BODY=8*1024*1024
TOKEN=re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9._-]+![A-Za-z0-9._-]+=[A-Za-z0-9._~-]+\Z')
class ApiError(Exception): pass
def unique_pairs(items):
    result={}
    for k,v in items:
        if k in result:raise ValueError('duplicate key')
        result[k]=v
    return result
def parse_json(raw):
    return json.loads(raw,object_pairs_hook=unique_pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
class Client:
    def __init__(self,base,token,ca_file=None,timeout=10):
        try:
            u=urlsplit(base);self.port=u.port or 443
            if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment or any(x.isspace() for x in base):raise ValueError()
            if not isinstance(token,str) or not TOKEN.fullmatch(token):raise ValueError()
            if type(timeout) is not int or not 1<=timeout<=60:raise ValueError()
        except (ValueError,TypeError,AttributeError):raise ValueError('invalid HTTPS origin or API token format') from None
        self.host=u.hostname; self._token=token;self.timeout=timeout
        try:
            # create_default_context also honors SSLKEYLOGFILE. Do not enable key logging.
            self.context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            if ca_file is None:self.context.load_default_certs(ssl.Purpose.SERVER_AUTH)
            else:self.context.load_verify_locations(cafile=ca_file)
        except (OSError,ValueError,ssl.SSLError):raise ApiError('CA_ERROR') from None
    def _get(self,route,query):
        con=http.client.HTTPSConnection(self.host,self.port,timeout=self.timeout,context=self.context)
        try:
            con.request('GET','/api2/json'+route+'?'+urlencode(query),headers={'Authorization':'PVEAPIToken='+self._token,'Accept':'application/json','Connection':'close'})
            r=con.getresponse()
            if 300<=r.status<400:raise ApiError('REDIRECT_DENIED')
            if r.status!=200:raise ApiError('HTTP_'+str(r.status))
            expected_length=r.length
            raw=r.read(MAX_BODY+1)
            if len(raw)>MAX_BODY:raise ApiError('RESPONSE_TOO_LARGE')
            # A bounded HTTPResponse.read may return short data without raising IncompleteRead.
            if expected_length is not None and len(raw)!=expected_length:raise ApiError('TRANSPORT_ERROR')
            try: val=parse_json(raw)
            except (ValueError,UnicodeError,RecursionError):raise ApiError('INVALID_JSON') from None
            if not isinstance(val,dict) or not isinstance(val.get('data'),list):raise ApiError('INVALID_ENVELOPE')
            return val['data']
        except ssl.SSLError:raise ApiError('TLS_ERROR') from None
        except (OSError,http.client.HTTPException,ValueError):raise ApiError('TRANSPORT_ERROR') from None
        finally:con.close()
    def inventory(self):return self._get('/cluster/resources',{'type':'vm'})
    def storage(self,node,storage):
        if not ident(node) or not ident(storage):raise ValueError('invalid route component')
        return self._get('/nodes/'+node+'/storage/'+storage+'/content',{'content':'backup'})
    def tasks(self,node):
        if not ident(node):raise ValueError('invalid route component')
        output=[];seen=set()
        # UPID is a Proxmox task identity, not a cursor. Repeated pages are incomplete evidence.
        pattern=re.compile(rf'UPID:{re.escape(node)}:[0-9A-Fa-f]+:[0-9A-Fa-f]+:[0-9A-Fa-f]+:vzdump:[0-9]*:[^:\s]+:\Z')
        for i in range(10):
            page=self._get('/nodes/'+node+'/tasks',{'typefilter':'vzdump','source':'archive','start':i*100,'limit':100})
            if len(page)>100:raise ApiError('INVALID_PAGINATION')
            for entry in page:
                upid=entry.get('upid') if isinstance(entry,dict) else None
                if not isinstance(upid,str) or not pattern.fullmatch(upid) or upid in seen:raise ApiError('INVALID_PAGINATION')
                seen.add(upid)
            output.extend(page)
            if len(page)<100:return output
        raise ApiError('TASK_HISTORY_TRUNCATED')
def collect(c,client):
    out={'inventory':None,'storage':{},'tasks':{},'issues':[]}; blocked=False
    def safe(fetch):
        nonlocal blocked
        if blocked:return None
        try:return fetch()
        except ApiError as e:
            out['issues'].append(str(e))
            if str(e) in {'HTTP_429','TLS_ERROR','HTTP_401','HTTP_403','REDIRECT_DENIED','CA_ERROR'}:blocked=True
            return None
    out['inventory']=safe(client.inventory)
    for s in c['storages']:
        out['storage'][s['node']+'/'+s['storage']]=safe(lambda:client.storage(s['node'],s['storage']))
    for n in c['nodes']:out['tasks'][n]=safe(lambda:client.tasks(n))
    return out

