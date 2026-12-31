import sys,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning,wed
from insights import Insights
D=date(2026,12,31)
class InsightsTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.l=Ledger(Path(self.tmp.name)/'finance.sqlite3');self.p=Planning(self.l);self.i=Insights(self.l)
    def v(self):return self.i.view(D)
    def tx(self,d,amt,cat='Income',kind='income',account=1,desc='test'):
        return self.l.manual(account,str(d),str(amt),desc,cat,kind)
    def confirm(self,weeks=None):
        rows=self.v()['weeks'];chosen=weeks if weeks is not None else [r['week'] for r in rows]
        self.i.confirm({'weeks':chosen,'confirmed':True,'fingerprints':{r['week']:r['fingerprint'] for r in rows}},D)
    def test_empty_and_unknown(self):
        p=self.v();self.assertEqual(len(p['weeks']),8);self.assertFalse(p['all_weeks_confirmed'])
        self.assertIsNone(p['forecast']['pay_minor']);self.assertEqual(p['outliers'],[])
        self.assertIsNone(p['forecast']['periods'][0]['net_minor'])
    def test_confirm_four_and_zero(self):
        for i,amt in enumerate([100,200,300]):
            self.tx(wed(D)-timedelta(days=7*(i+1)),amt)
        self.tx(D,999);self.tx('2026-12-23',500,'Interest')
        self.confirm([r['week'] for r in self.v()['weeks'][-4:]])
        self.assertEqual(self.v()['forecast']['pay_minor'],[0,15000,30000])
        self.assertEqual(self.v()['forecast']['sample_weeks'],4)
    def test_confirm_invalidated_and_stale_request(self):
        rows=self.v()['weeks'];week=rows[-1]['week'];self.confirm([week])
        self.tx(week,100)
        self.assertTrue(self.v()['weeks'][-1]['changed'])
        self.assertFalse(self.v()['weeks'][-1]['confirmed'])
        with self.assertRaises(ValueError):self.i.confirm({'weeks':[week],'confirmed':True,'fingerprints':{week:rows[-1]['fingerprint']}},D)
        self.confirm([week]);self.assertTrue(self.v()['weeks'][-1]['confirmed'])
        self.l.create_account('Extra','Manual','cash');self.assertFalse(self.v()['weeks'][-1]['confirmed'])
    def test_review_blocks(self):
        week=self.v()['weeks'][-1]['week'];self.tx(week,-10,'Other','review')
        with self.assertRaises(ValueError):self.confirm([week])
    def test_nonconsecutive(self):
        rows=self.v()['weeks'];self.confirm([r['week'] for r in rows[:4]+rows[-2:]])
        self.assertEqual(self.v()['forecast']['sample_weeks'],2);self.assertIsNone(self.v()['forecast']['pay_minor'])
    def test_commitments_once_and_allowance(self):
        self.confirm();self.i.ordinary({'weekly':'70'})
        for d,amt in [('2026-12-28','15'),('2027-01-05','10'),('2027-01-06','20'),('2027-01-13','30')]:
            self.p.commitment({'label':'Bill','kind':'bill','due_date':d,'amount':amt})
        f=self.v()['forecast']['periods']
        self.assertEqual([x['known_due_minor'] for x in f],[2500,2000,3000,0,0])
        self.assertEqual(f[0]['ordinary_minor'],6000);self.assertEqual(f[0]['net_minor'],[-8500]*3)
        self.assertEqual(f[1]['net_minor'],[-9000]*3)
    def test_trends_scope_and_refunds(self):
        self.tx('2026-11-04',-10,'Groceries','expense')
        self.tx('2026-12-23',-30,'Groceries','expense')
        self.tx('2026-12-23',5,'Groceries','refund')
        self.tx('2026-12-23',-100,'Groceries','transfer')
        self.tx('2026-12-23',-50,'Groceries','expense',3)
        r=self.v()['trends'][0];self.assertIsNone(r['change_minor']);self.assertEqual(r['recent_minor'],2500)
        self.confirm();r=self.v()['trends'][0];self.assertEqual(r['change_minor'],1500)
    def test_anomalies(self):
        for i in range(5):self.tx(D-timedelta(days=15+i),-10,'Dining','expense')
        self.tx(D,-35,'Dining','expense',desc='large')
        self.tx(D,-20,'Dining','expense',desc='small')
        self.tx(D,-200,'Fuel','expense')
        self.assertEqual([r['description'] for r in self.v()['outliers']],['large'])
    def test_subscription_and_goal(self):
        self.tx('2026-12-01',-15,'Subscriptions','expense',desc='Netflix 12345')
        self.tx('2026-12-22',-20,'Subscriptions','expense',desc='Netflix 23456')
        self.tx('2026-12-23',5,'Subscriptions','refund',desc='Netflix')
        r=self.v()['subscriptions'][0];self.assertEqual(r['total_minor'],3000);self.assertEqual(r['last_charge_minor'],2000)
        self.p.goal({'label':'Car','saved':'35','target':'100','target_date':''})
        g=self.v()['goals'][0];self.i.goal({'id':g['id'],'weekly':'20'})
        g=self.v()['goals'][0];self.assertEqual(g['weeks_to_goal'],4);self.assertEqual(g['projected_date'],'2027-01-27')
        self.i.goal({'id':g['id'],'weekly':''});self.assertIsNone(self.v()['goals'][0]['weeks_to_goal'])
    def test_pacing(self):
        self.p.budget({'category':'Fuel','period':'weekly','amount':'70'})
        self.tx(D,-30,'Fuel','expense')
        r=self.v()['pacing'][0];self.assertEqual(r['paced_minor'],2000);self.assertEqual(r['days_remaining'],5)
    def test_persistence_and_null(self):
        self.confirm();self.i.ordinary({'weekly':'0'})
        self.i=Insights(Ledger(self.l.path));self.assertEqual(self.v()['ordinary_weekly_minor'],0);self.assertTrue(self.v()['all_weeks_confirmed'])
        self.i.ordinary({'weekly':''});self.assertIsNone(self.v()['ordinary_weekly_minor'])
