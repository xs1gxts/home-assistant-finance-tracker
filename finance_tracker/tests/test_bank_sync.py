import sys,tempfile,unittest
from pathlib import Path
from datetime import timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import today
from bank_sync import BankSync,normalize,next_token,FeedError
REMOTE='acct_Test123'
D=today().isoformat()
class Fake:
    def __init__(self):
        self.calls=0;self.data=[]
    def accounts(self):self.calls+=1;return [{'id':REMOTE}]
    def transactions(self,remote,start,end):self.calls+=1;return [r for r in self.data if start<=r.get('post_date',D)<=end]
def txn(id='txn_1',amount=-1250,**kwargs):
    return {'id':id,'account':REMOTE,'livemode':True,'status':'posted','post_date':D,'description':'COLES','amount':{'amount':amount,'currency':'aud'},**kwargs}
class BankTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.l=Ledger(Path(self.tmp.name)/'finance.sqlite3');self.fake=Fake()
        self.cfg={'redbark_enabled':True,'redbark_smart_access_id':REMOTE,'redbark_start_date':D}
        self.bank=BankSync(self.l,self.cfg,self.fake)
    def test_disabled(self):
        self.cfg['redbark_enabled']=False;self.bank.run_once();self.assertEqual(self.fake.calls,0)
        with self.assertRaises(FeedError):self.bank.accounts()
    def test_repeat_preserves_edits_and_skips_pending(self):
        self.fake.data=[txn(),txn('txn_pending',status='pending'),txn('txn_2')]
        self.bank.run_once();self.assertEqual(self.l.stats()['transactions'],2)
        tid=self.l.transactions()[0]['id'];self.l.edit(tid,'Shopping','expense')
        self.bank.run_once();self.assertEqual(self.bank.view()['inserted'],0)
        self.assertEqual(self.l.transactions()[0]['category'],'Shopping')
    def test_overlapping_csv_or_manual(self):
        self.l.manual(1,D,'-12.50','COLES','Groceries','expense');self.fake.data=[txn()]
        self.bank.run_once();self.assertEqual(self.l.stats()['transactions'],1)
        self.assertIn('overlaps',self.bank.view()['state'])
    def test_manual_guard_after_sync(self):
        self.fake.data=[txn()];self.bank.run_once()
        with self.assertRaises(ValueError):self.l.manual(1,D,'-12.50','COLES','Groceries','expense')
    def test_wrong_account_and_currency_reject_batch(self):
        self.fake.data=[txn(),txn('txn_2',account='acct_Other')];self.bank.run_once()
        self.assertEqual(self.l.stats()['transactions'],0)
        with self.assertRaises(FeedError):normalize({**txn('txn_2'),'amount':{'amount':10,'currency':'USD'}},REMOTE,D,D)
    def test_changed_id_no_partial_insert(self):
        self.fake.data=[txn()];self.bank.run_once()
        self.fake.data=[txn('txn_2'),txn(amount=-1600)];self.bank.run_once()
        self.assertEqual(self.l.stats()['transactions'],1);self.assertIn('changed',self.bank.view()['state'])
    def test_pagination_guard(self):
        self.assertEqual(next_token('https://api.redbark.com/v2/transactions?page=abc','transactions'),'abc')
        for u in ['https://evil.example/v2/transactions?page=abc','http://api.redbark.com/v2/transactions?page=abc','https://api.redbark.com@evil.example/v2/transactions?page=x','https://api.redbark.com/v2/accounts?page=abc']:
            with self.assertRaises(FeedError):next_token(u,'transactions')
    def test_no_account_mapping(self):
        self.cfg.pop('redbark_smart_access_id');self.bank.run_once()
        self.assertEqual(self.fake.calls,0)
    def test_step_pay_is_review(self):
        self.cfg.pop('redbark_smart_access_id');self.cfg['redbark_steppay_id']=REMOTE;self.fake.data=[txn()]
        self.bank.run_once();r=self.l.transactions()[0];self.assertEqual(r['account'],'StepPay');self.assertEqual(r['kind'],'review')
