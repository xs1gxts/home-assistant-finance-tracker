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
    def test_partial_description_and_safety_checks(self):
        self.add(match_account='1',match_description='  SAMPLE   MERCHANT ',match_mode='contains')
        for kwargs in [
            {'description':'SAMPLE MERCHANT extra','account':2},
            {'description':'SAMPLE MERCHANT extra','amount':-1999},
            {'description':'SAMPLE MERCHANT extra','category':'Shopping'},
            {'description':'SAMPLE MERCHANT extra','source':'manual'},
            {'description':'SAMPLE MERCHANT extra','kind':'review'},
            {'description':'SAMPLE MERCHANT extra','day':'2026-12-28'},
            {'description':'Different merchant'},
        ]:self.tx(**kwargs)
        self.assertEqual(self.occurrences()[0]['status'],'open')
        tx=self.tx(description='CARD PAYMENT Sample Merchant Value date 30/12/2026')
        self.assertEqual(self.occurrences()[0]['matched_transaction_id'],tx)
        self.tx(description='Sample Merchant Value date 31/12/2026')
        self.assertTrue(self.occurrences()[0]['match_ambiguous'])
        self.assertEqual(self.occurrences()[0]['status'],'open')
    def test_starts_with_exact_and_contains_literal(self):
        self.add(match_account=1,match_description='sample merchant',match_mode='starts_with')
        self.tx(description='CARD Sample merchant 123')
        self.assertEqual(self.occurrences()[0]['status'],'open')
        tid=self.tx(description=' SAMPLE MERCHANT 456')
        self.assertEqual(self.occurrences()[0]['matched_transaction_id'],tid)
        self.add(label='Literal',match_account=1,match_description='merchant.*',match_mode='contains')
        self.assertFalse(next(r for r in self.occurrences() if r['label']=='Literal')['matched_transaction_id'])
    def test_overlap_across_match_modes(self):
        self.add(match_account=1,match_description='sample merchant',match_mode='contains')
        self.add(label='Another',match_account=1,match_description='CARD sample merchant',match_mode='starts_with')
        self.tx(description='CARD sample merchant 123')
        initial=[r for r in self.occurrences() if r['due_date']==D.isoformat()]
        self.assertTrue(all(r['status']=='open' and r['match_ambiguous'] for r in initial))
        self.p.pay({'id':initial[0]['id'],'paid_total':'20'},D)
        self.assertEqual(next(r for r in self.occurrences() if r['label']=='Another')['status'],'open')
    def test_matching_edit_keeps_dates_overrides_and_invalidates(self):
        self.add(match_account=1,match_description='sample merchant')
        s=self.view()['bill_schedules'][0];before=self.occurrences();self.tx(description='sample merchant 123')
        self.p.pay({'id':before[1]['id'],'paid_total':'10'},D)
        data={'action':'matching','id':s['id'],'match_account':1,'match_description':'sample merchant','match_mode':'starts_with'}
        with self.assertRaises(ValueError):self.p.schedule(data,D)
        self.assertEqual(self.occurrences()[0]['status'],'open')
        self.p.save_settings({'commitments_reviewed':True,'coverage_reviewed':True},D)
        self.p.schedule(dict(data,acknowledge=True),D)
        after=self.occurrences()
        self.assertEqual([r['id'] for r in before],[r['id'] for r in after])
        self.assertEqual(after[0]['status'],'paid')
        self.assertEqual(after[1]['paid_minor'],1000)
        self.assertTrue(after[1]['manual_override'])
        self.assertEqual(self.view()['settings']['commitments_review_date'],'')
        self.assertEqual(self.view()['bill_schedules'][0]['match_mode'],'starts_with')
    def test_legacy_match_mode_migration(self):
        self.add(match_account=1,match_description='sample merchant')
        sid=self.view()['bill_schedules'][0]['id']
        row=self.occurrences()[0];self.p.pay({'id':row['id'],'paid_total':'5'},D)
        # Recreate the prior schema without the new column.
        with self.ledger.db() as c:c.execute('ALTER TABLE bill_schedules DROP COLUMN match_mode')
        p=Planning(self.ledger);view=p.view(D)
        self.assertEqual(view['bill_schedules'][0]['id'],sid)
        self.assertEqual(view['bill_schedules'][0]['match_mode'],'exact')
        self.assertEqual(view['commitments'][0]['paid_minor'],500)
        self.tx(day='2027-01-07',description='sample merchant with date')
        self.assertEqual(self.occurrences(date(2027,1,7))[1]['status'],'open')
        self.tx(day='2027-01-07',description='sample merchant')
        self.assertEqual(self.occurrences(date(2027,1,7))[1]['status'],'paid')
        self.assertEqual(Planning(self.ledger).view(D)['bill_schedules'][0]['match_mode'],'exact')
    def test_partial_validation(self):
        for mode,desc in [('contains','ab'),('starts_with','--123'),('regex','some merchant')]:
            with self.assertRaises(ValueError):self.add(match_account=1,match_description=desc,match_mode=mode)
        self.add(match_account=1,match_description='ab',match_mode='exact')
        self.assertEqual(self.view()['bill_schedules'][0]['match_mode'],'exact')
    def test_invalid_and_annual(self):
        with self.assertRaises(ValueError):self.add(kind='steppay')
        with self.assertRaises(ValueError):self.add(match_account='3',match_description='Gym')
        with self.assertRaises(ValueError):self.add(match_description='Gym')
        self.add(frequency='yearly',due_date='2027-12-31')
        self.assertEqual(self.occurrences()[0]['due_date'],'2027-12-31')
        self.assertEqual(self.view()['bill_costs']['annual_minor'],2000)
if __name__=='__main__':unittest.main()
