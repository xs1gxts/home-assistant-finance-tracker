"""Optional read-only Redbark Sync API v2 integration. Disabled by default.
No bank credentials, public callbacks, third-party writes, or balance auto-confirmation.
"""
import json, re, threading, time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError
from ledger import classify, day
from planning import today

HOST='api.redbark.com'
BASE='https://'+HOST+'/v2/'
VERSION='2026-10-01.wattle'
SCHEMA="""
CREATE TABLE IF NOT EXISTS bank_bindings(local_id INTEGER PRIMARY KEY REFERENCES accounts(id),remote_id TEXT NOT NULL UNIQUE,cutover TEXT NOT NULL,last_read TEXT);
CREATE TABLE IF NOT EXISTS bank_remote_transactions(remote_id TEXT NOT NULL,txid TEXT NOT NULL,local_tx INTEGER NOT NULL UNIQUE REFERENCES transactions(id),PRIMARY KEY(remote_id,txid));
"""
FIELDS={'redbark_smart_access_id':'Smart Access','redbark_saver_id':'NetBank Saver','redbark_steppay_id':'StepPay'}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
class FeedError(ValueError):pass
def account_id(v):
    if not isinstance(v,str) or not re.fullmatch(r'acct_[A-Za-z0-9]{1,22}',v):raise FeedError('Invalid Redbark account ID.')
    return v
def next_token(url,endpoint):
    if not isinstance(url,str):raise FeedError('Invalid pagination.')
    u=urlsplit(url)
    if u.scheme!='https' or u.netloc!=HOST or u.path!='/v2/'+endpoint or u.fragment:raise FeedError('Unexpected pagination address.')
    q=parse_qs(u.query)
    if set(q)!={'page'} or len(q['page'])!=1 or not 0<len(q['page'][0])<=4096:raise FeedError('Invalid pagination token.')
    return q['page'][0]
class Redbark:
    def __init__(self,key):
        self.key=key
        self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def call(self,endpoint,params):
        if endpoint not in ('accounts','transactions'):raise FeedError('Unexpected endpoint.')
        if not isinstance(self.key,str) or not re.fullmatch(r'rbk_live_[A-Za-z0-9_-]{8,512}',self.key):raise FeedError('Set a scoped live Redbark API key.')
        req=Request(BASE+endpoint+'?'+urlencode(params),headers={'Authorization':'Bearer '+self.key,'Redbark-Version':VERSION,'Accept':'application/json'})
        try:
            with self.opener.open(req,timeout=20) as r:
                if r.headers.get('X-Redbark-Truncated','').lower()=='true':raise FeedError('Provider truncated the result; use a shorter date range.')
                raw=r.read(2_000_001)
                if len(raw)>2_000_000:raise FeedError('Provider response too large.')
                obj=json.loads(raw)
        except HTTPError as e:raise FeedError('Provider returned HTTP '+str(e.code)+'. Check plan, consent and key.') from None
        except (URLError,TimeoutError,OSError,json.JSONDecodeError):raise FeedError('Provider unavailable or invalid response.') from None
        if not isinstance(obj,dict) or obj.get('object')!='list' or not isinstance(obj.get('data'),list) or 'next_page_url' not in obj:raise FeedError('Unexpected provider response.')
        return obj
    def pages(self,endpoint,params):
        out=[];seen=set()
        for _ in range(55):
            obj=self.call(endpoint,params);out.extend(obj['data'])
            if len(out)>5000:raise FeedError('Provider page limit exceeded.')
            url=obj['next_page_url']
            if url is None:return out
            token=next_token(url,endpoint)
            if token in seen:raise FeedError('Repeated pagination token.')
            seen.add(token);params={'page':token}
        raise FeedError('Provider page limit exceeded.')
    def accounts(self):
        result=[]
        for r in self.pages('accounts',{'limit':100}):
            if not isinstance(r,dict):raise FeedError('Unexpected account data.')
            inst=r.get('institution') or {};name=inst.get('name','') if isinstance(inst,dict) else ''
            if r.get('category')!='banking' or r.get('livemode') is not True or str(r.get('currency','')).lower()!='aud' or r.get('status')!='available':continue
            if not any(s in str(name).lower() for s in ('commbank','commonwealth bank')):continue
            result.append({'id':account_id(r.get('id')),'name':str(r.get('name',''))[:100],'nickname':str(r.get('nickname') or '')[:100],'institution':str(name)[:100],'type':str(r.get('type') or '')[:100]})
        return result
    def transactions(self,remote,start,end):
        return self.pages('transactions',{'account':account_id(remote),'from':start,'to':end,'limit':100,'include_pending':'false'})
def normalize(r,remote,start,end):
    if not isinstance(r,dict) or r.get('account')!=remote or r.get('livemode') is not True:raise FeedError('Transaction account or live-mode mismatch.')
    if r.get('status')=='pending':return None
    if r.get('status')!='posted':raise FeedError('Unexpected transaction status.')
    txid=r.get('id');amount=r.get('amount');desc=r.get('description');date=r.get('post_date')
    if not isinstance(txid,str) or not 0<len(txid)<=256 or not isinstance(desc,str) or not desc.strip() or len(desc)>1000 or not isinstance(date,str) or not isinstance(amount,dict):raise FeedError('Incomplete posted transaction.')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) or day(date)!=date or not start<=date<=end:raise FeedError('Unexpected posted date; check provider timezone and date range.')
    cents=amount.get('amount')
    if str(amount.get('currency','')).lower()!='aud' or type(cents) is not int or abs(cents)>100_000_000_000:raise FeedError('Unsupported transaction amount or currency.')
    if cents==0:return None
    return txid,date,cents,desc.strip()
class BankSync:
    def __init__(self,ledger,config,client=None):
        self.ledger=ledger;self.config=config;self.client=client or Redbark(config.get('redbark_api_key',''))
        self.lock=threading.Lock();self.status={'state':'Not yet synced','last_attempt':None}
        with ledger.db() as c:c.executescript(SCHEMA)
    def enabled(self):return self.config.get('redbark_enabled') is True
    def view(self):
        with self.ledger.db() as c:
            bindings=[dict(r) for r in c.execute('SELECT a.label,b.cutover,b.last_read FROM bank_bindings b JOIN accounts a ON a.id=b.local_id')]
        return {'enabled':self.enabled(),**self.status,'bindings':bindings}
    def accounts(self):
        if not self.enabled():raise FeedError('Enable Redbark in add-on Configuration first.')
        return self.client.accounts()
    def run_once(self):
        if not self.enabled():return
        if not self.lock.acquire(blocking=False):return
        try:
            self.status={'state':'Checking bank feed','last_attempt':datetime.now(timezone.utc).isoformat()}
            mapping={label:account_id(self.config[k]) for k,label in FIELDS.items() if self.config.get(k)}
            if not mapping:raise FeedError('No mapped accounts. List available accounts and configure their IDs.')
            if len(set(mapping.values()))!=len(mapping):raise FeedError('A remote account is mapped twice.')
            cutover=day(self.config.get('redbark_start_date',''))
            end=today().isoformat()
            if cutover>end:raise FeedError('Start date is in the future.')
            available={a['id'] for a in self.client.accounts()}
            if not set(mapping.values())<=available:raise FeedError('Mapped account unavailable or not an eligible AUD CommBank account.')
            total=0
            for label,remote in mapping.items():
                total+=self.sync_account(label,remote,cutover,end)
            self.status={'state':'Read completed; bank coverage not verified','last_attempt':self.status['last_attempt'],'inserted':total}
        except (FeedError,ValueError) as e:self.status={'state':str(e),'last_attempt':self.status['last_attempt']}
        except Exception:self.status={'state':'Bank sync failed; details suppressed.','last_attempt':self.status['last_attempt']}
        finally:self.lock.release()
    def sync_account(self,label,remote,cutover,end):
        with self.ledger.db() as c:
            a=c.execute("SELECT id,type FROM accounts WHERE label=? AND provider='CommBank'",(label,)).fetchone()
            if a is None:raise FeedError('Default CommBank account not found.')
            local,typ=a
            binding=c.execute('SELECT * FROM bank_bindings WHERE local_id=?',(local,)).fetchone()
            if binding and (binding['remote_id']!=remote or binding['cutover']!=cutover):raise FeedError('Account binding changed. Keep the original account and cutover date.')
            if c.execute("SELECT 1 FROM transactions WHERE account_id=? AND posted_date>=? AND source!='redbark' LIMIT 1",(local,cutover)).fetchone():raise FeedError('CSV/manual history overlaps live cutover. Resolve before syncing; no duplicate rows inserted.')
            start=cutover if not binding or not binding['last_read'] else max(cutover,(datetime.fromisoformat(binding['last_read']).date()-timedelta(days=30)).isoformat())
        if (datetime.fromisoformat(end)-datetime.fromisoformat(start)).days>366:raise FeedError('Initial or missed sync exceeds 366 days; use CSV before a newer cutover.')
        data={}
        cursor=start
        while cursor<=end:
            stop=min(end,(datetime.fromisoformat(cursor).date()+timedelta(days=29)).isoformat())
            for row in self.client.transactions(remote,cursor,stop):
                normalized=normalize(row,remote,cursor,stop)
                if normalized is None:continue
                txid,*values=normalized
                if txid in data and data[txid]!=values:raise FeedError('Provider returned conflicting transaction IDs.')
                data[txid]=values
            cursor=(datetime.fromisoformat(stop).date()+timedelta(days=1)).isoformat()
        # Recheck under write lock because a manual import may have occurred during network fetch.
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT 1 FROM transactions WHERE account_id=? AND posted_date>=? AND source!='redbark' LIMIT 1",(local,cutover)).fetchone():raise FeedError('CSV/manual history overlaps live cutover. No duplicate rows inserted.')
            c.execute('INSERT OR IGNORE INTO bank_bindings(local_id,remote_id,cutover) VALUES(?,?,?)',(local,remote,cutover))
            binding=c.execute('SELECT remote_id,cutover FROM bank_bindings WHERE local_id=?',(local,)).fetchone()
            if not binding or tuple(binding)!=(remote,cutover):raise FeedError('Conflicting account binding.')
            n=0
            for txid,(date,cents,desc) in data.items():
                prev=c.execute('SELECT t.posted_date,t.amount_minor,t.description,t.account_id FROM bank_remote_transactions b JOIN transactions t ON t.id=b.local_tx WHERE b.remote_id=? AND b.txid=?',(remote,txid)).fetchone()
                if prev:
                    if tuple(prev)!=(date,cents,desc,local):raise FeedError('A posted transaction changed. Review provider data before continuing.')
                    continue
                cat,kind=classify(desc,cents,typ)
                tid=self.ledger._insert(c,local,date,cents,desc,cat,kind,source='redbark')
                c.execute('INSERT INTO bank_remote_transactions VALUES(?,?,?)',(remote,txid,tid));n+=1
            c.execute('UPDATE bank_bindings SET last_read=? WHERE local_id=?',(end,local))
            return n
    def loop(self):
        # No networking at all when disabled; six-hour polling otherwise.
        while True:
            self.run_once();time.sleep(21600)
