import sys,tempfile,unittest,sqlite3
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning,period_bounds
D=date(2026,12,31)
class PlanningTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'finance.sqlite3';self.db=Ledger(self.path);self.p=Planning(self.db)
    def tearDown(self):self.tmp.cleanup()
    def view(self):return self.p.view(D)
    def tx(self,account,date,amount,desc,cat,kind):return self.db.manual(account,date,amount,desc,cat,kind)
    def test_migration_preserves_data(self):
        path=Path(self.tmp.name)/'old.sqlite3';old=Ledger(path);old.manual(1,'2026-12-30','-2','coffee','Dining','expense');Planning(old)
        self.assertEqual(old.stats()['transactions'],1)
        with sqlite3.connect(path) as c:self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],2)
        self.assertEqual(Ledger(path).stats()['transactions'],1)
        self.assertTrue((path.parent/'pre_phase4.sqlite3').exists())
    def test_empty_unknown(self):
        p=self.view();self.assertIsNone(p['net_worth']['net_worth_minor']);self.assertIsNone(p['safe_to_spend']['estimate_minor']);self.assertIsNone(p['forecast']['typical_minor'])
    def test_boundaries(self):
        self.assertEqual(period_bounds('weekly',D),(date(2026,12,30),date(2027,1,6)))
        self.assertEqual(period_bounds('monthly',D),(date(2026,12,1),date(2027,1,1)))
        self.assertEqual(period_bounds('fortnightly',D,'2026-12-23'),(date(2026,12,23),date(2027,1,6)))
        self.assertEqual(period_bounds('fortnightly',date(2026,12,22),'2026-12-23'),(date(2026,12,9),date(2026,12,23)))
    def test_budget_refund_transfer_review(self):
        self.p.budget({'category':'Groceries','period':'weekly','amount':'100'})
        self.tx(1,'2026-12-29','-90','prior','Groceries','expense')
        self.tx(1,'2026-12-30','-95','food','Groceries','expense')
        self.tx(1,'2026-12-31','5','refund','Groceries','refund')
        self.tx(1,'2026-12-30','-50','transfer','Groceries','transfer')
        self.tx(1,'2026-12-31','-8','unknown','Groceries','review')
        self.tx(1,'2027-01-01','-50','future','Groceries','expense')
        b=self.view()['budgets'][0];self.assertEqual(b['spent_minor'],9000);self.assertEqual(b['status'],'warning');self.assertEqual(b['review_count'],1)
        self.assertEqual(self.view()['weekly']['net_expenses_minor'],9000)
        self.tx(1,'2026-12-31','-20','food','Groceries','expense')
        self.assertEqual(self.view()['budgets'][0]['status'],'over')
    def test_fortnight_requires_anchor(self):
        self.p.budget({'category':'Fuel','period':'fortnightly','amount':'50'});self.assertEqual(self.view()['budgets'][0]['status'],'anchor_required')
        with self.assertRaises(ValueError):self.p.save_settings({'fortnight_anchor':'2026-12-31'},D)
    def test_safe_to_spend_gated(self):
        self.db.snapshot(1,'2026-12-31','500');self.db.snapshot(2,'2026-12-31','900')
        self.p.commitment({'label':'StepPay','kind':'steppay','due_date':'2027-01-03','amount':'50'})
        b={'spendable_ids':[1],'essentials':'80','buffer':'20','reserved_cash':'30','commitments_reviewed':True,'coverage_reviewed':True,'essential_monthly':'300'}
        self.p.save_settings(b,D);p=self.view()
        self.assertEqual(p['safe_to_spend']['estimate_minor'],32000);self.assertEqual(p['emergency_target_minor'],90000)
        self.p.pay({'id':p['commitments'][0]['id'],'paid_total':'20'})
        self.assertIsNone(self.view()['safe_to_spend']['estimate_minor'])
        self.p.save_settings(b,D);self.assertEqual(self.view()['safe_to_spend']['estimate_minor'],34000)
        self.tx(1,'2026-12-31','-3','fuel','Fuel','expense');self.assertIsNone(self.view()['safe_to_spend']['estimate_minor'])
        self.assertIsNone(self.p.view(D+timedelta(days=1))['safe_to_spend']['estimate_minor'])
    def test_debt_excluded_from_net_worth(self):
        for a in self.db.accounts():self.db.snapshot(a['id'],'2026-12-30','100')
        p=self.view()['net_worth'];self.assertEqual(p['net_worth_minor'],40000)
    def test_forecast_missing_weeks(self):
        for d,v in [('2026-12-02','100'),('2026-12-09','200'),('2026-12-16','300'),('2026-12-23','400')]:
            self.tx(1,d,v,'wages','Income','income')
        self.tx(2,'2026-12-09','500','interest','Interest','income')
        self.tx(1,'2026-12-30','999','current cycle','Income','income')
        f=self.view()['forecast'];self.assertEqual(f['sample_weeks'],4);self.assertEqual(f['typical_minor'],25000);self.assertEqual(f['missing_weeks'],4)
        self.assertEqual(len(self.view()['cash_flow_scenarios']),4)
    def test_transfer_pair_steppay(self):
        n=self.tx(1,'2026-12-29','-50','StepPay repayment','Transfers','review');p=self.tx(3,'2026-12-29','50','repayment','Transfers','review')
        self.tx(3,'2026-12-29','-50','purchase','Shopping','expense')
        self.assertEqual(len(self.view()['transfer_candidates']),1)
        self.p.pair({'negative_id':n,'positive_id':p});self.assertEqual(self.view()['monthly']['net_expenses_minor'],5000)
        with self.assertRaises(ValueError):self.db.edit(n,'Other','expense')
        pair=self.view()['transfer_pairs'][0]['id'];self.p.unpair({'id':pair});self.assertEqual(len(self.view()['transfer_candidates']),1)
    def test_recurring(self):
        for d in ('2026-11-01','2026-12-01','2026-12-31'):self.tx(1,d,'-12','Netflix','Subscriptions','expense')
        x=self.view()['recurring_candidates'];self.assertEqual(x[0]['frequency'],'monthly')
    def test_goals_bills(self):
        self.p.goal({'label':'Car','target':'1000','saved':'100'});self.p.goal({'label':'Car','target':'1000','saved':'200'})
        self.assertEqual(self.view()['goals'][0]['saved_minor'],20000)
        x={'label':'phone','kind':'bill','due_date':'2026-12-29','amount':'20'};self.p.commitment(x)
        with self.assertRaises(ValueError):self.p.commitment(x)
        c=self.view()['commitments'][0];self.assertTrue(c['overdue'])
        with self.assertRaises(ValueError):self.p.pay({'id':c['id'],'paid_total':'21'})
        self.p.pay({'id':c['id'],'paid_total':'20'});self.assertEqual(self.view()['commitments'][0]['status'],'paid')
    def test_reporting_year(self):
        self.tx(1,'2026-06-30','100','wages','Income','income');self.tx(1,'2026-07-01','200','wages','Income','income')
        self.assertEqual(self.view()['financial_year']['income_minor'],20000)
if __name__=='__main__':unittest.main()
