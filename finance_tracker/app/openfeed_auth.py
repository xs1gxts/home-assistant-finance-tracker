"""Single-user, in-memory Openfeed connection test (no ledger writes).
Provider credentials are never persisted or returned to the browser.
"""
import hashlib, hmac, json, os, re, secrets, subprocess, threading, time, uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlencode, parse_qs, quote, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError
from openfeed_setup import b64

ISSUER='https://auth.openfeed.au'
RESOURCE='https://api.openfeed.au'
SCOPE='openid offline_access openfeed-au:data:banking:read'
ASSERT_TYPE='urn:ietf:params:oauth:client-assertion-type:jwt-bearer'
class FeedError(ValueError): pass
class ApiError(FeedError):
    def __init__(self,status,code=''):
        self.status=status;self.code=code
        msg={400:'Openfeed rejected the request. Check registration or restart connection.',
             401:'Openfeed authentication expired or was rejected. Reconnect.',
             402:'Openfeed credits exhausted. Data access paused; no automatic purchase.',
             403:'Openfeed access denied. Check your consent.',
             404:'Openfeed account or endpoint unavailable.',
             429:'Openfeed rate limit reached. Wait before retrying.'}.get(status,'Openfeed is temporarily unavailable.')
        super().__init__(msg)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def run(args,data=b'',fds=()):
    try:return subprocess.run(['openssl',*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,pass_fds=fds,timeout=25,check=True).stdout
    except (OSError,subprocess.SubprocessError):raise FeedError('Local signing key operation failed. Check key unlock passphrase.') from None

def public(key):
    m=run(['rsa','-noout','-modulus'],key).decode().strip()
    if not re.fullmatch(r'Modulus=[0-9A-Fa-f]{512}',m):raise FeedError('Invalid RSA public key.')
    return {'kty':'RSA','n':b64(bytes.fromhex(m.split('=',1)[1])),'e':'AQAB'}

def compact(obj):return json.dumps(obj,separators=(',',':'),ensure_ascii=True).encode()
def jwt(key,header,claims):
    # Linux anonymous memory file: decrypted key is not written to disk.
    try:fd=os.memfd_create('finance-signing-key',os.MFD_CLOEXEC)
    except (OSError,AttributeError):raise FeedError('In-memory signing is unavailable on this system.') from None
    try:
        with os.fdopen(fd,'wb',closefd=False) as f:f.write(key)
        os.lseek(fd,0,os.SEEK_SET)
        data=(b64(compact(header))+'.'+b64(compact(claims))).encode()
        sig=run(['dgst','-sha256','-sign','/proc/self/fd/'+str(fd),'-sigopt','rsa_padding_mode:pss','-sigopt','rsa_pss_saltlen:digest','-sigopt','rsa_mgf1_md:sha256'],data,(fd,))
        return data.decode()+'.'+b64(sig)
    finally:os.close(fd)

def guid(v):
    try:
        if not isinstance(v,str) or str(uuid.UUID(v))!=v:raise ValueError
        return v
    except (ValueError,AttributeError):raise FeedError('Invalid Openfeed identifier.') from None

def callback(url,expected):
    if not isinstance(url,str) or len(url)>8000:raise FeedError('Paste the complete local callback URL.')
    u=urlsplit(url);e=urlsplit(expected)
    if (u.scheme,u.netloc,u.path)!=(e.scheme,e.netloc,e.path) or u.fragment:raise FeedError('Callback address does not match this connection.')
    q=parse_qs(u.query,keep_blank_values=True)
    if any(len(v)!=1 for v in q.values()):raise FeedError('Invalid callback parameters.')
    return {k:v[0] for k,v in q.items()}

class Transport:
    def __init__(self):self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def request(self,url,body=None,headers=None):
        u=urlsplit(url)
        if u.scheme!='https' or u.netloc not in ('auth.openfeed.au','api.openfeed.au') or u.fragment:raise FeedError('Unexpected provider endpoint.')
        h={'Accept':'application/json',**(headers or {})}
        if body is not None:h['Content-Type']='application/x-www-form-urlencoded'
        try:
            with self.opener.open(Request(url,data=urlencode(body).encode() if body is not None else None,headers=h),timeout=20) as r:
                raw=r.read(2_000_001)
                if len(raw)>2_000_000:raise FeedError('Provider response too large.')
                return json.loads(raw),r.headers
        except HTTPError as e:
            try:x=json.loads(e.read(16384));code=x.get('error','')
            except (ValueError,AttributeError):code=''
            err=ApiError(e.code,code);err.nonce=e.headers.get('DPoP-Nonce','');raise err from None
        except (URLError,TimeoutError,OSError,ValueError):raise FeedError('Openfeed network request failed or returned invalid JSON.') from None

class OpenfeedPreview:
    def __init__(self,setup,transport=None):
        self.setup=setup;self.transport=transport or Transport();self.lock=threading.RLock()
        self.current=None;self.timer=None;self.generation=0
    def clear(self,owner=None):
        with self.lock:
            if owner is not None and self.current and self.current['owner']!=owner:return
            self.current=None
            if self.timer:self.timer.cancel();self.timer=None
    def _expire(self,generation):
        with self.lock:
            if generation==self.generation:self.clear()
    def state(self,owner):
        with self.lock:
            c=self.current
            if not c or c['owner']!=owner:return {'stage':'idle'}
            return {'stage':c['stage'],'expires_in':max(0,int(c['deadline']-time.monotonic()))}
    def _get(self,owner,*stages):
        c=self.current
        if not c or c['owner']!=owner or c['deadline']<=time.monotonic():raise FeedError('Connection expired. Start again.')
        if c['stage'] not in stages:raise FeedError('Finish the current connection step first.')
        return c
    def assertion(self,c):
        now=int(time.time())
        return jwt(c['app_key'],{'alg':'PS256','typ':'JWT','kid':c['kid']},{'iss':c['client'],'sub':c['client'],'aud':ISSUER,'iat':now,'exp':now+60,'jti':str(uuid.uuid4())})
    def proof(self,c,url,method,access=None,nonce=None):
        claims={'htu':url.split('?')[0],'htm':method,'iat':int(time.time()),'jti':str(uuid.uuid4())}
        if access:claims['ath']=b64(hashlib.sha256(access.encode()).digest())
        if nonce:claims['nonce']=nonce
        return jwt(c['dpop_key'],{'alg':'PS256','typ':'dpop+jwt','jwk':c['dpop_public']},claims)
    def discover(self):
        d,_=self.transport.request(ISSUER+'/.well-known/openid-configuration')
        if not isinstance(d,dict) or d.get('issuer')!=ISSUER:raise FeedError('Openfeed issuer mismatch.')
        for k in ('pushed_authorization_request_endpoint','authorization_endpoint','token_endpoint'):
            u=urlsplit(d.get(k,''))
            if u.scheme!='https' or u.netloc!='auth.openfeed.au' or not u.path or u.query or u.fragment:raise FeedError('Unexpected authentication endpoint.')
        return d
    def post(self,c,endpoint,body):
        url=c['discovery'][endpoint]
        for i in range(2):
            fields={**body,'client_id':c['client'],'client_assertion_type':ASSERT_TYPE,'client_assertion':self.assertion(c)}
            hdr={'DPoP':self.proof(c,url,'POST',nonce=c['nonces'].get(url))}
            try:
                result,headers=self.transport.request(url,fields,hdr)
                if headers.get('DPoP-Nonce'):c['nonces'][url]=headers['DPoP-Nonce']
                return result
            except ApiError as e:
                nonce=getattr(e,'nonce','')
                if i==0 and e.code=='use_dpop_nonce' and nonce and len(nonce)<=1024:c['nonces'][url]=nonce;continue
                raise
    def start(self,owner,client,password):
        with self.lock:
            if not isinstance(client,str) or not client.startswith('app-'):raise FeedError('Enter the app-prefixed OAuth client ID.')
            app_id=guid(client[4:])
            if not isinstance(password,str) or not 16<=len(password)<=128 or any(ord(x)<32 or ord(x)==127 for x in password):raise FeedError('Enter the signing key unlock passphrase.')
            registered=self.setup.view()
            if not registered['registered_key']:raise FeedError('Generate a local registration key first.')
            self.clear()
            key=run(['pkey','-in',str(self.setup.root/'client.pem'),'-passin','stdin'],password.encode()+b'\n')
            k=registered['jwks']['keys'][0]
            if public(key)['n']!=k['n']:raise FeedError('Private signing key does not match registered public key.')
            dpop=run(['genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-pkeyopt','rsa_keygen_pubexp:65537'])
            pub=public(dpop)
            base='http://127.0.0.1:'+str(49152+secrets.randbelow(16384))
            c={'owner':owner,'client':client,'app_id':app_id,'app_key':key,'kid':k['kid'],'dpop_key':dpop,'dpop_public':pub,
               'discovery':self.discover(),'nonces':{},'redirect':base+'/openfeed-callback','consent_redirect':base+'/openfeed-consent',
               'state':secrets.token_urlsafe(32),'verifier':secrets.token_urlsafe(48),'deadline':time.monotonic()+900,'stage':'authorize'}
            thumb=b64(hashlib.sha256(json.dumps(pub,sort_keys=True,separators=(',',':')).encode()).digest())
            result=self.post(c,'pushed_authorization_request_endpoint',{'response_type':'code','redirect_uri':c['redirect'],'scope':SCOPE,'resource':RESOURCE,'code_challenge':b64(hashlib.sha256(c['verifier'].encode()).digest()),'code_challenge_method':'S256','state':c['state'],'nonce':secrets.token_urlsafe(32),'grant_management_action':'create','dpop_jkt':thumb})
            uri=result.get('request_uri') if isinstance(result,dict) else None
            if not isinstance(uri,str) or not uri.startswith('urn:ietf:params:oauth:request_uri:') or len(uri)>4096:raise FeedError('Invalid pushed authorization response.')
            self.current=c;self.generation+=1
            self.timer=threading.Timer(900,self._expire,args=(self.generation,));self.timer.daemon=True;self.timer.start()
            return {'stage':'authorize','url':c['discovery']['authorization_endpoint']+'?'+urlencode({'client_id':client,'request_uri':uri})}
    def tokens(self,c,result,require_grant=None):
        if not isinstance(result,dict) or str(result.get('token_type','')).lower()!='dpop':raise FeedError('Unexpected token type.')
        access=result.get('access_token');refresh=result.get('refresh_token',c.get('refresh'))
        if not isinstance(access,str) or not 1<=len(access)<=16000 or not isinstance(refresh,str) or not 1<=len(refresh)<=16000:raise FeedError('Openfeed did not provide offline access.')
        details=result.get('authorization_details') or []
        grant=guid(details[0]['grant_id']) if isinstance(details,list) and len(details)==1 and isinstance(details[0],dict) and details[0].get('grant_id') else None
        if require_grant and grant!=require_grant:raise FeedError('Grant mismatch. No bank data requested.')
        try:lifetime=int(result['expires_in'])
        except (KeyError,TypeError,ValueError):raise FeedError('Missing token expiry.') from None
        if not 1<=lifetime<=86400:raise FeedError('Unexpected token expiry.')
        c.update(access=access,refresh=refresh,grant=grant,token_expiry=time.monotonic()+lifetime)
    def authorize(self,owner,url):
        with self.lock:
            c=self._get(owner,'authorize')
            q=callback(url,c['redirect'])
            if q.get('iss')!=ISSUER or not hmac.compare_digest(q.get('state',''),c['state']) or not q.get('code'):raise FeedError('Callback state, issuer or code did not match. Start a new connection.')
            c['stage']='exchanging'
            try:
                result=self.post(c,'token_endpoint',{'grant_type':'authorization_code','code':q['code'],'code_verifier':c['verifier'],'redirect_uri':c['redirect'],'resource':RESOURCE})
                self.tokens(c,result);c.pop('verifier',None);c.pop('state',None)
                if c['grant']:
                    c['stage']='connected';return {'stage':'connected'}
                c['stage']='consent'
                return {'stage':'consent','url':'https://app.openfeed.au/grants/disclosure?'+urlencode({'appId':c['app_id'],'redirectUri':c['consent_redirect']})}
            except Exception:self.clear();raise
    def refresh(self,c,grant):
        result=self.post(c,'token_endpoint',{'grant_type':'refresh_token','refresh_token':c['refresh'],'resource':RESOURCE})
        self.tokens(c,result,require_grant=grant)
    def consent(self,owner,url):
        with self.lock:
            c=self._get(owner,'consent')
            q=callback(url,c['consent_redirect'])
            if q.get('consented')!='true':self.clear();raise FeedError('You did not grant banking access.')
            grant=guid(q.get('grantId'))
            try:self.refresh(c,grant);c['stage']='connected';return {'stage':'connected'}
            except Exception:self.clear();raise
    def read(self,c,url):
        if c['deadline']<=time.monotonic():self.clear();raise FeedError('Connection expired. Start again.')
        if c['token_expiry']<time.monotonic()+30:self.refresh(c,c['grant'])
        for i in range(2):
            try:
                r,h=self.transport.request(url,headers={'Authorization':'DPoP '+c['access'],'DPoP':self.proof(c,url,'GET',c['access'],c['nonces'].get(url.split('?')[0]))})
                if h.get('DPoP-Nonce'):c['nonces'][url.split('?')[0]]=h['DPoP-Nonce']
                if c['deadline']<=time.monotonic():self.clear();raise FeedError('Connection expired. Start again.')
                if not isinstance(r,dict) or r.get('version')!='V1' or 'data' not in r:raise FeedError('Unexpected Openfeed data envelope.')
                return r
            except ApiError as e:
                nonce=getattr(e,'nonce','')
                if i==0 and e.code=='use_dpop_nonce' and nonce and len(nonce)<=1024:c['nonces'][url.split('?')[0]]=nonce;continue
                if e.status==401 or (e.status==403 and e.code=='disclosure_grant_required'):self.clear()
                raise
    def pages(self,c,path,params):
        base=RESOURCE+path;url=base+'?'+urlencode(params);seen=set();out=[]
        for _ in range(20):
            if url in seen:raise FeedError('Repeated pagination link.')
            seen.add(url);r=self.read(c,url);data=r['data'];links=r.get('links') or {}
            if not isinstance(data,list) or not isinstance(links,dict):raise FeedError('Unexpected Openfeed page.')
            out.extend(data)
            if len(out)>10000:raise FeedError('Openfeed result exceeds test limit.')
            nxt=links.get('next')
            if not nxt:return out
            if not isinstance(nxt,str):raise FeedError('Invalid pagination link.')
            url=urljoin(base,nxt)
            u=urlsplit(url);b=urlsplit(base)
            if (u.scheme,u.netloc,u.path)!=(b.scheme,b.netloc,b.path) or u.fragment:raise FeedError('Unexpected pagination address.')
        raise FeedError('Openfeed page limit exceeded.')
    def preview(self,owner,ledger=None):
        with self.lock:
            c=self._get(owner,'connected')
            if not c.get('grant'):raise FeedError('No active disclosure consent.')
            rows=self.pages(c,'/v1/banking/accounts',{'limit':100})
            out=[];candidates={}
            # No balances, transaction descriptions or identifiers leave this diagnostic.
            for a in rows:
                if not isinstance(a,dict):raise FeedError('Invalid account record.')
                bank=str(a.get('providerName',''))
                if not any(x in bank.lower() for x in ('commbank','commonwealth bank')):continue
                if len(out)>=5:raise FeedError('More than five CommBank accounts shared; narrow consent for this test.')
                aid=a.get('accountId')
                if not isinstance(aid,str) or not re.fullmatch(r'[A-Za-z0-9_=-]{1,512}',aid):raise FeedError('Unexpected account identifier.')
                name=str(a.get('displayName') or a.get('productName') or 'CommBank account')[:100]
                end=datetime.now(timezone(timedelta(hours=10))).date();start=end-timedelta(days=6)
                tx=self.pages(c,'/v1/banking/accounts/'+aid+'/transactions',{'oldestDate':start.isoformat(),'newestDate':end.isoformat(),'limit':100})
                if any(not isinstance(t,dict) or t.get('accountId')!=aid for t in tx):raise FeedError('Transaction account mismatch.')
                label=(str(a.get('productName') or '')+' '+name).casefold().replace(' ','')
                typ='debt' if 'steppay' in label else 'savings' if 'netbanksaver' in label else 'cash' if 'smartaccess' in label else None
                digest=hashlib.sha256(('openfeed:'+aid).encode()).hexdigest()
                if digest in candidates:raise FeedError('Repeated account identifier.')
                item={'name':name,'provider':bank[:100],'masked':('•••• '+str(a.get('maskedNumber') or '')[-4:]) if a.get('maskedNumber') else '', 'recent_count':len(tx)}
                if typ and ledger is not None and ledger.passphrase is not None:
                    candidates[digest]={'type':typ}
                    item.update(mapping_key=digest,type=typ)
                out.append(item)
            c['mapping_candidates']=candidates
            if candidates:
                mapped=ledger.openfeed_mappings(candidates)
                for item in out:
                    if item.get('mapping_key'):item['local_id']=mapped.get(item['mapping_key'])
            return {'stage':'connected','accounts':out,'other_accounts':len(rows)-len(out)}
    def map_accounts(self,owner,ledger,selected):
        with self.lock:
            c=self._get(owner,'connected')
            candidates=c.get('mapping_candidates')
            if not candidates:raise FeedError('Check the linked accounts after encrypting your database first.')
            if not isinstance(selected,dict):raise FeedError('Select local accounts first.')
            ledger.openfeed_mappings(candidates,selected)
            return {'ok':True}

