"""Opt-in read-only scheduled Openfeed imports; all durable state is SQLCipher-only."""
import hashlib,json,re,threading,time
from datetime import datetime,timedelta,timezone,date
from urllib.parse import urlsplit,parse_qs
from ledger import money,classify,stamp
from openfeed_auth import OpenfeedPreview,FeedError,ApiError,RESOURCE,public

BRISBANE=timezone(timedelta(hours=10))
INTERVAL=4*3600
SCHEMA=(
    "CREATE TABLE IF NOT EXISTS openfeed_live(id INTEGER PRIMARY KEY CHECK(id=1), credentials TEXT, enabled INTEGER NOT NULL DEFAULT 0, last_attempt INTEGER NOT NULL DEFAULT 0, last_success TEXT, result TEXT NOT NULL DEFAULT 'Not enabled.')",
    "INSERT OR IGNORE INTO openfeed_live(id) VALUES(1)",
    "CREATE TABLE IF NOT EXISTS openfeed_windows(provider_digest TEXT PRIMARY KEY, local_id INTEGER NOT NULL UNIQUE REFERENCES accounts(id), cutover TEXT NOT NULL, last_read TEXT)",
    "CREATE TABLE IF NOT EXISTS openfeed_ids(digest TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id))",
)
def today():return datetime.now(BRISBANE).date()
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def table(c,name):return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None
def schema(c):
    for sql in SCHEMA:c.execute(sql)
def parse_date(t):
    # Prefer posting instant in Brisbane. A deprecated date-only posting date is
    # accepted when supplied; do not invent a date from an absent timestamp.
    raw=t.get('postedDateTime')
    if raw:
        try:
            d=datetime.fromisoformat(raw.replace('Z','+00:00'))
            if d.tzinfo is None:raise ValueError
            return d.astimezone(BRISBANE).date()
        except (ValueError,AttributeError,TypeError):raise FeedError('Invalid posting date in provider response.') from None
    raw=t.get('transactionDate')
    try:return date.fromisoformat(raw)
    except (TypeError,ValueError):raise FeedError('Posted transaction lacks a reliable posting date.') from None
def cents(raw):
    if not isinstance(raw,str) or not re.fullmatch(r'-?\d{1,12}(?:\.\d{1,16})?',raw):raise FeedError('Invalid provider monetary amount.')
    try:return money(raw)
    except ValueError:raise FeedError('Provider amount is outside supported AUD cent precision.') from None
def account_type(a):
    label=(str(a.get('productName') or '')+' '+str(a.get('displayName') or '')).casefold().replace(' ','')
    return 'debt' if 'steppay' in label else 'savings' if 'netbanksaver' in label else 'cash' if 'smartaccess' in label else None
def parse_transactions(rows,aid,start,end):
    out={}
    for t in rows:
        if not isinstance(t,dict) or t.get('accountId')!=aid:raise FeedError('Transaction account mismatch.')
        if t.get('status')=='PENDING':continue
        if t.get('status')!='POSTED':raise FeedError('Unexpected transaction status.')
        posted=parse_date(t)
        # Provider filters are not trusted; enforce the selected window locally.
        if not start<=posted<=end:continue
        tid=t.get('transactionId')
        if not isinstance(tid,str) or not 1<=len(tid)<=512:raise FeedError('Missing stable transaction identifier.')
        if t.get('currency','AUD')!='AUD':raise FeedError('Unsupported or missing transaction currency.')
        amount=cents(t.get('amount'))
        if not amount:continue
        desc=t.get('description') or t.get('merchantName')
        if not isinstance(desc,str) or not desc.strip() or len(desc)>1000:raise FeedError('Missing or invalid transaction description.')
        desc=desc.strip();day=posted.isoformat()
        ident=digest(json.dumps(['openfeed',aid,tid],separators=(',',':')))
        fingerprint=digest(json.dumps([day,amount,desc,t.get('transactionType')],ensure_ascii=False,separators=(',',':')))
        row=(ident,fingerprint,day,amount,desc,t.get('transactionType'))
        if ident in out and out[ident]!=row:raise FeedError('Conflicting duplicate transaction records.')
        out[ident]=row
    return list(out.values())
def parse_balance(r,aid,typ):
    if not isinstance(r,dict) or r.get('accountId')!=aid or r.get('currency')!='AUD':raise FeedError('Balance account or currency mismatch.')
    value=cents(r.get('currentBalance'))
    # CDR and CommBank use a negative current balance for money owed.
    # A positive StepPay balance is not representable in this debt-only ledger.
    if typ=='debt':
        if value>0:raise FeedError('Positive StepPay balance needs manual review.')
        return -value
    return value

class OpenfeedLive(OpenfeedPreview):
    def __init__(self,ledger,setup,config,transport=None):
        super().__init__(setup,transport)
        self.ledger=ledger;self.config=config;self.job=threading.Lock();self.wakeup=threading.Event()
    def status(self):
        if self.ledger.passphrase is None:return {'encrypted':False,'enabled':False,'result':'Encrypt the ledger first.'}
        with self.ledger.db() as c:
            if not table(c,'openfeed_live'):return {'encrypted':True,'enabled':False,'result':'Not enabled.'}
            row=dict(c.execute('SELECT enabled,last_attempt,last_success,result FROM openfeed_live WHERE id=1').fetchone())
            row['encrypted']=True;row['running']=self.job.locked()
            row['accounts']=[dict(r) for r in c.execute('SELECT a.label,w.cutover,w.last_read FROM openfeed_windows w JOIN accounts a ON a.id=w.local_id')]
            return row
    def _credentials(self,c):
        return json.dumps({'client':c['client'],'kid':c['kid'],'app_key':c['app_key'].decode('ascii'),'dpop_key':c['dpop_key'].decode('ascii'),'grant':c['grant'],'refresh':c['refresh']},separators=(',',':'))
    def enable(self,preview,owner,start,ack):
        if self.ledger.passphrase is None:raise FeedError('Encrypt the ledger first.')
        if self.config.get('redbark_enabled'):raise FeedError('Disable Redbark before enabling Openfeed.')
        if ack is not True:raise FeedError('Confirm the import and cutover instructions.')
        try:cutover=date.fromisoformat(start)
        except (TypeError,ValueError):raise FeedError('Select an initial import date.') from None
        if not today()-timedelta(days=90)<=cutover<=today():raise FeedError('Choose a start date within the last 90 days.')
        if not self.job.acquire(False):raise FeedError('A sync is already running.')
        try:
            with preview.lock:
                conn=preview._get(owner,'connected')
                if not conn.get('grant') or not conn.get('mapping_candidates'):raise FeedError('Check accounts and save mappings first.')
                candidates=conn['mapping_candidates']
                with self.ledger.db() as c:
                    c.execute('BEGIN IMMEDIATE');schema(c)
                    if c.execute('SELECT enabled FROM openfeed_live WHERE id=1').fetchone()[0]:raise FeedError('Stop the existing sync before reconnecting.')
                    if not table(c,'openfeed_mappings'):raise FeedError('Save account mappings first.')
                    mappings={r[0]:r[1] for r in c.execute('SELECT provider_digest,local_id FROM openfeed_mappings')}
                    if not mappings or not set(mappings)<=set(candidates):raise FeedError('Review and save only currently shared account mappings.')
                    existing={r[0]:r[1] for r in c.execute('SELECT provider_digest,local_id FROM openfeed_windows')}
                    if existing and existing!=mappings:raise FeedError('Existing import bindings cannot be changed; preserve ledger history.')
                    for key,local in mappings.items():
                        if table(c,'bank_bindings') and c.execute('SELECT 1 FROM bank_bindings WHERE local_id=?',(local,)).fetchone():raise FeedError('An account has an existing Redbark binding; reconcile it first.')
                        if key not in existing:
                            latest=c.execute('SELECT MAX(posted_date) FROM transactions WHERE account_id=?',(local,)).fetchone()[0]
                            if latest and latest>=cutover.isoformat():raise FeedError('Existing transactions overlap the requested start date. Choose a date after the latest recorded transaction.')
                            c.execute('INSERT INTO openfeed_windows(provider_digest,local_id,cutover) VALUES(?,?,?)',(key,local,cutover.isoformat()))
                    c.execute("UPDATE openfeed_live SET credentials=?,enabled=1,last_attempt=0,result='Ready for first sync.' WHERE id=1",(self._credentials(conn),))
                # Transfer only the grant-bound keys/token into encrypted storage. The
                # original diagnostic session cannot refresh the same token afterwards.
                preview.clear(owner)
            self.wakeup.set()
        finally:self.job.release()
        return {'ok':True}
    def stop(self):
        if self.ledger.passphrase is None:return {'ok':True}
        if not self.job.acquire(False):raise FeedError('Wait for the current sync to finish, then stop.')
        try:
            with self.ledger.db() as c:
                if table(c,'openfeed_live'):
                    c.execute("UPDATE openfeed_live SET credentials=NULL,enabled=0,result='Stopped locally. Revoke grant in Openfeed if desired.' WHERE id=1")
        finally:self.job.release()
        return {'ok':True}
    def refresh(self,c,grant):
        super().refresh(c,grant)
        # Persist rotation before making any further data requests.
        with self.ledger.db() as db:
            db.execute('UPDATE openfeed_live SET credentials=? WHERE id=1 AND enabled=1',(self._credentials(c),))
    def pages(self,c,path,params):
        # The base implementation checks origin and path. Additionally require
        # the exact original date filter and monotonic offset on every page.
        from urllib.parse import urlencode,urljoin
        base=RESOURCE+path;url=base+'?'+urlencode(params);rows=[];previous=-1
        for _ in range(20):
            u=urlsplit(url);b=urlsplit(base);q=parse_qs(u.query,keep_blank_values=True)
            if (u.scheme,u.netloc,u.path)!=(b.scheme,b.netloc,b.path) or u.fragment:raise FeedError('Unexpected pagination URL.')
            if any(q.get(k)!=[str(v)] for k,v in params.items()):raise FeedError('Pagination changed the requested filters.')
            if set(q)-set(params)-{'offset'}:raise FeedError('Unexpected pagination parameters.')
            try:offset=int(q.get('offset',['0'])[0])
            except (ValueError,TypeError):raise FeedError('Invalid pagination offset.') from None
            if len(q.get('offset',['0']))!=1 or offset<=previous or offset!=len(rows):raise FeedError('Invalid pagination sequence.')
            previous=offset
            r=self.read(c,url);data=r['data'];links=r.get('links') or {}
            if not isinstance(data,list) or not isinstance(links,dict):raise FeedError('Invalid pagination response.')
            rows.extend(data)
            if len(rows)>10000:raise FeedError('Provider result exceeds safety limit.')
            nxt=links.get('next')
            if not nxt:return rows
            if not isinstance(nxt,str) or not data:raise FeedError('Invalid next page.')
            url=urljoin(base,nxt)
        raise FeedError('Provider page limit exceeded.')
    def sync(self,manual=False):
        if self.ledger.passphrase is None or not self.job.acquire(False):return
        try:
            with self.ledger.db() as db:
                if not table(db,'openfeed_live'):return
                row=db.execute('SELECT * FROM openfeed_live WHERE id=1').fetchone()
                if not row['enabled'] or not row['credentials']:return
                now=int(time.time())
                if now-row['last_attempt']<(60 if manual else INTERVAL):return
                db.execute("UPDATE openfeed_live SET last_attempt=?,result='Sync running.' WHERE id=1",(now,))
                windows=[dict(r) for r in db.execute('SELECT w.*,a.type FROM openfeed_windows w JOIN accounts a ON a.id=w.local_id')]
                raw=json.loads(row['credentials'])
            if self.config.get('redbark_enabled'):raise FeedError('Disable Redbark before using Openfeed.')
            c={**raw,'app_key':raw['app_key'].encode('ascii'),'dpop_key':raw['dpop_key'].encode('ascii'),'deadline':time.monotonic()+600,'nonces':{},'discovery':self.discover()}
            c['dpop_public']=public(c['dpop_key'])
            self.refresh(c,c['grant'])
            accounts=self.pages(c,'/v1/banking/accounts',{'limit':100})
            found={}
            for a in accounts:
                if not isinstance(a,dict):raise FeedError('Invalid bank account record.')
                if not any(x in str(a.get('providerName','')).lower() for x in ('commbank','commonwealth bank')):continue
                aid=a.get('accountId')
                if not isinstance(aid,str) or not re.fullmatch(r'[A-Za-z0-9_=-]{1,512}',aid):raise FeedError('Invalid bank account identifier.')
                key=digest('openfeed:'+aid)
                if key in found:raise FeedError('Duplicate account identifier.')
                found[key]=(aid,account_type(a))
            end=today();batches=[]
            for w in windows:
                matched=found.get(w['provider_digest'])
                if not matched or matched[1]!=w['type']:raise FeedError('A mapped account is missing or changed. Check consent.')
                aid,typ=matched
                cut=date.fromisoformat(w['cutover'])
                start=max(cut,date.fromisoformat(w['last_read'])-timedelta(days=14)) if w['last_read'] else cut
                if (end-start).days>120:raise FeedError('Import gap exceeds 120 days. Review before reconnecting.')
                path='/v1/banking/accounts/'+aid
                rows=self.pages(c,path+'/transactions',{'oldestDate':start.isoformat(),'newestDate':end.isoformat(),'limit':500})
                tx=parse_transactions(rows,aid,start,end)
                balance=parse_balance(self.read(c,RESOURCE+path+'/balance')['data'],aid,typ)
                batches.append((w,tx,balance))
            inserted=self.commit(batches,end.isoformat())
            with self.ledger.db() as db:
                db.execute("UPDATE openfeed_live SET last_success=?,result=? WHERE id=1",(stamp(),f'Synced {len(batches)} accounts; {inserted} new posted transactions.'))
        except Exception as e:
            # Never include provider response bodies, keys, IDs or transaction details in errors.
            message=str(e) if isinstance(e,FeedError) else 'Sync failed safely. Check local settings and retry.'
            with self.ledger.db() as db:
                if isinstance(e,ApiError) and e.status in (400,401,402,403):
                    db.execute('UPDATE openfeed_live SET enabled=0,credentials=NULL,result=? WHERE id=1',(message+' Reconnect to restart.',))
                else:db.execute('UPDATE openfeed_live SET result=? WHERE id=1',(message,))
        finally:self.job.release()
    def commit(self,batches,end):
        count=0
        with self.ledger.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for w,rows,balance in batches:
                local=w['local_id']
                if db.execute("SELECT 1 FROM transactions WHERE account_id=? AND posted_date>=? AND source!='openfeed'",(local,w['cutover'])).fetchone():raise FeedError('Manual or CSV transactions overlap the bank import window.')
                for ident,fp,d,amount,desc,kind in rows:
                    old=db.execute('SELECT fingerprint FROM openfeed_ids WHERE digest=?',(ident,)).fetchone()
                    if old:
                        if old[0]!=fp:raise FeedError('Provider changed a previously imported transaction. Review required.')
                        continue
                    cat,classification=classify(desc,amount,w['type'])
                    if kind in ('TRANSFER_INCOMING','TRANSFER_OUTGOING'):cat,classification='Transfers','review'
                    tid=self.ledger._insert(db,local,d,amount,desc,cat,classification,source='openfeed')
                    db.execute('INSERT INTO openfeed_ids VALUES(?,?,?)',(ident,fp,tid));count+=1
                # Same-day automated snapshot is replaced; older days are preserved.
                db.execute("DELETE FROM balance_snapshots WHERE account_id=? AND as_of=? AND source='openfeed'",(local,end))
                db.execute("INSERT INTO balance_snapshots(account_id,as_of,amount_minor,source) VALUES(?,?,?,'openfeed')",(local,end,balance))
                db.execute('UPDATE openfeed_windows SET last_read=? WHERE local_id=?',(end,local))
            db.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
        return count
    def loop(self):
        while True:
            try:self.sync()
            except Exception:pass
            self.wakeup.wait(60);self.wakeup.clear()
