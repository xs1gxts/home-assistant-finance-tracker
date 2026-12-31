"""Local, explainable historical analysis; no account credentials or external requests."""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import json, re
from statistics import median
from planning import today, wed, iso, dt, nonnegative, settings, budgets, due_commitments, account_summary, safe_to_spend

SCHEMA = """
CREATE TABLE IF NOT EXISTS insight_coverage(week TEXT PRIMARY KEY, fingerprint TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS insight_goal_plan(goal_id INTEGER PRIMARY KEY REFERENCES goals(id) ON DELETE CASCADE, weekly_minor INTEGER NOT NULL CHECK(weekly_minor>=0));
CREATE TABLE IF NOT EXISTS insight_options(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
"""
def digest(account_ids, rows):
    return sha256(json.dumps([account_ids,[list(r.values()) for r in rows]],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def sample(c,d):
    """Eight completed Wednesday–Tuesday weeks. Empty isn't confirmed zero."""
    end=wed(d);start=end-timedelta(days=56)
    ids=[r[0] for r in c.execute("SELECT id FROM accounts WHERE type IN ('cash','savings') ORDER BY id")]
    by=defaultdict(list)
    for r in c.execute("""SELECT t.id,t.account_id,t.posted_date,t.amount_minor,t.kind,t.description,ca.name category
        FROM transactions t JOIN accounts a ON a.id=t.account_id JOIN categories ca ON ca.id=t.category_id
        WHERE a.type IN ('cash','savings') AND t.posted_date>=? AND t.posted_date<? ORDER BY t.id""",(iso(start),iso(end))):
        by[iso(wed(dt(r['posted_date'])))].append(dict(r))
    checks=dict(c.execute('SELECT week,fingerprint FROM insight_coverage'))
    out=[]
    for i in range(8):
        w=iso(start+timedelta(days=7*i)); rows=by[w];fp=digest(ids,rows)
        pay=sum(r['amount_minor'] for r in rows if r['kind']=='income' and r['category']=='Income')
        categories=defaultdict(int)
        for r in rows:
            if r['kind'] in ('expense','refund'):categories[r['category']]-=r['amount_minor']
        review=sum(r['kind']=='review' for r in rows)
        out.append({'week':w,'end':iso(dt(w)+timedelta(days=6)),'records':len(rows),'review':review,'fingerprint':fp,'confirmed':bool(ids) and not review and checks.get(w)==fp,'changed':w in checks and checks[w]!=fp,'pay_minor':pay,'spend_minor':sum(categories.values()),'categories':dict(categories)})
    return out
def anomalies(c,d):
    """Recent outlier candidates versus earlier transactions in the same category."""
    start=d-timedelta(days=69);cut=d-timedelta(days=13)
    hist=defaultdict(list);recent=[]
    for r in c.execute("""SELECT t.id,t.posted_date,t.description,-t.amount_minor amount_minor,ca.name category,a.label account
        FROM transactions t JOIN categories ca ON ca.id=t.category_id JOIN accounts a ON a.id=t.account_id
        WHERE a.type IN ('cash','savings') AND t.kind='expense' AND t.amount_minor<0
        AND t.posted_date>=? AND t.posted_date<=? ORDER BY t.posted_date,t.id""",(iso(start),iso(d))):
        r=dict(r)
        if r['posted_date']<iso(cut):hist[r['category']].append(r['amount_minor'])
        else:recent.append(r)
    result=[]
    for r in recent:
        baseline=hist[r['category']]
        if len(baseline)<5:continue
        med=int(median(baseline))
        if r['amount_minor']>=2*med and r['amount_minor']-med>=2500:
            result.append({**r,'median_minor':med,'sample_count':len(baseline),'difference_minor':r['amount_minor']-med})
    return sorted(result,key=lambda x:(-x['difference_minor'],x['id']))[:50]
def subscriptions(c,d):
    """Observed subscription charges, not promises of future debits."""
    start=wed(d)-timedelta(days=56);end=wed(d)
    groups=defaultdict(list)
    for r in c.execute("""SELECT t.description,t.posted_date,t.amount_minor FROM transactions t
        JOIN accounts a ON a.id=t.account_id JOIN categories ca ON ca.id=t.category_id
        WHERE a.type IN ('cash','savings') AND ca.name='Subscriptions' AND t.kind IN ('expense','refund')
        AND t.posted_date>=? AND t.posted_date<? ORDER BY t.posted_date,t.id""",(iso(start),iso(end))):
        key=' '.join(re.sub(r'\b\d{4,}\b','',r['description'].casefold()).split()) or r['description']
        groups[key].append(dict(r))
    out=[]
    for name,rows in groups.items():
        charges=[-r['amount_minor'] for r in rows if r['amount_minor']<0]
        out.append({'merchant':name,'total_minor':-sum(r['amount_minor'] for r in rows),'charges':len(charges),
                    'last_charge_minor':charges[-1] if charges else None,'previous_charge_minor':charges[-2] if len(charges)>1 else None,
                    'last_record':rows[-1]['posted_date']})
    return sorted(out,key=lambda r:-r['total_minor'])[:100]
def trends(weeks):
    before,after=weeks[:4],weeks[4:]
    cats=sorted({k for w in weeks for k in w['categories']})
    confirmed=all(w['confirmed'] for w in weeks)
    result=[]
    for k in cats:
        a=sum(w['categories'].get(k,0) for w in before);b=sum(w['categories'].get(k,0) for w in after)
        result.append({'category':k,'previous_minor':a,'recent_minor':b,'change_minor':b-a if confirmed else None})
    return sorted(result,key=lambda r:-abs(r['recent_minor']))
def scenarios(d,weeks,commitments,ordinary):
    # Use consecutive recent confirmed weeks. Zero wage is a valid observation only after confirmation.
    recent=[]
    for w in reversed(weeks):
        if not w['confirmed']:break
        recent.append(w['pay_minor'])
    pay=[min(recent),int(median(recent)),max(recent)] if len(recent)>=4 else None
    # Cash-flow estimates explicitly separate baseline ordinary spending from entered commitments.
    # Start today; no hypothetical wage during the current incomplete cycle.
    nxt=wed(d)+timedelta(days=7)
    intervals=[(d,nxt,False)]+[(nxt+timedelta(days=7*i),nxt+timedelta(days=7*(i+1)),True) for i in range(4)]
    result=[]
    for start,end,full in intervals:
        due=sum(r['remaining_minor'] for r in commitments if r['status']=='open' and r['due_date']<iso(end) and (start==d or r['due_date']>=iso(start)))
        # upcoming commitment buckets include overdue in first period, never again
        spend=None if ordinary is None else (ordinary*(end-start).days+6)//7
        values=None if spend is None or (full and pay is None) else [x-due-spend for x in (pay if full else [0,0,0])]
        result.append({'start':iso(start),'end':iso(end-timedelta(days=1)),'known_due_minor':due,'ordinary_minor':spend,'net_minor':values,'includes_projected_pay':full})
    return {'sample_weeks':len(recent),'pay_minor':pay,'periods':result}
class Insights:
    def __init__(self,ledger):
        self.ledger=ledger
        with ledger.db() as c:c.executescript(SCHEMA)
    def confirm(self,b,d=None):
        d=d or today(); chosen=b.get('weeks')
        if not isinstance(chosen,list) or len(chosen)>8 or not all(isinstance(x,str) for x in chosen):raise ValueError('Choose completed weeks.')
        with self.ledger.db() as c:
            c.execute('BEGIN IMMEDIATE')
            current={w['week']:w for w in sample(c,d)}
            if any(w not in current or current[w]['review'] for w in chosen):raise ValueError('Only completed weeks with no pending review can be confirmed.')
            if chosen and b.get('confirmed') is not True:raise ValueError('Confirm complete cash and savings account records.')
            fingerprints=b.get('fingerprints',{})
            if not isinstance(fingerprints,dict) or any(fingerprints.get(w)!=current[w]['fingerprint'] for w in chosen):raise ValueError('Records changed. Refresh Insights and review again.')
            c.execute('DELETE FROM insight_coverage')
            c.executemany('INSERT INTO insight_coverage VALUES(?,?)',[(w,current[w]['fingerprint']) for w in set(chosen)])
        return {'ok':True}
    def ordinary(self,b):
        value=b.get('weekly','')
        with self.ledger.db() as c:
            if value=='':c.execute("DELETE FROM insight_options WHERE key='ordinary'")
            else:c.execute("INSERT OR REPLACE INTO insight_options VALUES('ordinary',?)",(nonnegative(value),))
        return {'ok':True}
    def goal(self,b):
        with self.ledger.db() as c:
            gid=b['id']
            if not c.execute('SELECT 1 FROM goals WHERE id=?',(gid,)).fetchone():raise ValueError('Unknown goal.')
            if b.get('weekly','')=='':c.execute('DELETE FROM insight_goal_plan WHERE goal_id=?',(gid,))
            else:c.execute('INSERT OR REPLACE INTO insight_goal_plan VALUES(?,?)',(gid,nonnegative(b['weekly'])))
        return {'ok':True}
    def view(self,d=None):
        d=d or today()
        with self.ledger.db() as c:
            c.execute('BEGIN')
            weeks=sample(c,d);s=settings(c);commit=due_commitments(c,d)
            ordinary=dict(c.execute('SELECT key,value FROM insight_options')).get('ordinary')
            forecast=scenarios(d,weeks,commit,ordinary)
            pacing=[]
            for b in budgets(c,d,s):
                if b['start'] is None:continue
                days=(dt(b['end_exclusive'])-dt(b['start'])).days
                elapsed=(d-dt(b['start'])).days+1
                expected=b['amount_minor']*elapsed//days
                pacing.append({'category':b['category'],'period':b['period'],'spent_minor':b['spent_minor'],'paced_minor':expected,'budget_minor':b['amount_minor'],'days_remaining':days-elapsed,'review_count':b['review_count']})
            goals=[]
            for r in c.execute('SELECT g.*,p.weekly_minor FROM goals g LEFT JOIN insight_goal_plan p ON p.goal_id=g.id ORDER BY g.id'):
                g=dict(r);remaining=max(0,g['target_minor']-g['saved_minor']);weekly=g['weekly_minor']
                count=0 if remaining==0 else (remaining+weekly-1)//weekly if weekly else None
                # Bound calendar conversion; retain week count if beyond usable date range.
                projected=iso(wed(d)+timedelta(days=7*count)) if count is not None and 0<count<=5200 else iso(d) if count==0 else None
                goals.append({**g,'remaining_minor':remaining,'weeks_to_goal':count,'projected_date':projected})
            summary=account_summary(c,d)
            safe=safe_to_spend(c,d,s,summary['balances'],commit)
            return {'as_of':iso(d),'weeks':weeks,'trends':trends(weeks),'all_weeks_confirmed':all(w['confirmed'] for w in weeks),
                    'outliers':anomalies(c,d),'subscriptions':subscriptions(c,d),'ordinary_weekly_minor':ordinary,'forecast':forecast,'pacing':pacing,'goals':goals,
                    'indicators':{'confirmed_weeks':sum(w['confirmed'] for w in weeks),'review_count':sum(w['review'] for w in weeks),'overdue_count':sum(r['overdue'] for r in commit),'missing_balances':len(summary['missing_accounts']),'safe_to_spend_ready':safe['estimate_minor'] is not None}}
