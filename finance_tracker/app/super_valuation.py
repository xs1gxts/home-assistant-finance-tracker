"""Private, indicative UniSuper valuation from user-downloaded public option returns.

No member portal access, provider credential or network requests. The original
CSV is never stored; only the selected daily relative factors after the anchor.
"""
import csv, io, re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

OPTIONS=('Conservative','Conservative Balanced','Balanced','Sustainable Balanced','Growth','High Growth','Sustainable High Growth','Cash','Australian Bond','Australian Income','Listed Property','Australian Shares','International Shares','Global Environmental Opportunities','Australian Dividend Income','Global Companies in Asia')
CREDIT={'employer','salary_sacrifice','personal','rollover_in'}
DEBIT={'rollover_out','withdrawal','fee','insurance','tax'}
SCHEMA="""
CREATE TABLE IF NOT EXISTS super_estimate_config(
 account_id INTEGER PRIMARY KEY REFERENCES accounts(id),anchor_id INTEGER NOT NULL,
 anchor_date TEXT NOT NULL,anchor_minor INTEGER NOT NULL,covered_through TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS super_estimate_weights(
 account_id INTEGER REFERENCES super_estimate_config(account_id) ON DELETE CASCADE,
 option_name TEXT NOT NULL,initial_weight TEXT NOT NULL,contribution_weight TEXT NOT NULL,
 PRIMARY KEY(account_id,option_name));
CREATE TABLE IF NOT EXISTS super_daily_factors(
 account_id INTEGER REFERENCES super_estimate_config(account_id) ON DELETE CASCADE,
 option_name TEXT NOT NULL,as_of TEXT NOT NULL,factor TEXT NOT NULL,
 PRIMARY KEY(account_id,option_name,as_of));
"""
def _day(s):
    if not isinstance(s,str) or not re.fullmatch(r'\d{2}/\d{2}/\d{4}',s):raise ValueError('Expected DD/MM/YYYY in UniSuper CSV.')
    return datetime.strptime(s,'%d/%m/%Y').date()
def percent(v):
    try:
        d=Decimal(str(v))
        if not d.is_finite() or d<0 or d>100 or d!=d.quantize(Decimal('.0001')):raise ValueError
        return d/100
    except (InvalidOperation,ValueError):raise ValueError('Allocation percentages must be 0–100 with at most four decimals.') from None
def weights(payload):
    if not isinstance(payload,list) or not payload or len(payload)>len(OPTIONS):raise ValueError('Choose the investment options and their allocation percentages.')
    result={}
    for r in payload:
        if not isinstance(r,dict) or r.get('option') not in OPTIONS or r['option'] in result:raise ValueError('Select each recognised investment option once.')
        a=percent(r.get('initial'));b=percent(r.get('contribution'))
        if not (a or b):raise ValueError('Remove unused options.')
        result[r['option']]=(a,b)
    if sum(x[0] for x in result.values())!=1 or sum(x[1] for x in result.values())!=1:raise ValueError('Current balance and future contribution percentages must each total 100%.')
    return result
def parse_csv(raw,selected,today):
    if not isinstance(raw,str) or len(raw.encode())>1_800_000:raise ValueError('UniSuper CSV limit: 1.8 MB.')
    try:rows=list(csv.reader(io.StringIO(raw.lstrip('\ufeff')),strict=True))
    except csv.Error:raise ValueError('Malformed UniSuper CSV.') from None
    if not 3<=len(rows)<=5501:raise ValueError('Expected a daily cumulative return CSV with 2–5,500 dates.')
    h=rows[0]
    if len(h)<5 or h[0]!='Date' or not re.fullmatch(r'InvestmentPerformance-\d{8}',h[-3]):raise ValueError('Download the official UniSuper Graph view cumulative CSV.')
    options=h[1:-3]
    if not options or len(options)!=len(set(options)) or any(x not in OPTIONS for x in options) or not set(selected)<=set(options):
        raise ValueError('CSV must include all configured investment options. Select the Super/TTR view, not Pension.')
    try:
        first,last=map(_day,h[-2].split(' - '))
        count=int(h[-1].removeprefix('Number of records: '))
    except (ValueError,TypeError):raise ValueError('Malformed CSV date range or record count.') from None
    if count!=len(rows)-1 or first>last or last>today:raise ValueError('CSV date range or row count does not match.')
    prev_date=None;prior={};factors=[]
    for row in rows[1:]:
        if len(row)!=len(options)+1:raise ValueError('Invalid CSV column count.')
        d=_day(row[0])
        if d>last or (prev_date is None and d!=first) or (prev_date is not None and d!=prev_date+timedelta(days=1)):
            raise ValueError('Daily dates must be consecutive, in order, within the exported range.')
        current={}
        for name,raw_value in zip(options,row[1:]):
            try:
                val=Decimal(raw_value)
                if not val.is_finite() or val<=-100 or val>100000 or len(raw_value)>60:raise ValueError
                current[name]=1+val/100
            except (InvalidOperation,ValueError):raise ValueError('Invalid cumulative return percentage.') from None
        if prev_date is not None:
            for opt in selected:
                with localcontext() as ctx:
                    ctx.prec=38
                    f=current[opt]/prior[opt]
                if not Decimal('0.01')<=f<=Decimal('10'):raise ValueError('Implausible daily return; no data imported.')
                factors.append((opt,d.isoformat(),format(f.quantize(Decimal('.0000000000000001')),'f')))
        prev_date=d;prior=current
    return factors, first.isoformat(), prev_date.isoformat()

def estimate_super(c,account_id,as_of):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='super_estimate_config'").fetchone():return None
    cfg=c.execute('SELECT * FROM super_estimate_config WHERE account_id=?',(account_id,)).fetchone()
    if not cfg:return None
    cfg=dict(cfg);end=as_of.isoformat();start=cfg['anchor_date']
    base={'anchor_date':start,'anchor_minor':cfg['anchor_minor'],'covered_through':cfg['covered_through'],'value_minor':None,'latest_input_date':None,'stale_prices':False,'stale_holdings':False,'history':[],'reason':None}
    latest=c.execute('SELECT id,as_of,amount_minor FROM balance_snapshots WHERE account_id=? AND as_of<=? ORDER BY as_of DESC,id DESC LIMIT 1',(account_id,end)).fetchone()
    if not latest or latest['id']!=cfg['anchor_id'] or start>end:
        return {**base,'reason':'A newer confirmed balance exists. Confirm allocation again to re-anchor the estimate.'}
    w={r['option_name']:(Decimal(r['initial_weight']),Decimal(r['contribution_weight'])) for r in c.execute('SELECT * FROM super_estimate_weights WHERE account_id=?',(account_id,))}
    if not w:return {**base,'reason':'Confirm investment allocations.'}
    factors={}
    for r in c.execute('SELECT option_name,as_of,factor FROM super_daily_factors WHERE account_id=? AND as_of>? AND as_of<=? ORDER BY as_of',(account_id,start,end)):
        factors.setdefault(r['as_of'],{})[r['option_name']]=Decimal(r['factor'])
    movements={}
    for r in c.execute('SELECT as_of,kind,amount_minor FROM portfolio_activity WHERE account_id=? AND as_of>? AND as_of<=? ORDER BY as_of',(account_id,start,end)):
        movements.setdefault(r['as_of'],[]).append((r['kind'],r['amount_minor']))
    amount={opt:Decimal(cfg['anchor_minor'])*x[0] for opt,x in w.items()}
    d=date.fromisoformat(start);history=[];issue=None
    while d<as_of:
        d+=timedelta(days=1);key=d.isoformat();fs=factors.get(key,{})
        if set(fs)!=set(w):
            issue='No complete published daily return data for '+key+'.'
            break
        dayflows=movements.get(key,[])
        if any(kind not in CREDIT|DEBIT for kind,_ in dayflows):
            issue='An adjustment or unfamiliar activity on '+key+' requires a new confirmed balance.'
            break
        with localcontext() as ctx:
            ctx.prec=38
            amount={opt:amount[opt]*fs[opt] for opt in w}
            # Approximate cash movements at end of day. Credits are allocated using
            # the explicitly recorded contribution mix; deductions proportionally.
            incoming=sum(v for kind,v in dayflows if kind in CREDIT)
            outgoing=sum(v for kind,v in dayflows if kind in DEBIT)
            amount={opt:amount[opt]+Decimal(incoming)*w[opt][1] for opt in w}
            total=sum(amount.values())
            if total<outgoing or total>100_000_000_000:
                issue='Cash movements exceed available recorded value or supported range on '+key+'.'
                break
            if outgoing and total>0:
                amount={opt:amount[opt]*(total-outgoing)/total for opt in w}
            value=int(sum(amount.values()).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        history.append({'as_of':key,'amount_minor':value,'source':'calculated_super_estimate','cash_coverage_complete':key<=cfg['covered_through']})
    if not history:return {**base,'reason':issue or 'Awaiting daily returns after the confirmed balance.'}
    last=history[-1]['as_of']
    return {**base,'value_minor':history[-1]['amount_minor'],'latest_input_date':last,'stale_prices':last<(as_of-timedelta(days=7)).isoformat(),'stale_holdings':False,'cash_coverage_complete':last<=cfg['covered_through'],'reason':issue,'history':list(reversed(history[-100:]))}

class SuperValuation:
    def __init__(self,ledger,clock):
        self.ledger=ledger;self.clock=clock
        with ledger.db() as c:c.executescript(SCHEMA)
    def _account(self,c,b):
        a=self.ledger.account(c,b['account_id'])
        if a['type']!='super' or a['provider'].strip().casefold()!='unisuper':raise ValueError('Select a UniSuper super account.')
        return a['id']
    def state(self):
        with self.ledger.db() as c:
            result=[]
            for a in c.execute("SELECT id,label FROM accounts WHERE type='super' AND lower(trim(provider))='unisuper' ORDER BY id"):
                i=a['id'];item=dict(a)
                latest=c.execute('SELECT id,as_of,amount_minor FROM balance_snapshots WHERE account_id=? AND as_of<=? ORDER BY as_of DESC,id DESC LIMIT 1',(i,self.clock().isoformat())).fetchone()
                item['confirmed']=dict(latest) if latest else None
                item['allocations']=[dict(r) for r in c.execute('SELECT option_name,initial_weight,contribution_weight FROM super_estimate_weights WHERE account_id=? ORDER BY option_name',(i,))]
                item['estimate']=estimate_super(c,i,self.clock())
                result.append(item)
        return {'accounts':result,'options':OPTIONS}
    def configure(self,b):
        if b.get('confirmed') is not True:raise ValueError('Confirm these allocation percentages reflect the recorded balance and future contributions.')
        w=weights(b.get('allocations'));now=self.clock().isoformat()
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE');i=self._account(c,b)
            a=c.execute('SELECT id,as_of,amount_minor FROM balance_snapshots WHERE account_id=? AND as_of<=? ORDER BY as_of DESC,id DESC LIMIT 1',(i,now)).fetchone()
            if not a or a['id']!=b.get('anchor_id'):raise ValueError('Refresh and confirm the latest real UniSuper balance first.')
            if a['amount_minor']<0:raise ValueError('A nonnegative confirmed balance is required.')
            c.execute('INSERT INTO super_estimate_config VALUES(?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET anchor_id=excluded.anchor_id,anchor_date=excluded.anchor_date,anchor_minor=excluded.anchor_minor,covered_through=excluded.covered_through',(i,a['id'],a['as_of'],a['amount_minor'],a['as_of']))
            c.execute('DELETE FROM super_estimate_weights WHERE account_id=?',(i,))
            c.executemany('INSERT INTO super_estimate_weights VALUES(?,?,?,?)',[(i,k,str(v[0]),str(v[1])) for k,v in w.items()])
            c.execute('DELETE FROM super_daily_factors WHERE account_id=?',(i,))
        return {'ok':True}
    def import_rates(self,b):
        if b.get('confirmed') is not True:raise ValueError('Confirm this is the official Super/TTR cumulative CSV for the correct options.')
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE');i=self._account(c,b)
            cfg=c.execute('SELECT * FROM super_estimate_config WHERE account_id=?',(i,)).fetchone()
            if not cfg:raise ValueError('Configure the confirmed balance and allocations first.')
            selected=[r[0] for r in c.execute('SELECT option_name FROM super_estimate_weights WHERE account_id=?',(i,))]
            factors,first,last=parse_csv(b.get('csv'),selected,self.clock())
            if first>cfg['anchor_date']:raise ValueError('Export a range starting on or before the confirmed balance date.')
            items=[(i,*r) for r in factors if r[1]>cfg['anchor_date']]
            c.executemany('INSERT INTO super_daily_factors VALUES(?,?,?,?) ON CONFLICT(account_id,option_name,as_of) DO UPDATE SET factor=excluded.factor',items)
        return {'daily_factors':len(items),'last_date':last}
    def cover(self,b):
        if b.get('confirmed') is not True:raise ValueError('Confirm all actual contributions and deductions through this date.')
        try:d=date.fromisoformat(b['date']).isoformat()
        except (ValueError,TypeError,KeyError):raise ValueError('Select a valid date.') from None
        if d>self.clock().isoformat():raise ValueError('No future coverage dates.')
        with self.ledger.db() as c:
            i=self._account(c,b);cfg=c.execute('SELECT anchor_date FROM super_estimate_config WHERE account_id=?',(i,)).fetchone()
            if not cfg or d<cfg[0]:raise ValueError('Confirm coverage on or after the current anchor date.')
            c.execute('UPDATE super_estimate_config SET covered_through=? WHERE account_id=?',(d,i))
        return {'ok':True}
