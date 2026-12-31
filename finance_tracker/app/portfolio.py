"""Private AUD-only investment records. Estimates never overwrite confirmed balances."""
import csv, io, re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import timedelta
from ledger import day, money
from planning import today

SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_sets(account_id INTEGER REFERENCES accounts(id), as_of TEXT, cash_minor INTEGER NOT NULL, PRIMARY KEY(account_id,as_of));
CREATE TABLE IF NOT EXISTS portfolio_positions(account_id INTEGER, as_of TEXT, symbol TEXT, units TEXT NOT NULL, PRIMARY KEY(account_id,as_of,symbol), FOREIGN KEY(account_id,as_of) REFERENCES portfolio_sets(account_id,as_of) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS portfolio_quotes(symbol TEXT, as_of TEXT, basis TEXT, price TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(symbol,as_of,basis));
CREATE TABLE IF NOT EXISTS portfolio_activity(account_id INTEGER REFERENCES accounts(id), reference TEXT, as_of TEXT NOT NULL, kind TEXT NOT NULL, amount_minor INTEGER NOT NULL, symbol TEXT NOT NULL, units TEXT NOT NULL, fee_minor INTEGER NOT NULL, PRIMARY KEY(account_id,reference));
"""
INV_KINDS={'buy','sell','deposit','withdrawal','distribution','interest','fee','tax','reinvestment'}
SUPER_KINDS={'employer','salary_sacrifice','personal','rollover_in','rollover_out','withdrawal','fee','insurance','tax','adjustment_credit','adjustment_debit'}
BASES={'market_close','nav','unit_price'}
def date(v):
    d=day(v)
    if d>today().isoformat(): raise ValueError('Future dates are not accepted.')
    return d
def number(v):
    try:
        d=Decimal(str(v).strip())
        if not d.is_finite() or not 0<d<=Decimal('1000000000') or d!=d.quantize(Decimal('.00000001')): raise ValueError
        return format(d.normalize(),'f')
    except (InvalidOperation,ValueError): raise ValueError('Use a positive number with up to 8 decimal places.') from None
def text(v,n=100):
    s=str(v).strip()
    if not s or len(s)>n or any(ord(x)<32 for x in s): raise ValueError('Invalid text field.')
    return s
def symbol(v):
    s=str(v).strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._:-]{0,39}',s): raise ValueError('Invalid security identifier.')
    return s
def amount(v):
    n=money(v)
    if n<0:raise ValueError('Amounts must be nonnegative.')
    return n
def rows(raw,header,allow_empty=False):
    if not isinstance(raw,str) or len(raw.encode())>500000:raise ValueError('CSV limit: 500 KB.')
    try:
        r=list(csv.reader(io.StringIO(raw.lstrip('\ufeff')),strict=True))
    except csv.Error:raise ValueError('Malformed CSV.') from None
    r=[x for x in r if any(y.strip() for y in x)]
    if not r or [x.strip().lower() for x in r[0]]!=header.split(','):raise ValueError('Expected CSV header: '+header)
    if len(r)>2001 or (len(r)==1 and not allow_empty):raise ValueError('Use 1–2,000 data rows.')
    if any(len(x)!=len(r[0]) for x in r[1:]):raise ValueError('Incorrect CSV column count.')
    return r[1:]
class Portfolio:
    def __init__(self,ledger):
        self.ledger=ledger
        with ledger.db() as c:c.executescript(SCHEMA)
    def account(self,c,b,kind=None):
        a=self.ledger.account(c,b['account_id'])
        if a['type'] not in ('investment','super') or (kind and a['type']!=kind):raise ValueError('Select the correct investment or super account.')
        return a
    def holdings(self,b):
        d=date(b['date']); cash=amount(b['cash']); parsed={}
        for sym,units in rows(b['csv'],'symbol,units',True):
            sym=symbol(sym)
            if sym in parsed:raise ValueError('Duplicate holding: '+sym)
            parsed[sym]=number(units)
        if b.get('confirmed') is not True:raise ValueError('Confirm this is the full holding list, including cash.')
        with self.ledger.db() as c:
            a=self.account(c,b,'investment');i=a['id']
            c.execute('INSERT INTO portfolio_sets VALUES(?,?,?) ON CONFLICT(account_id,as_of) DO UPDATE SET cash_minor=excluded.cash_minor',(i,d,cash))
            c.execute('DELETE FROM portfolio_positions WHERE account_id=? AND as_of=?',(i,d))
            c.executemany('INSERT INTO portfolio_positions VALUES(?,?,?,?)',[(i,d,s,u) for s,u in parsed.items()])
        return {'saved':len(parsed)}
    def quotes(self,b):
        parsed={}
        for sym,d,basis,p,source in rows(b['csv'],'symbol,date,basis,price_aud,source'):
            if basis not in BASES:raise ValueError('Unknown price basis.')
            k=(symbol(sym),date(d),basis)
            if k in parsed:raise ValueError('Duplicate quote within CSV.')
            parsed[k]=(number(p),text(source))
        with self.ledger.db() as c:
            c.executemany('INSERT INTO portfolio_quotes VALUES(?,?,?,?,?) ON CONFLICT(symbol,as_of,basis) DO UPDATE SET price=excluded.price,source=excluded.source',[(*k,*v) for k,v in parsed.items()])
        return {'saved':len(parsed)}
    def activity(self,b):
        parsed=[]
        with self.ledger.db() as c:
            a=self.account(c,b);i=a['id']; kinds=INV_KINDS if a['type']=='investment' else SUPER_KINDS
            for ref,d,kind,amt,sym,units,fee in rows(b['csv'],'reference,date,type,amount_aud,symbol,units,fee_aud'):
                if kind not in kinds:raise ValueError('Invalid activity type for selected account.')
                amt=amount(amt)
                if amt==0:raise ValueError('Activity amount must be positive.')
                if kind in ('buy','sell','reinvestment'):
                    sym=symbol(sym);units=number(units)
                elif sym or units:raise ValueError('Symbol and units are only for trades/reinvestment.')
                fee=amount(fee or '0')
                if fee and kind not in ('buy','sell','reinvestment'):raise ValueError('Use a separate fee activity for non-trades.')
                parsed.append((i,text(ref),date(d),kind,amt,sym,units,fee))
            if len({x[1] for x in parsed})!=len(parsed):raise ValueError('Duplicate reference within CSV.')
            inserted=0
            for r in parsed:
                old=c.execute('SELECT * FROM portfolio_activity WHERE account_id=? AND reference=?',r[:2]).fetchone()
                if old:
                    if tuple(old)!=r:raise ValueError('Reference already exists with different details; remove the old entry first.')
                else:c.execute('INSERT INTO portfolio_activity VALUES(?,?,?,?,?,?,?,?)',r);inserted+=1
        return {'saved':inserted,'skipped':len(parsed)-inserted}
    def remove_activity(self,b):
        with self.ledger.db() as c:
            a=self.account(c,b)
            c.execute('DELETE FROM portfolio_activity WHERE account_id=? AND reference=?',(a['id'],text(b['reference'])))
        return {'ok':True}
    def view(self):
        now=today(); fy=now.replace(month=7,day=1)
        if now<fy:fy=fy.replace(year=fy.year-1)
        result=[]
        with self.ledger.db() as c:
            c.execute('BEGIN')
            for a in c.execute("SELECT * FROM accounts WHERE type IN ('investment','super') ORDER BY id"):
                i=a['id'];item=dict(a)
                history=[dict(r) for r in c.execute('SELECT as_of,amount_minor,source FROM balance_snapshots WHERE account_id=? AND as_of<=? AND id=(SELECT max(id) FROM balance_snapshots b WHERE b.account_id=? AND b.as_of=balance_snapshots.as_of) ORDER BY as_of DESC LIMIT 100',(i,now.isoformat(),i))]
                item['history']=history
                item['balance_change_minor']=history[0]['amount_minor']-history[1]['amount_minor'] if len(history)>1 else None
                item['activity']=[dict(r) for r in c.execute('SELECT * FROM portfolio_activity WHERE account_id=? ORDER BY as_of DESC,reference LIMIT 200',(i,))]
                item['fy_totals']=[dict(r) for r in c.execute('SELECT kind,SUM(amount_minor) amount_minor,SUM(fee_minor) fee_minor FROM portfolio_activity WHERE account_id=? AND as_of>=? AND as_of<=? GROUP BY kind',(i,fy.isoformat(),now.isoformat()))]
                h=c.execute('SELECT * FROM portfolio_sets WHERE account_id=? AND as_of<=? ORDER BY as_of DESC LIMIT 1',(i,now.isoformat())).fetchone()
                item['estimate']=None
                if h:
                    positions=[];total=h['cash_minor'];missing=False;stale=False
                    for p in c.execute('SELECT symbol,units FROM portfolio_positions WHERE account_id=? AND as_of=? ORDER BY symbol',(i,h['as_of'])):
                        # Each basis is kept separate. Latest date wins; a market close wins ties.
                        q=c.execute("SELECT * FROM portfolio_quotes WHERE symbol=? AND as_of<=? ORDER BY as_of DESC,CASE basis WHEN 'market_close' THEN 0 WHEN 'nav' THEN 1 ELSE 2 END LIMIT 1",(p['symbol'],now.isoformat())).fetchone()
                        v=None;old=False
                        if q:
                            v=int((Decimal(p['units'])*Decimal(q['price'])*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                            if v > 100_000_000_000: v=None; missing=True
                            else: total+=v
                            old=q['as_of']<(now-timedelta(days=7)).isoformat();stale|=old
                        else:missing=True
                        positions.append({**dict(p),'quote':dict(q) if q else None,'value_minor':v,'stale':old})
                    item['estimate']={'holdings_date':h['as_of'],'cash_minor':h['cash_minor'],'positions':positions,'value_minor':None if missing or total>100_000_000_000 else total,'stale_prices':stale,'missing_prices':missing}
                result.append(item)
        return {'accounts':result,'financial_year_start':fy.isoformat()}
