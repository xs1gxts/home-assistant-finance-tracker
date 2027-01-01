import csv, io, json, os, secrets, threading, time, hmac, logging, tempfile, shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlsplit, parse_qs
from datetime import datetime, timezone, timedelta
from ledger import Ledger, CATEGORIES
from planning import Planning
from ha_bridge import Bridge, Core
from portfolio import Portfolio
from insights import Insights
from bank_sync import BankSync
from inbox import Inbox
from openfeed_setup import OpenfeedSetup
from openfeed_auth import OpenfeedPreview
from openfeed_live import OpenfeedLive
from quote_feed import QuoteFeed
from super_valuation import SuperValuation
from planning import today

os.umask(0o077)
ROOT=Path(__file__).parent
DEV=os.getenv('FINANCE_DEV')=='1'
DATA=Path(os.getenv('FINANCE_DATA','/data') if DEV else '/data')
PORT=int(os.getenv('FINANCE_PORT','8099')) if DEV else 8099
OPTIONS=DATA/'options.json'
CONFIG={} if DEV or not OPTIONS.exists() else json.loads(OPTIONS.read_text())
PASS=os.getenv('FINANCE_PASSPHRASE','') if DEV else CONFIG.get('dashboard_passphrase','')
ENCRYPTED=DATA/'finance-encrypted.sqlite3'
ENCRYPTION_ENABLED=ENCRYPTED.exists() or (DATA/'finance-encryption-enabled').exists()
LEDGER=PLANNING=PORTFOLIO=INSIGHTS=BANK=BRIDGE=INBOX=LIVE=QUOTES=SUPER_EST=None
OPENFEED=OpenfeedSetup(DATA)
OPENFEED_PREVIEW=OpenfeedPreview(OPENFEED)
READY=threading.Event()
def initialize(password=None):
    global LEDGER,PLANNING,PORTFOLIO,INSIGHTS,BANK,BRIDGE,INBOX,LIVE,QUOTES,SUPER_EST
    ledger=Ledger(ENCRYPTED if ENCRYPTION_ENABLED else DATA/'finance.sqlite3',password)
    planning=Planning(ledger)
    portfolio=Portfolio(ledger)
    insights=Insights(ledger)
    bank=BankSync(ledger,CONFIG)
    bridge=Bridge(ledger,planning,Core(os.getenv("SUPERVISOR_TOKEN","") if not DEV else ""),CONFIG)
    inbox=Inbox(ledger,DATA/'test-inbox' if DEV else Path('/config/finance-inbox'),CONFIG,bridge.core.request)
    LEDGER,PLANNING,PORTFOLIO,INSIGHTS,BANK,BRIDGE,INBOX=ledger,planning,portfolio,insights,bank,bridge,inbox
    LIVE=OpenfeedLive(ledger,OPENFEED,CONFIG)
    QUOTES=QuoteFeed(ledger)
    SUPER_EST=SuperValuation(ledger,today)
    READY.set()
if not ENCRYPTION_ENABLED:initialize()
SESSIONS={}; LOCK=threading.Lock(); FAILURES=[]
MAX_BODY=2_200_000
class BoundedServer(ThreadingHTTPServer):
    # Limit concurrently active request threads on Green.
    slots=threading.BoundedSemaphore(16)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()

class Handler(BaseHTTPRequestHandler):
    timeout=20
    def send_file(self,file,length,ctype,name):
        self.send_response(200);self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(length));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Disposition',f'attachment; filename="{name}"')
        self.end_headers();shutil.copyfileobj(file,self.wfile,65536)

    server_version='Finance'; sys_version=''
    def log_message(self,*args): pass
    def send(self,status,body,ctype='application/json',headers=None):
        data=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def allowed(self):
        return self.client_address[0] in (('127.0.0.1',) if DEV else ('172.30.32.2',))
    def session(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie','')); token=cookie['finance_session'].value
            with LOCK:
                s=SESSIONS.get(token)
                if s and s[1]>time.monotonic(): return token,s[0]
        except (KeyError,ValueError): pass
        return None,None
    def body(self):
        if self.headers.get_content_type()!='application/json': raise ValueError('Expected JSON.')
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:raise ValueError('Invalid request framing.')
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: raise ValueError('Invalid content length.')
        if not 0<n<=MAX_BODY: raise ValueError('Invalid request size.')
        try: data=json.loads(self.rfile.read(n),parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid JSON number.')))
        except (UnicodeDecodeError,json.JSONDecodeError): raise ValueError('Invalid JSON.')
        if not isinstance(data,dict): raise ValueError('Expected object.')
        return data
    def do_GET(self): self.route('GET')
    def do_POST(self): self.route('POST')
    def route(self,method):
        if not self.allowed(): return self.send(403,{'error':'Ingress only.'})
        path=urlsplit(self.path).path
        try:
            if method=='GET' and path in ('/','/index.html','/app.js','/planning.js','/dashboard.js','/portfolio.js','/insights.js','/system.js','/bank.js','/inbox.js','/openfeed.js','/style.css'):
                filename='index.html' if path in ('/','/index.html') else path[1:]
                ctype={'index.html':'text/html; charset=utf-8','app.js':'application/javascript','planning.js':'application/javascript','dashboard.js':'application/javascript','portfolio.js':'application/javascript','insights.js':'application/javascript','system.js':'application/javascript','bank.js':'application/javascript','inbox.js':'application/javascript','openfeed.js':'application/javascript','style.css':'text/css'}[filename]
                return self.send(200,(ROOT/filename).read_bytes(),ctype)
            if method=='GET' and path=='/api/storage':return self.send(200,{'locked':not READY.is_set()})
            if method=='POST' and path=='/api/login':
                login=self.body();provided=login.get('passphrase','')
                with LOCK:
                    now=time.monotonic(); FAILURES[:]=[x for x in FAILURES if x>now-300]
                    if len(FAILURES)>=10: return self.send(429,{'error':'Too many attempts. Wait five minutes.'})
                    if len(PASS)<12: return self.send(503,{'error':'Set a unique dashboard passphrase of at least 12 characters in add-on Configuration, then restart.'})
                    if not isinstance(provided,str) or not hmac.compare_digest(PASS.encode(),provided.encode()):
                        FAILURES.append(now); return self.send(401,{'error':'Incorrect dashboard passphrase.'})
                    if not READY.is_set():
                        try:initialize(Ledger.validate_passphrase(login.get('database_passphrase')))
                        except ValueError:
                            FAILURES.append(now);return self.send(401,{'error':'Encrypted ledger is locked. Enter the correct separate database passphrase.'})
                    for t,s in list(SESSIONS.items()):
                        if s[1]<=now: del SESSIONS[t]
                    if len(SESSIONS)>=100: return self.send(429,{'error':'Too many active sessions; restart app.'})
                    token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32); SESSIONS[token]=(csrf,now+8*3600)
                # Default cookie path is the enclosing /api prefix, including ingress URL.
                return self.send(200,{'csrf':csrf},headers={'Set-Cookie':f'finance_session={token}; HttpOnly; SameSite=Strict; Max-Age=28800'+('; Secure' if self.headers.get('X-Forwarded-Proto')=='https' else '')})
            token,csrf=self.session()
            if not token: return self.send(401,{'error':'Sign in first.'})
            if method=='POST' and not hmac.compare_digest(self.headers.get('X-Finance-CSRF',''),csrf): return self.send(403,{'error':'Invalid session token.'})
            if method=='GET':
                if path=='/api/session': return self.send(200,{'csrf':csrf})
                if path=='/api/accounts': return self.send(200,LEDGER.accounts())
                if path=='/api/openfeed/live':return self.send(200,LIVE.status())
                if path=='/api/openfeed/setup':return self.send(200,{**OPENFEED.view(),'connection':OPENFEED_PREVIEW.state(token)})
                if path=='/api/inbox/status':return self.send(200,INBOX.view())
                if path=='/api/bank/status':return self.send(200,BANK.view())
                if path=='/api/system':return self.send(200,{'version':'1.3.6',**LEDGER.backup_status()})
                if path=='/api/backup/download':
                    name=parse_qs(urlsplit(self.path).query).get('name',[''])[0]
                    with LEDGER.open_backup(name) as f:return self.send_file(f,os.fstat(f.fileno()).st_size,'application/octet-stream','finance-'+name)
                if path=='/api/categories': return self.send(200,CATEGORIES)
                if path=='/api/ha/status': return self.send(200,BRIDGE.view())
                if path=='/api/insights': return self.send(200,INSIGHTS.view())
                if path=='/api/portfolio': return self.send(200,PORTFOLIO.view())
                if path=='/api/quote-feed/status':return self.send(200,QUOTES.status())
                if path=='/api/super-estimate':return self.send(200,SUPER_EST.state())
                if path=='/api/planning': return self.send(200,PLANNING.view())
                if path=='/api/stats': return self.send(200,LEDGER.stats())
                if path=='/api/transactions':
                    q=parse_qs(urlsplit(self.path).query); offset=max(0,int(q.get('offset',['0'])[0]))
                    get=lambda k:q.get(k,[''])[0]
                    return self.send(200,LEDGER.transactions(max(1,min(500,int(get('limit') or '500'))),offset,search=get('search'),account=int(get('account')) if get('account') else None,category=get('category'),kind=get('kind')))
                if path=='/api/export.csv':
                    # Keep a single consistent read snapshot and spool large exports to disk.
                    with tempfile.SpooledTemporaryFile(max_size=512*1024,mode='w+b') as binary:
                        out=io.TextIOWrapper(binary,encoding='utf-8',newline='')
                        writer=csv.writer(out);writer.writerow(['Date','Account','Amount AUD','Description','Category','Type'])
                        safe=lambda v: "'"+v if v.startswith(('\t','\r','\n')) or v.lstrip().startswith(('=','+','-','@')) else v
                        for r in LEDGER.export_rows():
                            amount=r['amount_minor'];sign='-' if amount<0 else '';a=abs(amount)
                            writer.writerow([r['posted_date'],safe(r['account']),f'{sign}{a//100}.{a%100:02d}',safe(r['description']),safe(r['category']),r['kind']])
                        out.flush();out.detach();length=binary.tell();binary.seek(0)
                        return self.send_file(binary,length,'text/csv; charset=utf-8','finance_transactions.csv')
            if method=='POST':
                b=self.body()
                if path=='/api/logout':
                    with LOCK: SESSIONS.pop(token,None)
                    OPENFEED_PREVIEW.clear(token)
                    QUOTES.clear_preview(token)
                    return self.send(200,{'ok':True},headers={'Set-Cookie':'finance_session=; Max-Age=0; HttpOnly; SameSite=Strict'})
                if path=='/api/accounts': return self.send(200,{'id':LEDGER.create_account(b['label'],b['provider'],b['type'])})
                if path=='/api/balance':
                    LEDGER.snapshot(b['account_id'],b['date'],b['amount']); return self.send(200,{'ok':True})
                if path=='/api/imports/preview': return self.send(200,LEDGER.preview(b['account_id'],b['csv']))
                if path=='/api/imports/commit': return self.send(200,LEDGER.commit(b['account_id'],b['csv'],b.get('review') is True,b.get('sha256')))
                if path=='/api/manual':
                    return self.send(200,{'id':LEDGER.manual(b['account_id'],b['date'],b['amount'],b['description'],b['category'],b['kind'])})
                if path=='/api/transactions/edit':
                    LEDGER.edit(b['id'],b['category'],b['kind']); return self.send(200,{'ok':True})
                if path.startswith('/api/planning/'):
                    actions={'settings':PLANNING.save_settings,'budget':PLANNING.budget,'goal':PLANNING.goal,'commitment':PLANNING.commitment,'pay':PLANNING.pay,'schedule':PLANNING.schedule,'remove':PLANNING.remove,'pair':PLANNING.pair,'unpair':PLANNING.unpair}
                    action=actions.get(path.rsplit('/',1)[-1])
                    if action: action(b); return self.send(200,{'ok':True})
                if path.startswith('/api/insights/'):
                    action={'confirm':INSIGHTS.confirm,'ordinary':INSIGHTS.ordinary,'goal':INSIGHTS.goal}.get(path.rsplit('/',1)[-1])
                    if action: return self.send(200,action(b))
                if path.startswith('/api/portfolio/'):
                    action={'holdings':PORTFOLIO.holdings,'quotes':PORTFOLIO.quotes,'activity':PORTFOLIO.activity,'remove':PORTFOLIO.remove_activity}.get(path.rsplit('/',1)[-1])
                    if action: return self.send(200,action(b))
                if path.startswith('/api/super-estimate/'):
                    action={'configure':SUPER_EST.configure,'rates':SUPER_EST.import_rates,'coverage':SUPER_EST.cover}.get(path.rsplit('/',1)[-1])
                    if action:return self.send(200,action(b))
                if path=='/api/quote-feed/test':return self.send(200,QUOTES.test(token,b))
                if path=='/api/quote-feed/enable':return self.send(200,QUOTES.enable(token,b))
                if path=='/api/quote-feed/stop':return self.send(200,QUOTES.stop())
                if path=='/api/quote-feed/discard':
                    QUOTES.clear_preview(token);return self.send(200,{'ok':True})
                if path=='/api/openfeed/start':
                    if LIVE.status()['enabled']:raise ValueError('Stop the automatic sync before reconnecting.')
                    return self.send(200,OPENFEED_PREVIEW.start(token,b.get('client_id'),b.get('passphrase')))
                if path=='/api/openfeed/authorize':return self.send(200,OPENFEED_PREVIEW.authorize(token,b.get('callback')))
                if path=='/api/openfeed/consent':return self.send(200,OPENFEED_PREVIEW.consent(token,b.get('callback')))
                if path=='/api/openfeed/preview':return self.send(200,OPENFEED_PREVIEW.preview(token,LEDGER))
                if path=='/api/openfeed/enable':return self.send(200,LIVE.enable(OPENFEED_PREVIEW,token,b.get('start'),b.get('acknowledge')))
                if path=='/api/openfeed/stop':return self.send(200,LIVE.stop())
                if path=='/api/openfeed/sync':
                    if not LIVE.status()['enabled']:raise ValueError('Enable the Openfeed sync first.')
                    threading.Thread(target=LIVE.sync,args=(True,),daemon=True).start();return self.send(202,{'ok':True})
                if path=='/api/openfeed/map':return self.send(200,OPENFEED_PREVIEW.map_accounts(token,LEDGER,b.get('mappings')))
                if path=='/api/openfeed/disconnect':
                    OPENFEED_PREVIEW.clear(token);return self.send(200,{'ok':True})
                if path=='/api/openfeed/key':
                    password=b.get('passphrase')
                    if isinstance(password,str) and hmac.compare_digest(password.encode(),PASS.encode()):raise ValueError('Use a different passphrase from your dashboard password.')
                    return self.send(200,OPENFEED.generate(password))
                if path=='/api/inbox/scan':
                    if not INBOX.enabled():raise ValueError('CSV inbox is disabled.')
                    threading.Thread(target=INBOX.scan,daemon=True).start();return self.send(202,{'ok':True})
                if path=='/api/bank/accounts':return self.send(200,BANK.accounts())
                if path=='/api/bank/sync':
                    if not BANK.enabled():raise ValueError('Bank feed is disabled.')
                    threading.Thread(target=BANK.run_once,daemon=True).start();return self.send(202,{'ok':True})
                if path=='/api/ha/sync':
                    threading.Thread(target=BRIDGE.run_once,daemon=True).start(); return self.send(202,{'ok':True})
                if path=='/api/storage/encrypt':
                    password=Ledger.validate_passphrase(b.get('passphrase'))
                    if password==PASS or b.get('confirm')!=password or b.get('acknowledge') is not True:raise ValueError('Confirm a separate database passphrase and acknowledge the recovery instructions.')
                    LEDGER.enable_encryption(password)
                    return self.send(200,{'encrypted':True})
                if path=='/api/backup': return self.send(200,{'file':LEDGER.backup()})
                if path=='/api/system/check':return self.send(200,LEDGER.integrity())
            return self.send(404,{'error':'Not found.'})
        except (ValueError,KeyError,TypeError) as e:
            return self.send(400,{'error':str(e) if isinstance(e,ValueError) else 'Invalid request.'})
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            return
        except Exception:
            logging.error('Request failed (details suppressed).')
            return self.send(500,{'error':'Internal error; check add-on logs.'})
def backup_loop():
    last=None
    while True:
        today=(datetime.now(timezone(timedelta(hours=10))).date().isoformat(),LEDGER.passphrase is not None)
        if today!=last:
            try: LEDGER.backup(); last=today
            except Exception: logging.error('Backup failed.')
        time.sleep(600)
def workers():
    READY.wait()
    threading.Thread(target=backup_loop,daemon=True).start()
    threading.Thread(target=LIVE.loop,daemon=True).start()
    threading.Thread(target=QUOTES.loop,daemon=True).start()
    threading.Thread(target=BRIDGE.loop,daemon=True).start()
    if INBOX.enabled():threading.Thread(target=INBOX.loop,daemon=True).start()
    if BANK.enabled():threading.Thread(target=BANK.loop,daemon=True).start()
if __name__=='__main__':
    threading.Thread(target=workers,daemon=True).start()
    print('Finance backend ready; ingress only.' if not DEV else 'Finance backend in local test mode.',flush=True)
    BoundedServer(('127.0.0.1' if DEV else '0.0.0.0',PORT),Handler).serve_forever()
