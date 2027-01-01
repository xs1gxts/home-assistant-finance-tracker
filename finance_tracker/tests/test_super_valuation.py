import sys,tempfile, unittest
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning
from portfolio import Portfolio
from super_valuation import SuperValuation, parse_csv, weights
try:import sqlcipher3
except ImportError:sqlcipher3=None
class SuperEstimateTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.l=Ledger(Path(temp.name)/'finance.sqlite3');self.plan=Planning(self.l);self.p=Portfolio(self.l)
        self.now=date(2026,12,30);self.s=SuperValuation(self.l,lambda:self.now)
        self.l.snapshot(5,'2026-12-27','1000')
        self.anchor=self.s.state()['accounts'][0]['confirmed']['id']
        self.config={'account_id':5,'anchor_id':self.anchor,'confirmed':True,'allocations':[{'option':'Balanced','initial':'70','contribution':'50'},{'option':'Growth','initial':'30','contribution':'50'}]}
        self.s.configure(self.config)
        self.data='Date,Balanced,Growth,InvestmentPerformance-30122026,27/12/2026 - 30/12/2026,Number of records: 4\n27/12/2026,0,0\n28/12/2026,1,2\n29/12/2026,1,2\n30/12/2026,1,2'
    def est(self):return self.s.state()['accounts'][0]['estimate']
    def upload(self,data=None):return self.s.import_rates({'account_id':5,'confirmed':True,'csv':data or self.data})
    def activity(self,body):return self.p.activity({'account_id':5,'csv':'reference,date,type,amount_aud,symbol,units,fee_aud\n'+body})
    def test_balance_estimate_and_variable_actual_contributions(self):
        self.assertIsNone(self.est()['value_minor'])
        self.upload();self.assertEqual(self.est()['value_minor'],101300)
        self.activity('employer-1,2026-12-28,employer,80,,,0\nemployer-2,2026-12-30,employer,120,,,0\nfee-1,2026-12-29,fee,8,,,0\ntax-1,2026-12-30,tax,12,,,0')
        e=self.est();self.assertEqual(e['value_minor'],119300)
        self.assertEqual(e['latest_input_date'],'2026-12-30')
        self.assertFalse(e['cash_coverage_complete'])
        self.s.cover({'account_id':5,'date':'2026-12-30','confirmed':True});self.assertTrue(self.est()['cash_coverage_complete'])
        self.activity('employer-3,2026-12-30,employer,7,,,0')
        self.assertFalse(self.est()['cash_coverage_complete'])
        self.assertEqual(self.est()['value_minor'],120000)
        self.assertEqual(self.l.accounts()[4]['balance_minor'],100000)
        self.assertEqual(self.plan.view(self.now)['net_worth']['known_net_worth_minor'],100000)
        g=self.plan.view(self.now)['overview_partitions']['unisuper']
        self.assertEqual(g['amount_minor'],120000);self.assertTrue(g['estimated']);self.assertTrue(g['cash_coverage_incomplete'])
        self.assertEqual(self.l.stats()['transactions'],0)
        self.assertEqual(len(self.plan.view(self.now)['net_worth_history']),1)
        self.p.remove_activity({'account_id':5,'reference':'employer-3'})
        self.assertEqual(self.est()['value_minor'],119300)
    def test_new_confirmed_balance_reanchors(self):
        self.upload();self.l.snapshot(5,'2026-12-30','1099')
        self.assertIsNone(self.est()['value_minor'])
        self.assertIn('newer',self.est()['reason'])
        with self.assertRaises(ValueError):self.s.configure(self.config)
        self.config['anchor_id']=self.s.state()['accounts'][0]['confirmed']['id'];self.s.configure(self.config)
        self.assertIsNone(self.est()['value_minor'])
    def test_validation_atomic(self):
        for raw in [self.data.replace('29/12/2026','30/12/2026'),self.data.replace('Growth','Unlisted option'),self.data.replace('28/12/2026,1,2','28/12/2026,-100,2'),self.data.replace('Number of records: 4','Number of records: 8')]:
            with self.assertRaises(ValueError):self.upload(raw)
        self.assertIsNone(self.est()['value_minor'])
        self.upload();self.upload()
        self.assertEqual(self.est()['value_minor'],101300)
        self.upload(self.data.replace('30/12/2026,1,2','30/12/2026,2,2'))
        self.assertEqual(self.est()['value_minor'],102000)
    def test_gaps_and_adjustments(self):
        self.upload()
        self.activity('adjustment-credit,2026-12-29,adjustment_credit,40,,,0')
        e=self.est();self.assertEqual(e['latest_input_date'],'2026-12-28');self.assertIn('adjustment',e['reason'])
        self.now=date(2027,1,9)
        self.assertTrue(self.est()['stale_prices'])
        self.assertEqual(self.plan.view(self.now)['overview_partitions']['unisuper']['amount_minor'],100000)
    @unittest.skipUnless(sqlcipher3,'SQLCipher dependency installed in app image')
    def test_encrypted_estimate_from_existing_confirmed_ledger(self):
        self.upload()
        password='synthetic super encryption passphrase'
        self.l.enable_encryption(password)
        reopened=Ledger(self.l.path,password)
        p=SuperValuation(reopened,lambda:self.now)
        self.assertEqual(p.state()['accounts'][0]['estimate']['value_minor'],101300)
        self.assertEqual(Planning(reopened).view(self.now)['overview_partitions']['unisuper']['amount_minor'],101300)
        self.assertNotIn(b'SQLite format 3',reopened.path.read_bytes()[:16])
    def test_anchor_and_coverage_invalid(self):
        with self.assertRaises(ValueError):self.s.cover({'account_id':5,'date':'2026-12-26','confirmed':True})
        with self.assertRaises(ValueError):self.s.cover({'account_id':5,'date':'2026-12-31','confirmed':True})
        with self.assertRaises(ValueError):self.s.configure({**self.config,'account_id':4})
        with self.assertRaises(ValueError):weights([{'option':'Balanced','initial':'100','contribution':'90'}])
        self.assertFalse(self.est()['history'])
if __name__=='__main__':unittest.main()
