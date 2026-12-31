"""Optional Grocery Tracker v0.2 companion. Publish only complete basket aggregate."""
import json, os, threading, time, urllib.request, urllib.error
from datetime import datetime, timezone
ENTITY='sensor.grocery_tracker_basket_estimate'
SOURCE='grocery_tracker_basket_v1'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def payload(data,when=None):
    # state() is from the existing grocery tracker; its compare_basket already excludes stale prices.
    when=when or datetime.now(timezone.utc)
    lines=data['basket'];c=data['comparison'];active=sum(not r['purchased'] for r in lines)
    total=c.get('combined')
    complete=bool(active and type(total)==int and 0<=total<=100_000_000 and not c.get('missing'))
    value=f'{total//100}.{total%100:02d}' if complete else 'unavailable'
    return {'state':value,'attributes':{'friendly_name':'Grocery Tracker remaining basket estimate','unit_of_measurement':'AUD','grocery_tracker_source':SOURCE,'complete':complete,'checked_at':when.isoformat()}}
def start(state_function):
    def run():
        token=os.getenv('SUPERVISOR_TOKEN','')
        if not token:return
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        url='http://supervisor/core/api/states/'+ENTITY
        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
        def write(body):
            try:
                with opener.open(urllib.request.Request(url,headers=headers),timeout=5) as r:old=json.loads(r.read(32768))
                if old.get('attributes',{}).get('grocery_tracker_source')!=SOURCE:return
            except urllib.error.HTTPError as e:
                if e.code!=404:raise
            with opener.open(urllib.request.Request(url,data=json.dumps(body).encode(),headers=headers,method='POST'),timeout=5):pass
        while True:
            try:
                try:body=payload(state_function())
                except Exception:body={'state':'unavailable','attributes':{'friendly_name':'Grocery Tracker remaining basket estimate','unit_of_measurement':'AUD','grocery_tracker_source':SOURCE,'complete':False,'checked_at':datetime.now(timezone.utc).isoformat()}}
                write(body)
            except Exception:print('Optional finance basket bridge unavailable; will retry.',flush=True)
            time.sleep(900)
    threading.Thread(target=run,daemon=True,name='finance-basket-bridge').start()
