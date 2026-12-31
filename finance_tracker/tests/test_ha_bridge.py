import sys,tempfile,unittest,json
from pathlib import Path
from datetime import datetime,timedelta
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'));sys.path.insert(0,str(ROOT/'optional_grocery_bridge'))
from ledger import Ledger
from planning import Planning
from ha_bridge import Bridge,derive,grocery_result,BRISBANE,SOURCE,PREFIX,BOOL_PREFIX,GROCERY_ENTITY
from finance_basket_bridge import payload
WHEN=datetime(2026,12,30,10,0,tzinfo=BRISBANE)
class FakeCore:
    def __init__(self):self.states={};self.calls=[]
    def request(self,method,path,body=None):
        self.calls.append((method,path,body))
        if path.startswith('states/'):
            eid=path[7:]
            if method=='GET':return self.states.get(eid)
            if method=='POST':self.states[eid]=body;return body
            if method=='DELETE':self.states.pop(eid,None)
        return {}
class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.ledger=Ledger(Path(self.tmp.name)/'finance.sqlite3');self.plan=Planning(self.ledger);self.core=FakeCore()
    def tearDown(self):self.tmp.cleanup()
    def bridge(self,**opts):return Bridge(self.ledger,self.plan,self.core,opts)
    def test_off_by_default(self):
        b=self.bridge();self.assertTrue(b.run_once(WHEN));self.assertEqual(self.core.calls,[]);self.assertEqual(b.view()['state'],'Disabled')
    def test_counts_no_amounts_no_names(self):
        self.ledger.manual(1,'2026-12-30','-33','SECRET merchant','Groceries','expense')
        self.plan.budget({'category':'Groceries','period':'weekly','amount':'30'})
        self.plan.commitment({'label':'SECRET bill','kind':'steppay','due_date':'2026-12-31','amount':'50'})
        b=self.bridge(ha_publish_sensors=True,ha_reminders=True)
        self.assertTrue(b.run_once(WHEN));self.assertEqual(self.core.states[PREFIX+'over_budget']['state'],'1')
        self.assertEqual(self.core.states[PREFIX+'steppay_due']['state'],'1')
        self.assertEqual(self.core.states[BOOL_PREFIX+'payday_today']['state'],'on')
        self.assertNotIn(PREFIX+'safe_to_spend',self.core.states)
        calls=json.dumps(self.core.calls);self.assertNotIn('SECRET',calls);self.assertNotIn('Smart Access',calls);self.assertNotIn('AUD',calls)
        self.assertEqual(sum(p=='events/finance_tracker_reminder' for _,p,_ in self.core.calls),1)
    def test_opt_in_amount_cleanup_restart(self):
        b=self.bridge(ha_publish_sensors=True,ha_share_amounts=True)
        self.assertTrue(b.run_once(WHEN));self.assertEqual(self.core.states[PREFIX+'safe_to_spend']['state'],'unavailable')
        self.assertIn(PREFIX+'net_worth',self.core.states)
        b=self.bridge(ha_publish_sensors=True)
        self.assertTrue(b.run_once(WHEN));self.assertNotIn(PREFIX+'net_worth',self.core.states)
        b=self.bridge();self.assertTrue(b.run_once(WHEN));self.assertEqual(self.core.states,{})
    def test_collision_protected(self):
        eid=PREFIX+'days_until_payday';old={'state':'123','attributes':{}};self.core.states[eid]=old
        self.assertFalse(self.bridge(ha_publish_sensors=True).run_once(WHEN));self.assertEqual(self.core.states[eid],old)
        self.bridge().run_once(WHEN);self.assertEqual(self.core.states[eid],old)
    def test_once_daily_across_restart(self):
        b=self.bridge(ha_reminders=True);self.assertTrue(b.run_once(WHEN))
        self.assertTrue(self.bridge(ha_reminders=True).run_once(WHEN+timedelta(minutes=5)))
        self.assertEqual(sum(p=='events/finance_tracker_reminder' for _,p,_ in self.core.calls),1)
        self.assertEqual(sum(p=='services/persistent_notification/create' for _,p,_ in self.core.calls),1)
    def test_reminder_time(self):
        self.bridge(ha_reminders=True,ha_reminder_hour=12).run_once(WHEN)
        self.assertEqual(self.core.calls,[])
    def test_complete_grocery_estimate(self):
        obj=payload({'basket':[{'purchased':0}],'comparison':{'combined':12345,'missing':[]}},WHEN)
        self.assertEqual(grocery_result(obj,WHEN)['amount_minor'],12345)
        self.assertIsNone(grocery_result(obj,WHEN+timedelta(minutes=31))['amount_minor'])
        self.core.states[GROCERY_ENTITY]=obj
        b=self.bridge(ha_grocery_bridge=True);self.assertTrue(b.run_once(WHEN));self.assertEqual(b.status['grocery']['amount_minor'],12345)
        self.assertEqual([c[0] for c in self.core.calls],['GET'])
    def test_missing_or_empty_grocery(self):
        for data in ({'basket':[],'comparison':{'combined':0,'missing':[]}},{'basket':[{'purchased':0}],'comparison':{'combined':None,'missing':['x']}}):
            self.assertEqual(payload(data,WHEN)['state'],'unavailable')
        self.assertIsNone(grocery_result({'state':'1','attributes':{}},WHEN)['amount_minor'])
if __name__=='__main__':unittest.main()
