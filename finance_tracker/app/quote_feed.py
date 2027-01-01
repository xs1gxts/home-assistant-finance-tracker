"""Optional private, read-only ASX EOD estimates. No broker access or trades."""
import json, re, threading, time
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from portfolio import number, text

BRISBANE=timezone(timedelta(hours=10))
SOURCE='EODHD indicative EOD (unadjusted close)'
# Smaller than free plan allowance. Every attempted request counts; other apps may use the key too.
CALL_LIMIT=10
SCHEMA=(
    """CREATE TABLE IF NOT EXISTS market_quote_feed(
     id INTEGER PRIMARY KEY CHECK(id=1), api_key TEXT, local_symbol TEXT,
     ticker TEXT, instrument TEXT, enabled INTEGER NOT NULL DEFAULT 0,
     last_attempt TEXT, last_success TEXT, result TEXT NOT NULL DEFAULT 'Not enabled.'
    )""",
    "INSERT OR IGNORE INTO market_quote_feed(id) VALUES(1)",
    """CREATE TABLE IF NOT EXISTS market_quote_calls(
     utc_date TEXT PRIMARY KEY, count INTEGER NOT NULL
    )""",
)
class QuoteError(ValueError):pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def request_json(path,params):
    """Fixed HTTPS host; do not send portfolio details or log URLs/tokens."""
    if not re.fullmatch(r'(?:search/[A-Z0-9]{1,6}|eod/[A-Z0-9]{1,6}\.AU)',path):
        raise QuoteError('Invalid quote request.')
    url='https://eodhd.com/api/'+path+'?'+urlencode(params)
    try:
        opener=build_opener(ProxyHandler({}),NoRedirect())
        with opener.open(Request(url,headers={'Accept':'application/json','User-Agent':'Finance-Tracker/1.3.5'}),timeout=7) as r:
            if r.status!=200 or r.headers.get_content_type()!='application/json':
                raise QuoteError('Unexpected market data response.')
            raw=r.read(256001)
            if len(raw)>256000:raise QuoteError('Market data response too large.')
        return json.loads(raw,parse_float=Decimal,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except HTTPError as e:
        status=e.code;e.close()
        raise QuoteError({401:'Market data API key was rejected.',403:'Free-plan entitlement or ticker access rejected.',404:'Ticker not found.',429:'Market data API rate limit reached.'}.get(status,'Market data service request failed.')) from None
    except (URLError,OSError,UnicodeError,ValueError) as e:
        if isinstance(e,QuoteError):raise
        raise QuoteError('Market data service unavailable or invalid response.') from None

def key_value(v):
    if not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9._-]{8,256}',v.strip()) or v.strip().lower()=='demo':
        raise QuoteError('Enter your own EODHD API key.')
    return v.strip()

def asx_symbol(v):
    if not isinstance(v,str):raise QuoteError('Select a recorded ASX security.')
    v=v.strip().upper()
    m=re.fullmatch(r'(?:ASX:)?([A-Z0-9]{1,6})(?:\.AU)?',v)
    if not m:raise QuoteError('Use a recorded ASX ticker (not a fund identifier or foreign symbol).')
    return v,m.group(1)

def identify(rows,code):
    if not isinstance(rows,list) or len(rows)>50:raise QuoteError('Unexpected symbol lookup response.')
    exact=[r for r in rows if isinstance(r,dict) and r.get('Code')==code and r.get('Exchange')=='AU' and r.get('Currency')=='AUD' and r.get('Type') in ('ETF','Common Stock')]
    if len(exact)!=1:raise QuoteError('Could not verify a unique AUD ASX-listed ETF or share for this ticker.')
    try:return text(exact[0]['Name'],150)
    except (KeyError,ValueError):raise QuoteError('Instrument name unavailable.') from None

def latest(rows,end,cutoff_today=True):
    if not isinstance(rows,list) or not 1<=len(rows)<=40:raise QuoteError('No valid recent closing-price observations.')
    accepted={}
    for row in rows:
        if not isinstance(row,dict):raise QuoteError('Malformed daily price.')
        try:
            raw=row['date']
            if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):raise ValueError
            d=date.fromisoformat(raw)
            if d>end or d<end-timedelta(days=14) or d.weekday()>=5:raise ValueError
            v=row['close']
            if not isinstance(v,(int,float,Decimal)) or isinstance(v,bool):raise ValueError
            p=number(v)
        except (ValueError,KeyError,TypeError):raise QuoteError('Invalid date or unadjusted closing price.') from None
        if not cutoff_today and d==end:continue
        if d in accepted and accepted[d]!=p:raise QuoteError('Conflicting closing prices.')
        accepted[d]=p
    if not accepted:raise QuoteError('No completed trading day in response.')
    d=max(accepted)
    if (end-d).days>7:raise QuoteError('Latest quote is more than seven days old; existing valuation retained.')
    return {'date':d.isoformat(),'price':accepted[d]}

def schema(c):
    for stmt in SCHEMA:c.execute(stmt)

class QuoteFeed:
    def __init__(self,ledger,transport=request_json,clock=None):
        self.ledger=ledger;self.transport=transport;self.clock=clock or (lambda:datetime.now(BRISBANE))
        self.job=threading.Lock();self.preview=None
    def _encrypted(self):
        if self.ledger.passphrase is None:raise QuoteError('Encrypt the ledger before storing or testing a market-data key.')
    def _now(self):
        return self.clock().astimezone(BRISBANE)
    def _call(self,key,path,params):
        utc=self._now().astimezone(timezone.utc).date().isoformat()
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE')
            schema(c)
            n=c.execute('SELECT count FROM market_quote_calls WHERE utc_date=?',(utc,)).fetchone()
            if n and n[0]>=CALL_LIMIT:raise QuoteError('Finance Tracker daily market-data request cap reached. Try tomorrow UTC.')
            c.execute('INSERT INTO market_quote_calls VALUES(?,1) ON CONFLICT(utc_date) DO UPDATE SET count=count+1',(utc,))
        # No retries or redirects; do not include key in status/error strings.
        return self.transport(path,{**params,'api_token':key,'fmt':'json'})
    def _held_symbols(self,c):
        return [r[0] for r in c.execute("""SELECT DISTINCT p.symbol FROM portfolio_positions p
            JOIN accounts a ON a.id=p.account_id AND a.type='investment'
            WHERE p.as_of=(SELECT MAX(s.as_of) FROM portfolio_sets s WHERE s.account_id=p.account_id AND s.as_of<=?)
            ORDER BY p.symbol""",(self._now().date().isoformat(),))]
    def _check_holding(self,local):
        with self.ledger.db() as c:
            if local not in self._held_symbols(c):raise QuoteError('Ticker must match a current recorded investment holding. Update holdings first.')
    def _fetch(self,key,code):
        now=self._now();end=now.date()
        # Wait until 20:00 Brisbane for today's observation; before then only accept prior days.
        rows=self._call(key,'eod/'+code+'.AU',{'from':(end-timedelta(days=14)).isoformat(),'to':end.isoformat(),'period':'d'})
        return latest(rows,end,now.hour>=20)
    def _save_quote(self,c,local,q):
        # Never overwrite a user-supplied quote for the same date/basis.
        old=c.execute("SELECT source,price FROM portfolio_quotes WHERE symbol=? AND as_of=? AND basis='market_close'",(local,q['date'])).fetchone()
        if old and old['source']!=SOURCE:return 'Manual closing price retained.'
        if old and old['price']==q['price']:return 'Latest closing price already recorded.'
        c.execute("""INSERT INTO portfolio_quotes VALUES(?,?,'market_close',?,?)
          ON CONFLICT(symbol,as_of,basis) DO UPDATE SET price=excluded.price,source=excluded.source
          WHERE portfolio_quotes.source=excluded.source""",(local,q['date'],q['price'],SOURCE))
        return 'Dated quote recorded; valuation remains estimated.'
    def status(self):
        if self.ledger.passphrase is None:return {'encrypted':False,'enabled':False,'result':'Encrypt the ledger first.','symbols':[],'running':False}
        with self.ledger.db() as c:
            schema(c)
            row=dict(c.execute('SELECT enabled,local_symbol,ticker,instrument,last_attempt,last_success,result FROM market_quote_feed WHERE id=1').fetchone())
            row['symbols']=self._held_symbols(c)
            today_utc=self._now().astimezone(timezone.utc).date().isoformat()
            calls=c.execute('SELECT count FROM market_quote_calls WHERE utc_date=?',(today_utc,)).fetchone()
            row['calls_today']=calls[0] if calls else 0
        return {**row,'enabled':bool(row['enabled']),'encrypted':True,'running':self.job.locked(),'request_cap':CALL_LIMIT}
    def test(self,owner,b):
        self._encrypted()
        if not self.job.acquire(False):raise QuoteError('A market data operation is running. Wait before retrying.')
        try:
            self.preview=None
            if self.status()['enabled']:raise QuoteError('Stop the current feed before testing a new key or ticker.')
            key=key_value(b.get('api_key'));local,code=asx_symbol(b.get('symbol'));self._check_holding(local)
            name=identify(self._call(key,'search/'+code,{'exchange':'AU','limit':20}),code)
            q=self._fetch(key,code)
            # Session-owned in-memory preview, never returned with API key. Expired in 10 minutes.
            self.preview={'owner':owner,'key':key,'local':local,'code':code,'name':name,'quote':q,'expires':time.monotonic()+600}
            return {'symbol':local,'ticker':code+'.AU','instrument':name,'currency':'AUD',**q,'source':SOURCE}
        finally:self.job.release()
    def clear_preview(self,owner=None):
        if not self.job.acquire(False):return
        try:
            if self.preview and (owner is None or self.preview['owner']==owner):self.preview=None
        finally:self.job.release()
    def enable(self,owner,b):
        self._encrypted()
        if b.get('acknowledge') is not True:raise QuoteError('Confirm instrument identity, estimate limits and encrypted key storage.')
        if not self.job.acquire(False):raise QuoteError('A market data operation is running.')
        try:
            p=self.preview
            if not p or p['owner']!=owner or time.monotonic()>=p['expires']:raise QuoteError('Run the symbol and key test again.')
            self._check_holding(p['local'])
            with self.ledger.db() as c:
                c.execute('BEGIN IMMEDIATE')
                schema(c)
                if c.execute('SELECT enabled FROM market_quote_feed WHERE id=1').fetchone()[0]:raise QuoteError('Stop the current feed first.')
                msg=self._save_quote(c,p['local'],p['quote'])
                now=self._now()
                # A preview made before the daily window should not suppress today's evening fetch.
                attempted=now.date().isoformat() if now.hour>=20 else None
                c.execute("""UPDATE market_quote_feed SET enabled=1,api_key=?,local_symbol=?,ticker=?,
                instrument=?,last_attempt=?,last_success=?,result=? WHERE id=1""",
                (p['key'],p['local'],p['code']+'.AU',p['name'],attempted,p['quote']['date'],msg))
            self.preview=None
            return self.status()
        finally:self.job.release()
    def stop(self):
        if not self.job.acquire(False):raise QuoteError('Wait for the current quote operation to finish.')
        try:
            self.preview=None
            if self.ledger.passphrase is not None:
                with self.ledger.db() as c:
                    schema(c);c.execute("UPDATE market_quote_feed SET enabled=0,api_key=NULL,result='Stopped; saved key cleared locally. Old encrypted backups may retain it.' WHERE id=1")
            return {'ok':True}
        finally:self.job.release()
    def sync(self):
        if self.ledger.passphrase is None or not self.job.acquire(False):return
        try:
            now=self._now();day=now.date().isoformat()
            if now.hour<20 or now.weekday()>=5:return
            with self.ledger.db() as c:
                schema(c);r=dict(c.execute('SELECT * FROM market_quote_feed WHERE id=1').fetchone())
                if not r['enabled'] or r['last_attempt']==day:return
                c.execute("UPDATE market_quote_feed SET last_attempt=?,result='Checking latest completed session.' WHERE id=1",(day,))
                held=r['local_symbol'] in self._held_symbols(c)
            if not held:raise QuoteError('No current recorded holding for this ticker. Stop or reconfigure the feed.')
            code=asx_symbol(r['local_symbol'])[1]
            if r['ticker']!=code+'.AU':raise QuoteError('Saved ticker mapping invalid; stop and re-test.')
            q=self._fetch(key_value(r['api_key']),code)
            with self.ledger.db() as c:
                # Ignore a response for a position removed during the request.
                if r['local_symbol'] not in self._held_symbols(c):raise QuoteError('Holding changed during quote check; no quote saved.')
                msg=self._save_quote(c,r['local_symbol'],q)
                c.execute('UPDATE market_quote_feed SET last_success=?,result=? WHERE id=1',(q['date'],msg))
        except QuoteError as e:
            with self.ledger.db() as c:c.execute('UPDATE market_quote_feed SET result=? WHERE id=1',(str(e),))
        except Exception:
            # Never leak provider response, request URL, or API key to logs/UI.
            with self.ledger.db() as c:
                schema(c);c.execute("UPDATE market_quote_feed SET result='Quote check failed; existing dated values preserved.' WHERE id=1")
        finally:self.job.release()
    def loop(self):
        while True:
            if self.preview and self.preview['expires']<=time.monotonic():
                self.clear_preview()
            try:self.sync()
            except Exception:pass
            time.sleep(300)
