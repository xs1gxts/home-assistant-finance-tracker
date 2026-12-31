"""Opt-in, local Home Assistant Core bridge. Never forwards ledger rows or account names."""
import json, os, threading, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
from ledger import money
from planning import wed

BRISBANE=timezone(timedelta(hours=10))
SOURCE='finance_tracker_local_v1'
GROCERY_ENTITY='sensor.grocery_tracker_basket_estimate'
GROCERY_SOURCE='grocery_tracker_basket_v1'
PREFIX='sensor.finance_tracker_'
BOOL_PREFIX='binary_sensor.finance_tracker_'
EVENT='finance_tracker_reminder'
COUNTS={'days_until_payday':'Days until payday','budget_warnings':'Budget warnings','over_budget':'Over-budget categories','bills_due':'Bills due within three days','overdue_bills':'Overdue bills','steppay_due':'StepPay instalments due','transactions_to_review':'Transactions to review'}
AMOUNTS={'safe_to_spend':'Estimated safe to spend','net_worth':'Recorded net worth','weekly_income':'Recorded weekly income','weekly_expenses':'Recorded weekly net expenses'}
BINARY={'payday_today':'Payday today','safe_to_spend_ready':'Safe-to-spend estimate available'}
ALL_IDS={*(PREFIX+k for k in COUNTS),*(PREFIX+k for k in AMOUNTS),*(BOOL_PREFIX+k for k in BINARY),PREFIX+'last_sync'}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
class Core:
    def __init__(self,token):self.token=token;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,method,path,body=None):
        if not self.token:raise RuntimeError('Core access token unavailable.')
        # The client is used solely with fixed routes below; never accept a caller-supplied URL.
        req=urllib.request.Request('http://supervisor/core/api/'+path,data=json.dumps(body).encode() if body is not None else None,method=method,headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
        try:
            with self.opener.open(req,timeout=5) as r:
                raw=r.read(262145)
                if len(raw)>262144:raise RuntimeError('Core response too large.')
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if method in ('GET','DELETE') and e.code==404:return None
            raise RuntimeError('Core API request failed.') from None
def sensor(state,name,unit=None,extra=None):
    attrs={'friendly_name':'Finance · '+name,'finance_tracker_source':SOURCE}
    if unit:attrs['unit_of_measurement']=unit
    if extra:attrs.update(extra)
    return {'state':'unavailable' if state is None else str(state),'attributes':attrs}
def decimal_state(cents):
    if cents is None:return None
    sign='-' if cents<0 else ''
    return f'{sign}{abs(cents)//100}.{abs(cents)%100:02d}'
def derive(p,stats,when,amounts=False):
    day=when.date().isoformat();limit=(when.date()+timedelta(days=3)).isoformat()
    due=[c for c in p['commitments'] if c['status']=='open' and c['due_date']<=limit]
    counts={'days_until_payday':0 if p['payday']['today'] else p['payday']['days'],
      'budget_warnings':sum(b['status']=='warning' for b in p['budgets']),
      'over_budget':sum(b['status']=='over' for b in p['budgets']),
      'bills_due':len(due),'overdue_bills':sum(c['due_date']<day for c in due),
      'steppay_due':sum(c['kind']=='steppay' for c in due),'transactions_to_review':stats['review']}
    states={PREFIX+k:sensor(v,COUNTS[k],'d' if k=='days_until_payday' else None) for k,v in counts.items()}
    states[BOOL_PREFIX+'payday_today']=sensor('on' if p['payday']['today'] else 'off',BINARY['payday_today'])
    states[BOOL_PREFIX+'safe_to_spend_ready']=sensor('on' if p['safe_to_spend']['estimate_minor'] is not None else 'off',BINARY['safe_to_spend_ready'])
    if amounts:
        values={'safe_to_spend':p['safe_to_spend']['estimate_minor'],'net_worth':p['net_worth']['net_worth_minor'],
          'weekly_income':p['weekly']['income_minor'] if p['weekly']['transaction_count'] else None,
          'weekly_expenses':p['weekly']['net_expenses_minor'] if p['weekly']['transaction_count'] else None}
        for k,v in values.items():
            attr={'as_of':day,'estimate':k=='safe_to_spend','recorded_data_only':True}
            if k=='net_worth':attr['oldest_balance_as_of']=p['net_worth']['oldest_as_of']
            states[PREFIX+k]=sensor(decimal_state(v),AMOUNTS[k],'AUD',attr)
    return states,counts
def reasons_for(counts,p,when,imports_today):
    reasons=[]
    if counts['over_budget'] or counts['budget_warnings']:reasons.append('budget_review')
    if counts['bills_due']:reasons.append('payment_review')
    if counts['transactions_to_review']:reasons.append('transaction_review')
    if p['payday']['today'] and not imports_today:reasons.append('weekly_import')
    return reasons
def grocery_result(obj,when):
    fallback={'status':'No fresh, complete grocery estimate available.','amount_minor':None,'checked_at':None}
    try:
        a=obj['attributes'];v=obj['state']
        if a.get('grocery_tracker_source')!=GROCERY_SOURCE or a.get('unit_of_measurement')!='AUD' or a.get('complete') is not True:return fallback
        checked=datetime.fromisoformat(a['checked_at'])
        if checked.tzinfo is None or not timedelta(0)<=when-checked<=timedelta(minutes=30):return fallback
        cents=money(v)
        if cents<0:return fallback
        return {'status':'Complete remaining basket estimate from Grocery Tracker.','amount_minor':cents,'checked_at':checked.isoformat()}
    except (ValueError,KeyError,TypeError,AttributeError):return fallback
class Bridge:
    def __init__(self,ledger,planning,core,config):
        self.ledger=ledger;self.planning=planning;self.core=core;self.config=config
        self.lock=threading.Lock();self.status_lock=threading.Lock()
        self.file=ledger.path.parent/'ha_bridge_state.json'
        try:self.persist=json.loads(self.file.read_text())
        except (OSError,ValueError):self.persist={}
        if not isinstance(self.persist,dict):self.persist={}
        self.status={'state':'Waiting for first check','last_success':None,'grocery':{'status':'Disabled','amount_minor':None,'checked_at':None}}
    def flag(self,k):return self.config.get(k) is True
    def save(self):
        temp=self.file.with_suffix('.tmp');temp.write_text(json.dumps(self.persist),encoding='utf-8');os.replace(temp,self.file)
    def view(self):
        with self.status_lock:result=dict(self.status,enabled=self.flag('ha_publish_sensors'),reminders=self.flag('ha_reminders'),amounts=self.flag('ha_publish_sensors') and self.flag('ha_share_amounts'),grocery_enabled=self.flag('ha_grocery_bridge'),reminder_hour=self.config.get('ha_reminder_hour',9))
        g=result['grocery']
        if g.get('checked_at') and datetime.now(timezone.utc)-datetime.fromisoformat(g['checked_at'])>timedelta(minutes=30):result['grocery']={'status':'Grocery estimate is stale.','amount_minor':None,'checked_at':None}
        return result
    def update_status(self,**kwargs):
        with self.status_lock:self.status.update(kwargs)
    def own(self,eid):
        old=self.core.request('GET','states/'+eid)
        if old is None:return None
        if not isinstance(old,dict) or old.get('attributes',{}).get('finance_tracker_source')!=SOURCE:raise RuntimeError('Sensor name collision; existing entity left unchanged.')
        return old
    def publish(self,eid,body):
        self.own(eid);self.core.request('POST','states/'+eid,body)
    def cleanup(self,target):
        # Only delete states marked with our source. Never delete another integration's entity.
        for eid in sorted(set(target)&ALL_IDS):
            try:
                if self.own(eid) is not None:self.core.request('DELETE','states/'+eid)
            except RuntimeError as e:
                if 'collision' in str(e):continue
                raise
    def run_once(self,when=None):
        if not self.lock.acquire(blocking=False):return False
        try:
            when=when or datetime.now(BRISBANE);when=when.astimezone(BRISBANE)
            pub=self.flag('ha_publish_sensors');rem=self.flag('ha_reminders');gr=self.flag('ha_grocery_bridge');amounts=pub and self.flag('ha_share_amounts')
            previous=set(self.persist.get('published',[]))
            if not(pub or rem or gr or previous):
                self.update_status(state='Disabled');return True
            if pub or rem:
                p=self.planning.view(when.date());stats=self.ledger.stats()
                states,counts=derive(p,stats,when,amounts)
            else:states={};counts={}
            desired=set(states) if pub else set()
            if pub:desired.add(PREFIX+'last_sync')
            # Persist intended targets before sending, so a partial run can still clean them up.
            if previous|desired:self.persist['published']=sorted(previous|desired);self.save()
            self.cleanup(previous-desired)
            if pub:
                for eid,body in states.items():self.publish(eid,body)
                self.publish(PREFIX+'last_sync',sensor(when.isoformat(),'Last successful sensor sync',extra={'device_class':'timestamp'}))
            self.persist['published']=sorted(desired);self.save()
            if rem:
                day=when.date().isoformat()
                hour=self.config.get('ha_reminder_hour',9)
                if type(hour)!=int or not 0<=hour<=23:hour=9
                with self.ledger.db() as c:
                    # import time is UTC; convert local-day start to UTC.
                    start=when.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat()
                    imported=bool(c.execute('SELECT 1 FROM imports WHERE imported_at>=? LIMIT 1',(start,)).fetchone())
                kinds=reasons_for(counts,p,when,imported)
                if when.hour>=hour and kinds and self.persist.get('event_day')!=day:
                    # At-most-once attempt per Brisbane day; on ambiguous delivery avoid repeated push.
                    self.persist['event_day']=day;self.save()
                    payload={'title':'Finance reminder','message':'Open your Finance dashboard to review your outstanding tasks.','date':day}
                    self.core.request('POST','events/'+EVENT,payload)
                    self.persist['last_event_success']=day;self.save()
                if when.hour>=hour and kinds and self.persist.get('notification_day')!=day:
                    self.persist['notification_day']=day;self.save()
                    self.core.request('POST','services/persistent_notification/create',{'title':'Finance reminder','message':'Open your Finance dashboard to review your outstanding tasks.','notification_id':'finance_tracker_daily_review'})
                    self.persist['last_notification_success']=day;self.save()
            if gr:
                result=grocery_result(self.core.request('GET','states/'+GROCERY_ENTITY),when)
            else:result={'status':'Disabled','amount_minor':None,'checked_at':None}
            self.update_status(state='Connected' if pub or rem or gr else 'Disabled',last_success=when.isoformat(),grocery=result,notification_attempt=self.persist.get('notification_day'),event_attempt=self.persist.get('event_day'),last_notification_success=self.persist.get('last_notification_success'),last_event_success=self.persist.get('last_event_success'))
            return True
        except Exception:
            self.update_status(state='Connection or publishing failed; check Core is running and entity names are unused.',grocery={'status':'Unavailable: integration check failed.','amount_minor':None,'checked_at':None})
            return False
        finally:self.lock.release()
    def loop(self):
        import time
        while True:
            self.run_once();time.sleep(300)
