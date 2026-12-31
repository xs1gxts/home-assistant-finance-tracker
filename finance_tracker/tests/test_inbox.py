import unittest,tempfile,sys,os,hashlib
from pathlib import Path
from datetime import datetime,timezone,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from inbox import Inbox
D=datetime.now(timezone(timedelta(hours=10))).date()
class InboxTest(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)/'inbox';self.l=Ledger(Path(self.t.name)/'finance.sqlite3')
        self.cfg={'inbox_enabled':True,'inbox_notify':True};self.notifications=[]
        self.i=Inbox(self.l,self.root,self.cfg,lambda *a:self.notifications.append(a));self.i.scan()
        self.a=self.root/'smart_access';self.s=self.root/'netbank_saver'
    def put(self,body,folder=None,name='export.ready.csv'):
        p=(folder or self.a)/name;p.write_text(body);return p
    def csv(self,d=None,amount='-5',desc='COLES',bal='100'):
        return f'{d or D},{amount},{desc},{bal}\n'
    def test_ready_and_disabled(self):
        p=self.put(self.csv(),name='not-ready.csv');self.i.scan();self.assertEqual(self.l.stats()['transactions'],0);self.assertTrue(p.exists())
        p.rename(self.a/'export.ready.csv')
        self.cfg['inbox_enabled']=False;self.i.scan();self.assertEqual(self.l.stats()['transactions'],0)
        self.cfg['inbox_enabled']=True;self.i.scan();self.assertEqual(self.l.stats()['transactions'],1);self.assertFalse((self.a/'export.ready.csv').exists())
        self.assertEqual(len(self.notifications),1)
        self.assertEqual(self.l.transactions()[0]['category'],'Groceries')
    def test_mapped_accounts(self):
        self.put(self.csv(),self.a);self.put(self.csv(amount='-3'),self.s)
        self.i.scan()
        self.assertEqual({x['account'] for x in self.l.transactions()},{'Smart Access','NetBank Saver'})
    def test_exact_repeat_and_cross_account(self):
        raw=self.csv();self.put(raw);self.i.scan();self.put(raw);self.i.scan()
        self.assertEqual(self.l.stats()['transactions'],1);self.assertEqual(self.i.view()['history'][0]['skipped'],1)
        self.put(raw,self.s);self.i.scan();self.assertEqual(self.l.stats()['transactions'],1);self.assertEqual(len(list((self.s/'_review').glob('*.csv'))),1)
    def test_overlap_review_and_new_dates(self):
        self.put(self.csv());self.i.scan()
        self.put(self.csv(amount='-7'));self.i.scan();self.assertEqual(self.l.stats()['transactions'],1)
        self.assertEqual(len(list((self.a/'_review').glob('*.csv'))),1)
        self.put(self.csv(D-timedelta(days=1)));self.i.scan();self.assertEqual(self.l.stats()['transactions'],2)
    def test_malformed_and_future(self):
        self.put('bad,data\n');self.put(self.csv(D+timedelta(days=1)),name='future.ready.csv');self.i.scan()
        self.assertEqual(self.l.stats()['transactions'],0);self.assertEqual(len(list((self.a/'_review').glob('*.csv'))),2)
    def test_ambiguous_no_balance(self):
        raw=f'{D},-5,COLES\n';self.put(raw*2);self.i.scan();self.assertEqual(self.l.stats()['transactions'],0)
        self.assertEqual(len(list((self.a/'_review').glob('*.csv'))),1)
    def test_replay_after_claim(self):
        self.put(self.csv());self.i.scan()
        job='a'*32+'.csv';(self.a/'_processing'/job).write_text(self.csv())
        self.i.scan();self.assertEqual(self.l.stats()['transactions'],1);self.assertFalse((self.a/'_processing'/job).exists())
    def test_symlink_hardlink_ignored(self):
        secret=Path(self.t.name)/'secret.csv';secret.write_text(self.csv())
        (self.a/'symlink.ready.csv').symlink_to(secret)
        os.link(secret,self.a/'hard.ready.csv')
        self.i.scan();self.assertEqual(self.l.stats()['transactions'],0);self.assertTrue(secret.exists())
    def test_oversized_review(self):
        self.put('x'*2_000_001);self.i.scan();self.assertEqual(self.l.stats()['transactions'],0);self.assertEqual(len(list((self.a/'_review').glob('*.csv'))),1)
    def test_partial_overlap_duplicate_plus_new_date(self):
        raw=self.csv();self.put(raw);self.i.scan();self.put(raw+self.csv(D-timedelta(days=1),amount='-9'));self.i.scan()
        self.assertEqual(self.l.stats()['transactions'],2);self.assertEqual(self.i.view()['history'][0]['skipped'],1)
