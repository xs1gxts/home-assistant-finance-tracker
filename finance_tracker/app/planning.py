"""Local financial calculations. All monetary arithmetic uses integer AUD cents."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import median
from pathlib import Path
import sqlite3, os, re
from ledger import money, day
from valuation import current_estimated_worth, overview_partitions
import recurring_bills

SCHEMA2 = """
CREATE TABLE IF NOT EXISTS budgets(id INTEGER PRIMARY KEY,category_id INTEGER REFERENCES categories(id),period TEXT NOT NULL CHECK(period IN ('weekly','fortnightly','monthly')),amount_minor INTEGER NOT NULL CHECK(amount_minor>0),UNIQUE(category_id,period));
CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY,label TEXT NOT NULL UNIQUE,target_minor INTEGER NOT NULL CHECK(target_minor>0),saved_minor INTEGER NOT NULL CHECK(saved_minor>=0),target_date TEXT);
CREATE TABLE IF NOT EXISTS commitments(id INTEGER PRIMARY KEY,label TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('bill','subscription','steppay','other')),due_date TEXT NOT NULL,amount_minor INTEGER NOT NULL CHECK(amount_minor>0),paid_minor INTEGER NOT NULL DEFAULT 0 CHECK(paid_minor>=0 AND paid_minor<=amount_minor),status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','paid','cancelled')));
CREATE TABLE IF NOT EXISTS transfer_pairs(id INTEGER PRIMARY KEY,negative_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id),positive_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id));
CREATE TABLE IF NOT EXISTS planning_accounts(account_id INTEGER PRIMARY KEY REFERENCES accounts(id),spendable INTEGER NOT NULL CHECK(spendable IN (0,1)));
"""
DEFAULTS={'fortnight_anchor':'','essentials_minor':'','buffer_minor':'','reserved_cash_minor':'','commitments_review_date':'','essential_monthly_minor':'','emergency_months':'3','budget_warn_pct':'80','coverage_review_date':''}
def today(): return datetime.now(timezone(timedelta(hours=10))).date()
def iso(d):return d.isoformat()
def dt(s):return date.fromisoformat(day(s))
def wed(d):return d-timedelta(days=(d.weekday()-2)%7)
def period_bounds(period,d,anchor=None):
    if period=='weekly':start=wed(d);return start,start+timedelta(days=7)
    if period=='fortnightly':
        if not anchor:return None,None
        a=dt(anchor)
        if a.weekday()!=2: raise ValueError('Fortnight anchor must be a Wednesday.')
        start=a+timedelta(days=((d-a).days//14)*14);return start,start+timedelta(days=14)
    if period=='monthly':
        start=d.replace(day=1);n=(start+timedelta(days=32)).replace(day=1);return start,n
    raise ValueError('Invalid budget period.')
def nonnegative(v):
    a=money(v)
    if a<0:raise ValueError('Amount must be zero or greater.')
    return a
def positive(v):
    a=money(v)
    if a<=0:raise ValueError('Amount must be greater than zero.')
    return a
def label(v):
    s=str(v).strip()
    if not s or len(s)>100:raise ValueError('Enter a label of 1–100 characters.')
    return s
def migrate(ledger):
    with ledger.db() as c:
        version=c.execute('PRAGMA user_version').fetchone()[0]
        if version<2:
            # Keep a separately named pre-migration copy; never overwrite it.
            dest=ledger.path.parent/'pre_phase4.sqlite3'
            if not dest.exists():
                tmp=dest.with_suffix('.tmp');dst=sqlite3.connect(tmp)
                try:
                    c.backup(dst)
                    if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Migration backup failed.')
                finally:dst.close()
                os.replace(tmp,dest)
        c.executescript(SCHEMA2+recurring_bills.SCHEMA)
        recurring_bills.migrate(c)
        c.executemany('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',DEFAULTS.items())
        c.execute("INSERT OR IGNORE INTO planning_accounts(account_id,spendable) SELECT id,CASE WHEN type='cash' AND ?<2 THEN 1 ELSE 0 END FROM accounts",(version,))
        c.execute('PRAGMA user_version=2')
def settings(c):
    return dict(c.execute('SELECT key,value FROM settings'))
def cash_accounts(c):
    return [dict(r) for r in c.execute("""SELECT a.id,a.label,a.type,COALESCE(p.spendable,0) spendable
                    FROM accounts a LEFT JOIN planning_accounts p ON a.id=p.account_id WHERE a.type IN ('cash','savings') ORDER BY a.id""")]
def snapshots(c,d):
    return [dict(r) for r in c.execute("""SELECT a.*,s.amount_minor balance_minor,s.as_of
       FROM accounts a LEFT JOIN balance_snapshots s ON s.id=(SELECT id FROM balance_snapshots WHERE account_id=a.id AND as_of<=? ORDER BY as_of DESC,id DESC LIMIT 1) ORDER BY a.id""",(iso(d),))]
def account_summary(c,d):
    rows=snapshots(c,d);known=[r for r in rows if r['balance_minor'] is not None];missing=[r['label'] for r in rows if r['balance_minor'] is None]
    partial=sum((-1 if r['type']=='debt' else 1)*r['balance_minor'] for r in known) if known else None
    return {'known_net_worth_minor':partial,'net_worth_minor':partial if not missing else None,'missing_accounts':missing,'oldest_as_of':min((r['as_of'] for r in known),default=None),'balances':rows}
def report(c,start,end):
    # end exclusive, no future dated rows.
    totals=dict(c.execute("""SELECT COALESCE(SUM(CASE WHEN kind='income' THEN amount_minor ELSE 0 END),0) income_minor,
        COALESCE(SUM(CASE WHEN kind='expense' THEN -amount_minor ELSE 0 END),0) gross_expenses_minor,
        COALESCE(SUM(CASE WHEN kind='refund' THEN amount_minor ELSE 0 END),0) refunds_minor,
        COALESCE(SUM(kind='review'),0) review_count,COUNT(*) transaction_count
        FROM transactions WHERE posted_date>=? AND posted_date<?""",(iso(start),iso(end))).fetchone())
    totals['net_expenses_minor']=totals['gross_expenses_minor']-totals['refunds_minor']
    totals['net_income_minor']=totals['income_minor']-totals['net_expenses_minor']
    totals['categories']=[dict(r) for r in c.execute("""SELECT ca.name category,SUM(CASE WHEN t.kind='expense' THEN -t.amount_minor ELSE -t.amount_minor END) net_minor
        FROM transactions t JOIN categories ca ON ca.id=t.category_id WHERE t.posted_date>=? AND t.posted_date<? AND t.kind IN ('expense','refund') GROUP BY ca.name ORDER BY net_minor DESC""",(iso(start),iso(end)))]
    totals.update(start=iso(start),end_exclusive=iso(end));return totals
def budgets(c,d,s):
    out=[]
    for row in c.execute('SELECT b.*,ca.name category FROM budgets b JOIN categories ca ON b.category_id=ca.id ORDER BY b.period,ca.name'):
        r=dict(row);start,end=period_bounds(r['period'],d,s['fortnight_anchor'])
        if start is None:r.update(start=None,end_exclusive=None,spent_minor=None,remaining_minor=None,status='anchor_required')
        else:
            cutoff=min(end,d+timedelta(days=1))
            spend=c.execute("SELECT COALESCE(SUM(-amount_minor),0) FROM transactions WHERE category_id=? AND kind IN ('expense','refund') AND posted_date>=? AND posted_date<?",(r['category_id'],iso(start),iso(cutoff))).fetchone()[0]
            review=c.execute("SELECT COUNT(*) FROM transactions WHERE kind='review' AND posted_date>=? AND posted_date<?",(iso(start),iso(cutoff))).fetchone()[0]
            level='over' if spend>r['amount_minor'] else 'warning' if spend*100>=r['amount_minor']*int(s['budget_warn_pct']) else 'ok'
            r.update(start=iso(start),end_exclusive=iso(end),spent_minor=spend,remaining_minor=r['amount_minor']-spend,status=level,review_count=review)
        out.append(r)
    return out
def forecast(c,d):
    end=wed(d);start=end-timedelta(days=56)
    # Only explicitly classified wage income (not interest or transfers), cash/savings accounts.
    rows=c.execute("""SELECT posted_date,amount_minor FROM transactions t JOIN categories ca ON ca.id=t.category_id JOIN accounts a ON a.id=t.account_id
        WHERE t.kind='income' AND ca.name='Income' AND a.type IN ('cash','savings') AND posted_date>=? AND posted_date<?""",(iso(start),iso(end)))
    grouped=defaultdict(int)
    for r in rows:grouped[wed(dt(r['posted_date']))]+=r['amount_minor']
    vals=sorted(grouped.values());result={'sample_weeks':len(vals),'window_weeks':8,'missing_weeks':8-len(vals),'history':[{'week':iso(start+timedelta(days=7*i)),'pay_minor':grouped.get(start+timedelta(days=7*i))} for i in range(8)],'low_minor':None,'typical_minor':None,'high_minor':None}
    if len(vals)>=4:result.update(low_minor=vals[0],typical_minor=int(median(vals)),high_minor=vals[-1])
    return result
def projected_flows(d, forecast, commitments):
    # Scenario only: no presumed future spending, no inferred installments.
    next_pay=wed(d)+timedelta(days=7)
    out=[]
    for i in range(4):
        start=next_pay+timedelta(days=7*i);end=start+timedelta(days=7)
        due=sum(r['remaining_minor'] for r in commitments if r['status']=='open' and iso(start)<=r['due_date']<iso(end))
        out.append({'start':iso(start),'end_exclusive':iso(end),'known_due_minor':due,
          'low_net_minor':None if forecast['low_minor'] is None else forecast['low_minor']-due,
          'typical_net_minor':None if forecast['typical_minor'] is None else forecast['typical_minor']-due,
          'high_net_minor':None if forecast['high_minor'] is None else forecast['high_minor']-due})
    return out
def due_commitments(c,d):
    rows=[dict(r) for r in c.execute("SELECT *,amount_minor-paid_minor remaining_minor FROM commitments ORDER BY due_date,id")]
    for r in rows:r['overdue']=r['status']=='open' and r['due_date']<iso(d)
    return sorted(rows+recurring_bills.rows(c,d,rows),key=lambda r:(r['due_date'],str(r['id'])))
def safe_to_spend(c,d,s,accounts,commitments):
    eligible={r['id'] for r in cash_accounts(c) if r['spendable']}
    selected=[a for a in accounts if a['id'] in eligible]
    # Same-day confirmations required, avoiding stale/current mixing.
    reasons=[]
    if not selected:reasons.append('Select at least one eligible cash account.')
    if any(a['balance_minor'] is None or a['as_of']!=iso(d) for a in selected):reasons.append('Confirm every eligible balance today.')
    if any(s[k]=='' for k in ('essentials_minor','buffer_minor','reserved_cash_minor')):reasons.append('Set essentials, buffer and reserved cash (zero is allowed).')
    if s['commitments_review_date']!=iso(d):reasons.append('Confirm today that all unpaid bills and StepPay commitments are entered.')
    if s['coverage_review_date']!=iso(d):reasons.append('Confirm today that eligible balances are available cash and all spending commitments are accounted for.')
    next_pay=wed(d)+timedelta(days=7) # Wednesday itself starts a new cycle; no unreceived wages included.
    owed=sum(r['remaining_minor'] for r in commitments if r['status']=='open' and r['due_date']<=iso(next_pay))
    cash=sum(a['balance_minor'] for a in selected) if selected and all(a['balance_minor'] is not None for a in selected) else None
    result={'estimate_minor':None,'eligible_cash_minor':cash,'unpaid_commitments_minor':owed,'next_payday':iso(next_pay),'reasons':reasons,'essentials_minor':None if s['essentials_minor']=='' else int(s['essentials_minor']),'buffer_minor':None if s['buffer_minor']=='' else int(s['buffer_minor']),'reserved_cash_minor':None if s['reserved_cash_minor']=='' else int(s['reserved_cash_minor'])}
    if not reasons:result['estimate_minor']=cash-owed-int(s['essentials_minor'])-int(s['buffer_minor'])-int(s['reserved_cash_minor'])
    return result
def recurring(c,d):
    rows=c.execute("""SELECT t.description,t.amount_minor,t.posted_date,ca.name category FROM transactions t JOIN categories ca ON ca.id=t.category_id
     WHERE t.kind='expense' AND ca.name IN ('Subscriptions','Bills') AND t.posted_date>=? AND t.posted_date<=? ORDER BY t.posted_date""",(iso(d-timedelta(days=150)),iso(d)))
    grouped=defaultdict(set)
    for r in rows:
        key=' '.join(re.sub(r'\b\d{4,}\b','',r['description'].casefold()).split())
        if key:grouped[(key,-r['amount_minor'],r['category'])].add(dt(r['posted_date']))
    result=[]
    for (name,amount,cat),dates in grouped.items():
        days=sorted(dates)
        if len(days)<3:continue
        gaps=[(b-a).days for a,b in zip(days[-4:],days[-3:])] if len(days)>=4 else [(b-a).days for a,b in zip(days,days[1:])]
        for frequency,low,high,step in [('weekly',6,8,7),('fortnightly',12,16,14),('monthly',26,33,30)]:
            if gaps and all(low<=x<=high for x in gaps):
                due=days[-1]+timedelta(days=step)
                result.append({'merchant':name,'amount_minor':amount,'category':cat,'frequency':frequency,'last_date':iso(days[-1]),'estimated_due':iso(due),'observations':len(days)})
                break
    return sorted(result,key=lambda r:r['estimated_due'])
def transfer_candidates(c):
    # Candidate pairs only; matching does not mutate data until user confirms.
    rows=[dict(r) for r in c.execute("""SELECT t.id,t.account_id,t.posted_date,t.amount_minor,t.description,a.label account,a.type FROM transactions t JOIN accounts a ON a.id=t.account_id
        WHERE t.kind='review' AND NOT EXISTS(SELECT 1 FROM transfer_pairs p WHERE p.negative_id=t.id OR p.positive_id=t.id)
        ORDER BY t.posted_date DESC,t.id DESC LIMIT 1000""")]
    positives=defaultdict(list)
    for r in rows:
        if r['amount_minor']>0:positives[r['amount_minor']].append(r)
    matches=[]
    for neg in rows:
        if neg['amount_minor']>=0:continue
        for pos in positives[-neg['amount_minor']]:
            if neg['account_id']==pos['account_id'] or abs((dt(neg['posted_date'])-dt(pos['posted_date'])).days)>3:continue
            text=(neg['description']+' '+pos['description']).lower()
            if not re.search(r'\b(transfer|repayment|steppay|step pay)\b',text):continue
            matches.append({'negative':neg,'positive':pos})
            if len(matches)>=50:return matches
    return matches
class Planning:
    def __init__(self,ledger):self.ledger=ledger;migrate(ledger)
    def view(self,d=None):
        d=d or today()
        with self.ledger.db() as c:
            c.execute('BEGIN')
            s=settings(c);summary=account_summary(c,d);commit=due_commitments(c,d)
            schedules,bill_costs=recurring_bills.schedules_view(c,commit)
            b=budgets(c,d,s);goals=[dict(r) for r in c.execute('SELECT * FROM goals ORDER BY id')]
            fy=date(d.year if d.month>=7 else d.year-1,7,1)
            weekly_start=wed(d);monthly_start=d.replace(day=1);history=[]
            for r in c.execute('SELECT DISTINCT as_of FROM balance_snapshots WHERE as_of<=? ORDER BY as_of DESC LIMIT 90',(iso(d),)):
                snapshot=account_summary(c,dt(r[0]))
                history.append({'date':r[0],'net_worth_minor':snapshot['net_worth_minor'],'known_net_worth_minor':snapshot['known_net_worth_minor'],'missing':len(snapshot['missing_accounts']),'oldest_as_of':snapshot['oldest_as_of']})
            safe=safe_to_spend(c,d,s,summary['balances'],commit)
            pay=forecast(c,d)
            emergency=None if s['essential_monthly_minor']=='' else int(s['essential_monthly_minor'])*int(s['emergency_months'])
            alerts=[{'type':'budget','text':f"{x['category']} · {x['period']} budget {x['status']}"} for x in b if x['status'] in ('warning','over')]
            alerts += [{'type':'bill','text':f"{x['label']} due {x['due_date']}"} for x in commit if x['status']=='open' and x['due_date']<=iso(d+timedelta(days=3))]
            valuation=current_estimated_worth(c,d,summary)
            return {'overview_partitions':overview_partitions(valuation),'as_of':iso(d),'settings':{k:s[k] for k in DEFAULTS},'cash_accounts':cash_accounts(c),'net_worth':summary,'current_valuation':valuation,'net_worth_history':list(reversed(history)),'safe_to_spend':safe,'payday':{'weekday':'Wednesday','next':safe['next_payday'],'days':(dt(safe['next_payday'])-d).days,'today':d.weekday()==2},'forecast':pay,'cash_flow_scenarios':projected_flows(d,pay,commit),'budgets':b,'goals':goals,'commitments':commit,'bill_schedules':schedules,'bill_costs':bill_costs,'recurring_candidates':recurring(c,d),'transfer_candidates':transfer_candidates(c),'transfer_pairs':[dict(r) for r in c.execute('SELECT p.*,n.description negative_description,q.description positive_description,n.amount_minor,n.posted_date FROM transfer_pairs p JOIN transactions n ON n.id=p.negative_id JOIN transactions q ON q.id=p.positive_id ORDER BY p.id DESC LIMIT 100')],'emergency_target_minor':emergency,'weekly':report(c,weekly_start,d+timedelta(days=1)),'monthly':report(c,monthly_start,d+timedelta(days=1)),'financial_year':report(c,fy,d+timedelta(days=1)),'alerts':alerts}
    def save_settings(self,b,d=None):
        d=d or today();anchor=b.get('fortnight_anchor','')
        if anchor:
            anchor=day(anchor)
            if dt(anchor).weekday()!=2:raise ValueError('Fortnight anchor must be a Wednesday.')
        def optional(k):
            v=b.get(k,'');return '' if v=='' or v is None else str(nonnegative(v))
        months=int(b.get('emergency_months',3));warn=int(b.get('budget_warn_pct',80))
        if not 1<=months<=24 or not 1<=warn<=100:raise ValueError('Invalid emergency fund months or alert percentage.')
        entries={'fortnight_anchor':anchor,'essentials_minor':optional('essentials'),'buffer_minor':optional('buffer'),'reserved_cash_minor':optional('reserved_cash'),'essential_monthly_minor':optional('essential_monthly'),'emergency_months':str(months),'budget_warn_pct':str(warn),'commitments_review_date':iso(d) if b.get('commitments_reviewed') is True else '', 'coverage_review_date':iso(d) if b.get('coverage_reviewed') is True else ''}
        ids=b.get('spendable_ids',[])
        if not isinstance(ids,list):raise ValueError('Select eligible accounts.')
        with self.ledger.db() as c:
            allowed={r['id'] for r in cash_accounts(c)}
            if not all(type(i)==int and i in allowed for i in ids):raise ValueError('Invalid eligible account.')
            c.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)',entries.items())
            c.executemany('INSERT OR REPLACE INTO planning_accounts VALUES(?,?)',[(i,int(i in ids)) for i in allowed])
    def budget(self,b):
        period=b['period']
        if period not in ('weekly','fortnightly','monthly'):raise ValueError('Invalid period.')
        amount=positive(b['amount'])
        with self.ledger.db() as c:
            cat=c.execute('SELECT id FROM categories WHERE name=?',(b['category'],)).fetchone()
            if not cat:raise ValueError('Invalid category.')
            c.execute('INSERT INTO budgets(category_id,period,amount_minor) VALUES(?,?,?) ON CONFLICT(category_id,period) DO UPDATE SET amount_minor=excluded.amount_minor',(cat[0],period,amount))
    def goal(self,b):
        name=label(b['label']);target=positive(b['target']);saved=nonnegative(b.get('saved',0));target_date=day(b['target_date']) if b.get('target_date') else None
        with self.ledger.db() as c:
            c.execute('INSERT INTO goals(label,target_minor,saved_minor,target_date) VALUES(?,?,?,?) ON CONFLICT(label) DO UPDATE SET target_minor=excluded.target_minor,saved_minor=excluded.saved_minor,target_date=excluded.target_date',(name,target,saved,target_date))
    def commitment(self,b,d=None):
        if b.get('frequency','once')!='once':
            with self.ledger.db() as c:
                c.execute('BEGIN IMMEDIATE');recurring_bills.save(c,b,d or today())
            return
        if b.get('schedule_id') or b.get('convert_id') or b.get('match_account') or b.get('match_description'):raise ValueError('Choose a recurring frequency for a schedule or automatic matching.')
        name=label(b['label']);kind=b['kind'];due=day(b['due_date']);amount=positive(b['amount'])
        if kind not in ('bill','subscription','steppay','other'):raise ValueError('Invalid commitment type.')
        with self.ledger.db() as c:
            if c.execute("SELECT 1 FROM bill_schedules WHERE label=? COLLATE NOCASE AND state IN ('active','paused')",(name,)).fetchone():raise ValueError('A recurring bill already uses this name.')
            if c.execute("SELECT 1 FROM commitments WHERE label=? AND kind=? AND due_date=? AND amount_minor=? AND status!='cancelled'",(name,kind,due,amount)).fetchone():raise ValueError('This commitment already exists.')
            c.execute('INSERT INTO commitments(label,kind,due_date,amount_minor) VALUES(?,?,?,?)',(name,kind,due,amount));c.execute("UPDATE settings SET value='' WHERE key IN ('commitments_review_date','coverage_review_date')")
    def pay(self,b,d=None):
        if isinstance(b['id'],str) and b['id'].startswith('r:'):
            with self.ledger.db() as c:
                c.execute('BEGIN IMMEDIATE');recurring_bills.override(c,b,d or today(),'pay')
            return
        paid=nonnegative(b['paid_total'])
        with self.ledger.db() as c:
            r=c.execute('SELECT * FROM commitments WHERE id=?',(b['id'],)).fetchone()
            if not r or r['status']=='cancelled' or paid>r['amount_minor']:raise ValueError('Invalid commitment or total paid.')
            status='paid' if paid==r['amount_minor'] else 'open'
            c.execute('UPDATE commitments SET paid_minor=?,status=? WHERE id=?',(paid,status,b['id']));c.execute("UPDATE settings SET value='' WHERE key IN ('commitments_review_date','coverage_review_date')")
    def schedule(self,b,d=None):
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if b['action']=='reset':recurring_bills.override(c,b,d or today(),'reset')
            elif b['action']=='matching':recurring_bills.update_matching(c,b)
            elif b['action'] in ('paused','cancelled'):recurring_bills.close(c,b['id'],b['action'],d or today())
            else:raise ValueError('Invalid schedule action.')
    def remove(self,b,d=None):
        if b['table']=='commitments' and isinstance(b['id'],str) and b['id'].startswith('r:'):
            with self.ledger.db() as c:
                c.execute('BEGIN IMMEDIATE');recurring_bills.override(c,b,d or today(),'cancel')
            return
        table=b['table']
        if table not in ('budgets','goals','commitments'):raise ValueError('Invalid item type.')
        with self.ledger.db() as c:
            if table=='commitments':
                c.execute("UPDATE commitments SET status='cancelled' WHERE id=?",(b['id'],));c.execute("UPDATE settings SET value='' WHERE key IN ('commitments_review_date','coverage_review_date')")
            else:c.execute(f'DELETE FROM {table} WHERE id=?',(b['id'],))
    def pair(self,b):
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE')
            n=c.execute('SELECT * FROM transactions WHERE id=?',(b['negative_id'],)).fetchone();p=c.execute('SELECT * FROM transactions WHERE id=?',(b['positive_id'],)).fetchone()
            if not n or not p or n['kind']!='review' or p['kind']!='review' or n['amount_minor']>=0 or p['amount_minor']!=-n['amount_minor'] or n['account_id']==p['account_id'] or abs((dt(n['posted_date'])-dt(p['posted_date'])).days)>3:raise ValueError('Not a valid matching transfer.')
            if c.execute('SELECT 1 FROM transfer_pairs WHERE negative_id=? OR positive_id=?',(n['id'],p['id'])).fetchone():raise ValueError('Transfer already paired.')
            cat=c.execute("SELECT id FROM categories WHERE name='Transfers'").fetchone()[0]
            c.execute('INSERT INTO transfer_pairs(negative_id,positive_id) VALUES(?,?)',(n['id'],p['id']))
            c.execute("UPDATE transactions SET kind='transfer',category_id=? WHERE id IN (?,?)",(cat,n['id'],p['id']))
            c.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
    def unpair(self,b):
        with self.ledger.db() as c:
            r=c.execute('SELECT * FROM transfer_pairs WHERE id=?',(b['id'],)).fetchone()
            if not r:raise ValueError('Transfer pair not found.')
            c.execute('DELETE FROM transfer_pairs WHERE id=?',(b['id'],));c.execute("UPDATE transactions SET kind='review' WHERE id IN (?,?)",(r['negative_id'],r['positive_id']))
            c.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
