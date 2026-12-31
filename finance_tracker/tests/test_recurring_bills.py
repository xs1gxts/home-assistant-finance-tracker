import sys,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning
from insights import Insights
from recurring_bills import occurrence

D=date(2026,12,31)
class RecurringBillTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.ledger=Ledger(Path(self.tmp.name)/'finance.sqlite3');self.p=Planning(self.ledger)
    def tearDown(self):self.tmp.cleanup()
    def add(self,**changes):
        b=dict(label='Gym',kind='subscription',due_date='2026-12-31',amount='20',frequency='weekly')
        b.update(changes);self.p.commitment(b,D)
    def view(self,d=D):return self.p.view(d)
    def occurrences(self,d=D):return [r for r in self.view(d)['commitments'] if r.get('schedule_id')]
    def tx(self,day='2026-12-31',description='Gym payment',amount=-2000,account=1,source='openfeed',category='Subscriptions',kind='expense'):
        with self.ledger.db() as c:
            return self.ledger._insert(c,account,day,amount,description,category,kind,source=source)
    def test_calendar_anchors(self):
        self.assertEqual(occurrence(date(2027,1,31),'monthly',1),date(2027,2,28))
        self.assertEqual(occurrence(date(2027,1,31),'monthly',2),date(2027,3,31))
        self.assertEqual(occurrence(date(2024,2,29),'yearly',1),date(2025,2,28))
        self.assertEqual(occurrence(date(2024,2,29),'yearly',4),date(2028,2,29))
        self.assertEqual(occurrence(date(2027,1,31),'quarterly',1),date(2027,4,30))
        self.assertEqual(occurrence(D,'fortnightly',1),date(2027,1,14))
    def test_independent_occurrences_and_forecasts(self):
        self.add()
        p=self.view();r=self.occurrences()
        self.assertEqual([x['due_date'] for x in r[:3]],['2026-12-31','2027-01-07','2027-01-14'])
        self.assertEqual(p['bill_costs']['annual_minor'],104000)
        self.assertEqual(p['safe_to_spend']['unpaid_commitments_minor'],2000)
        self.assertEqual(sum(x['known_due_minor'] for x in p['cash_flow_scenarios']),8000)
        ins=Insights(self.ledger).view(D);self.assertEqual(sum(x['known_due_minor'] for x in ins['forecast']['periods']),10000)
        self.p.pay({'id':r[0]['id'],'paid_total':'10'},D)
        self.assertEqual(self.occurrences()[0]['remaining_minor'],1000)
        self.assertTrue(self.occurrences(D+timedelta(days=1))[0]['overdue'])
        self.p.pay({'id':r[0]['id'],'paid_total':'20'},D)
        self.assertEqual(self.occurrences()[0]['status'],'paid')
        self.assertEqual(self.occurrences()[1]['status'],'open')
        self.assertEqual(self.ledger.stats()['transactions'],0)
        self.assertEqual(Planning(self.ledger).view(D)['commitments'],self.view()['commitments'])
    def test_pause_resume_and_history(self):
        self.add();s=self.view()['bill_schedules'][0]
        self.p.schedule({'action':'paused','id':s['id']},D)
        self.assertEqual(len(self.occurrences()),1)
        self.assertEqual(self.view()['bill_costs']['annual_minor'],0)
        self.add(schedule_id=s['id'],due_date='2027-01-14',amount='25',frequency='fortnightly')
        rows=self.occurrences()
        self.assertEqual([x['amount_minor'] for x in rows[:2]],[2000,2500])
        self.assertEqual(rows[1]['due_date'],'2027-01-14')
        s=self.view()['bill_schedules'][0];self.p.schedule({'action':'cancelled','id':s['id']},D)
        self.assertEqual(len(self.occurrences()),1)
    def test_convert_one_off_and_duplicate_guard(self):
        self.add(frequency='once')
        old=self.view()['commitments'][0]
        with self.assertRaises(ValueError):self.add()
        self.add(convert_id=old['id'])
        self.assertEqual(len([r for r in self.view()['commitments'] if r['status']=='open' and r['due_date']=='2026-12-31']),1)
        with self.assertRaises(ValueError):self.add()
        with self.assertRaises(ValueError):self.add(frequency='once',due_date='2027-01-07')
    def test_skip_reset_and_future_override(self):
        self.add();r=self.occurrences()[1];s=self.view()['bill_schedules'][0]
        self.p.remove({'table':'commitments','id':r['id']},D)
        self.assertEqual(self.occurrences()[1]['status'],'cancelled')
        with self.assertRaises(ValueError):self.p.schedule({'action':'paused','id':s['id']},D)
        self.p.schedule({'action':'reset','id':r['id']},D)
        self.assertEqual(self.occurrences()[1]['status'],'open')
    def test_matching_exact_and_reversible(self):
        self.add(match_account='1',match_description=' gym PAYMENT ')
        tid=self.tx()
        r=self.occurrences()[0];self.assertEqual(r['matched_transaction_id'],tid);self.assertEqual(r['status'],'paid')
        self.assertEqual(self.view()['safe_to_spend']['unpaid_commitments_minor'],0)
        self.p.pay({'id':r['id'],'paid_total':'0'},D)
        self.assertEqual(self.occurrences()[0]['status'],'open')
        self.p.schedule({'action':'reset','id':r['id']},D)
        self.assertEqual(self.occurrences()[0]['status'],'paid')
        self.ledger.edit(tid,'Shopping','expense')
        self.assertEqual(self.occurrences()[0]['status'],'open')
        self.assertEqual(self.ledger.stats()['transactions'],1)
    def test_nonmatching_and_ambiguous(self):
        self.add(match_account='1',match_description='Gym payment')
        self.tx(source='manual');self.tx(description='Gym payment extra');self.tx(account=2)
        self.tx(amount=-1999);self.tx(day='2026-12-28');self.tx(category='Shopping')
        self.tx(day='2027-01-01')
        self.assertEqual(self.occurrences()[0]['status'],'open')
        self.tx();self.tx(day='2026-12-30')
        self.assertTrue(self.occurrences()[0]['match_ambiguous'])
        self.assertEqual(self.occurrences()[0]['status'],'open')
    def test_one_transaction_cannot_pay_two_schedules(self):
        self.add(match_account='1',match_description='Gym payment')
        self.add(label='Another gym',match_account='1',match_description='Gym payment')
        self.tx()
        same=[r for r in self.occurrences() if r['due_date']==D.isoformat()]
        self.assertEqual(len(same),2)
        self.assertTrue(all(r['status']=='open' and r['match_ambiguous'] for r in same))
        self.p.pay({'id':same[0]['id'],'paid_total':'20'},D)
        self.assertEqual(self.occurrences()[1]['status'],'open')
    def test_early_payment_prevents_destructive_revision(self):
        self.add(due_date='2027-01-01',match_account='1',match_description='Gym payment')
        self.tx()
        self.assertEqual(self.occurrences()[0]['status'],'paid')
        with self.assertRaises(ValueError):self.p.schedule({'action':'paused','id':str(self.view()['bill_schedules'][0]['id'])},D)
    def test_invalid_and_annual(self):
        with self.assertRaises(ValueError):self.add(kind='steppay')
        with self.assertRaises(ValueError):self.add(match_account='3',match_description='Gym')
        with self.assertRaises(ValueError):self.add(match_description='Gym')
        self.add(frequency='yearly',due_date='2027-12-31')
        self.assertEqual(self.occurrences()[0]['due_date'],'2027-12-31')
        self.assertEqual(self.view()['bill_costs']['annual_minor'],2000)
if __name__=='__main__':unittest.main()
