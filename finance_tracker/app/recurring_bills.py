"""Calendar-based bill schedules and read-only matching to imported posted expenses.

Occurrences are derived from calendar schedule revisions; only explicit overrides
are stored. No synthetic bank transactions or balance changes are ever made.
"""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from ledger import day, money

FREQUENCIES = {'weekly': 52, 'fortnightly': 26, 'monthly': 12, 'quarterly': 4, 'yearly': 1}
MATCH_MODES = ('exact','contains','starts_with')
MODE_COLUMN = "match_mode TEXT NOT NULL DEFAULT 'exact' CHECK(match_mode IN ('exact','contains','starts_with'))"

SCHEMA = """
CREATE TABLE IF NOT EXISTS bill_schedules(
 id INTEGER PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('bill','subscription','other')),
 anchor TEXT NOT NULL, frequency TEXT NOT NULL CHECK(frequency IN ('weekly','fortnightly','monthly','quarterly','yearly')),
 amount_minor INTEGER NOT NULL CHECK(amount_minor>0), match_account INTEGER REFERENCES accounts(id), match_description TEXT NOT NULL DEFAULT '',
 match_mode TEXT NOT NULL DEFAULT 'exact' CHECK(match_mode IN ('exact','contains','starts_with')),
 state TEXT NOT NULL DEFAULT 'active' CHECK(state IN ('active','paused','cancelled','replaced')), end_exclusive TEXT);
CREATE TABLE IF NOT EXISTS bill_overrides(
 schedule_id INTEGER NOT NULL REFERENCES bill_schedules(id), due_date TEXT NOT NULL,
 paid_minor INTEGER NOT NULL CHECK(paid_minor>=0), cancelled INTEGER NOT NULL CHECK(cancelled IN (0,1)),
 PRIMARY KEY(schedule_id,due_date));
"""
def normal(text):
    return ' '.join(text.casefold().split())

def migrate(c):
    # Additive migration; existing rules stay exact without rewriting any bills.
    if 'match_mode' not in {r['name'] for r in c.execute('PRAGMA table_info(bill_schedules)')}:
        c.execute('ALTER TABLE bill_schedules ADD COLUMN '+MODE_COLUMN)

def matches(description, pattern, mode):
    if not pattern:return False
    if mode=='exact':return description==pattern
    if mode=='contains':return pattern in description
    if mode=='starts_with':return description.startswith(pattern)
    return False

def matching_fields(c,b,kind):
    account=b.get('match_account') or None
    desc=normal(str(b.get('match_description') or ''))
    mode=b.get('match_mode','exact')
    if mode not in MATCH_MODES:raise ValueError('Choose a valid description matching method.')
    if bool(account)!=bool(desc) or len(desc)>1000:raise ValueError('Choose a payment account and enter a bank description, or leave both blank.')
    if account:
        if kind=='other':raise ValueError('Auto-match is only for bills and subscriptions.')
        account=int(account)
        if not c.execute("SELECT 1 FROM accounts WHERE id=? AND type IN ('cash','savings')",(account,)).fetchone():
            raise ValueError('Choose a cash or savings payment account.')
        if mode!='exact' and sum(ch.isalnum() for ch in desc)<6:
            raise ValueError('Use at least six letters or digits of a distinctive merchant description for partial matching.')
    return account,desc,mode if account else 'exact'

def occurrence(anchor, frequency, n):
    if frequency in ('weekly', 'fortnightly'):
        return anchor + timedelta(days=n*(7 if frequency=='weekly' else 14))
    months = n*{'monthly':1,'quarterly':3,'yearly':12}[frequency]
    year, month = divmod(anchor.year*12+anchor.month-1+months,12)
    return date(year,month+1,min(anchor.day,monthrange(year,month+1)[1]))

def dates(s, d):
    """All past occurrences, four-week forecast coverage and at least next due."""
    anchor=date.fromisoformat(s['anchor'])
    end=date.fromisoformat(s['end_exclusive']) if s['end_exclusive'] else None
    horizon=d+timedelta(days=35)
    n=0
    while True:
        due=occurrence(anchor,s['frequency'],n)
        if end and due>=end:break
        yield due
        if due>horizon:break
        n+=1

def rows(c,d,one_offs):
    schedules=[dict(r) for r in c.execute('SELECT * FROM bill_schedules ORDER BY id')]
    overrides={(r['schedule_id'],r['due_date']):dict(r) for r in c.execute('SELECT * FROM bill_overrides')}
    result=[]; matchable=[]
    for s in schedules:
        for due in dates(s,d):
            due_iso=due.isoformat()
            o=overrides.get((s['id'],due_iso))
            paid=o['paid_minor'] if o else 0
            status='cancelled' if o and o['cancelled'] else 'paid' if paid==s['amount_minor'] else 'open'
            r={'id':f"r:{s['id']}:{due_iso}",'schedule_id':s['id'],'label':s['label'],'kind':s['kind'],
               'frequency':s['frequency'],'due_date':due_iso,'amount_minor':s['amount_minor'],'paid_minor':paid,
               'remaining_minor':s['amount_minor']-paid,'status':status,'manual_override':o is not None,'matched_transaction_id':None}
            result.append(r)
            if s['match_account'] and due<=d+timedelta(days=2):
                matchable.append((s,r,due))
    # Only opted-in, uniquely attributable imported expense matches.
    # Include overridden/cancelled rows as blockers, so a transaction cannot
    # silently migrate to a different occurrence when the user overrides it.
    candidates=defaultdict(list); reverse=defaultdict(list)
    if matchable:
        first=min(x[2] for x in matchable)-timedelta(days=2)
        tx_by_key=defaultdict(list)
        for t in c.execute("""SELECT t.id,t.account_id,t.posted_date,t.amount_minor,t.description,ca.name category
            FROM transactions t JOIN categories ca ON ca.id=t.category_id
            WHERE t.source IN ('openfeed','netbank_csv','redbark') AND t.kind='expense'
            AND t.posted_date BETWEEN ? AND ? AND ca.name IN ('Bills','Subscriptions')""",(first.isoformat(),d.isoformat())):
            tx_by_key[(t['account_id'],-t['amount_minor'],t['category'])].append(dict(t,normalized_description=normal(t['description'])))
        for s,r,due in matchable:
            category='Subscriptions' if s['kind']=='subscription' else 'Bills'
            for t in tx_by_key[(s['match_account'],s['amount_minor'],category)]:
                if not matches(t['normalized_description'],s['match_description'],s['match_mode']):continue
                posted=date.fromisoformat(t['posted_date'])
                if abs((posted-due).days)>2:continue
                # An overlapping standalone bill may have been paid manually.
                if any(x['status']!='cancelled' and x['amount_minor']==r['amount_minor'] and
                       abs((date.fromisoformat(x['due_date'])-posted).days)<=2 and
                       (normal(x['label'])==normal(r['label']) or normal(x['label'])==s['match_description'] or
                        (s['match_mode']!='exact' and sum(ch.isalnum() for ch in normal(x['label']))>=6 and normal(x['label']) in t['normalized_description']))
                       for x in one_offs):continue
                candidates[r['id']].append(t);reverse[t['id']].append(r['id'])
        for _,r,_ in matchable:
            found=candidates[r['id']]
            if not r['manual_override'] and len(found)==1 and len(reverse[found[0]['id']])==1:
                r.update(status='paid',paid_minor=r['amount_minor'],remaining_minor=0,matched_transaction_id=found[0]['id'],matched_date=found[0]['posted_date'])
            elif not r['manual_override'] and found:r['match_ambiguous']=True
    for r in result:r['overdue']=r['status']=='open' and r['due_date']<d.isoformat()
    return result

def invalidate(c):
    c.execute("UPDATE settings SET value='' WHERE key IN ('commitments_review_date','coverage_review_date')")

def save(c,b,d):
    name=str(b['label']).strip();kind=b['kind'];freq=b['frequency'];anchor=date.fromisoformat(day(b['due_date']));amount=money(b['amount'])
    if not name or len(name)>100 or kind not in ('bill','subscription','other') or freq not in FREQUENCIES or amount<=0:
        raise ValueError('Enter a valid recurring bill (not StepPay).')
    if not d-timedelta(days=366)<=anchor<=d+timedelta(days=366*5):
        raise ValueError('First due date must be within the past year or next five years.')
    account,desc,mode=matching_fields(c,b,kind)
    edit=b.get('schedule_id');convert=b.get('convert_id')
    if edit and convert:raise ValueError('Choose edit or conversion, not both.')
    if edit:
        old=c.execute("SELECT * FROM bill_schedules WHERE id=? AND state IN ('active','paused')",(edit,)).fetchone()
        if not old:raise ValueError('Schedule is no longer editable.')
        if anchor<=d:raise ValueError('Revised schedule must start tomorrow or later; existing due bills are retained.')
    if c.execute("SELECT 1 FROM bill_schedules WHERE label=? COLLATE NOCASE AND state IN ('active','paused') AND id!=?",(name,edit or 0)).fetchone():
        raise ValueError('A recurring schedule with this name already exists.')
    if convert:
        old=c.execute("SELECT * FROM commitments WHERE id=? AND status='open' AND paid_minor=0 AND kind IN ('bill','subscription','other')",(convert,)).fetchone()
        if not old or (old['label'],old['kind'],old['due_date'],old['amount_minor'])!=(name,kind,anchor.isoformat(),amount):
            raise ValueError('To convert an unpaid bill, keep its name, type, due date and amount unchanged.')
    if c.execute("SELECT 1 FROM commitments WHERE label=? COLLATE NOCASE AND status='open' AND id!=?",(name,convert or 0)).fetchone():
        raise ValueError('An unpaid standalone bill has this name. Convert it or review/cancel it first.')
    if edit:
        close(c,edit,'replaced',d)
    if convert:
        c.execute("UPDATE commitments SET status='cancelled' WHERE id=?",(convert,))
    c.execute("INSERT INTO bill_schedules(label,kind,anchor,frequency,amount_minor,match_account,match_description,match_mode) VALUES(?,?,?,?,?,?,?,?)",
              (name,kind,anchor.isoformat(),freq,amount,account,desc,mode))
    invalidate(c)

def update_matching(c,b):
    if b.get('acknowledge') is not True:raise ValueError('Confirm that automatic matches will be recalculated.')
    s=c.execute("SELECT * FROM bill_schedules WHERE id=? AND state IN ('active','paused')",(b['id'],)).fetchone()
    if not s:raise ValueError('Schedule not found or no longer editable.')
    account,desc,mode=matching_fields(c,b,s['kind'])
    c.execute('UPDATE bill_schedules SET match_account=?,match_description=?,match_mode=? WHERE id=?',(account,desc,mode,s['id']))
    invalidate(c)

def close(c,sid,state,d):
    sid=int(sid)
    s=c.execute("SELECT * FROM bill_schedules WHERE id=? AND state IN ('active','paused')",(sid,)).fetchone()
    if not s:raise ValueError('Schedule not found or already closed.')
    if state not in ('paused','cancelled','replaced'):raise ValueError('Invalid schedule action.')
    cutoff=(d+timedelta(days=1)).isoformat()
    # Preserve future occurrences explicitly paid/cancelled by the user.
    last=c.execute("SELECT MAX(due_date) FROM bill_overrides WHERE schedule_id=?",(sid,)).fetchone()[0]
    if last and last>=cutoff:raise ValueError('Review/reset future payment overrides before changing this schedule.')
    # Preserve early auto-matched future occurrence, so the posted payment is not forgotten.
    one_offs=[dict(r) for r in c.execute('SELECT * FROM commitments')]
    if any(r['schedule_id']==sid and r['due_date']>=cutoff and r['matched_transaction_id'] for r in rows(c,d,one_offs)):
        raise ValueError('An early payment is matched to a future occurrence. Wait until its due date before changing this schedule.')
    if s['end_exclusive']:cutoff=min(cutoff,s['end_exclusive'])
    c.execute('UPDATE bill_schedules SET state=?,end_exclusive=? WHERE id=?',(state,cutoff,sid))
    invalidate(c)

def override(c,b,d,action):
    # Only generated occurrence IDs are accepted, including the next future bill.
    rid=b['id']
    if not isinstance(rid,str) or not rid.startswith('r:'):raise ValueError('Invalid recurring occurrence.')
    existing=[dict(r) for r in c.execute('SELECT * FROM commitments')]
    r=next((r for r in rows(c,d,existing) if r['id']==rid),None)
    if not r:raise ValueError('Recurring occurrence not found.')
    if action=='reset':
        c.execute('DELETE FROM bill_overrides WHERE schedule_id=? AND due_date=?',(r['schedule_id'],r['due_date']))
    else:
        if r['status']=='cancelled':raise ValueError('Restore this occurrence first.')
        paid=money(b['paid_total']) if action=='pay' else r['paid_minor']
        if not 0<=paid<=r['amount_minor']:raise ValueError('Invalid total paid.')
        c.execute('INSERT OR REPLACE INTO bill_overrides VALUES(?,?,?,?)',(r['schedule_id'],r['due_date'],paid,int(action=='cancel')))
    invalidate(c)

def schedules_view(c,occurrences):
    schedules=[dict(r) for r in c.execute("SELECT * FROM bill_schedules WHERE state IN ('active','paused') ORDER BY label,id")]
    annual=0
    for s in schedules:
        pending=[r['due_date'] for r in occurrences if r.get('schedule_id')==s['id'] and r['status']=='open']
        s['next_unpaid']=min(pending,default=None)
        if s['state']=='active':annual+=s['amount_minor']*FREQUENCIES[s['frequency']]
    return schedules,{'annual_minor':annual,'monthly_minor':(annual+6)//12,'weekly_minor':(annual+26)//52}
