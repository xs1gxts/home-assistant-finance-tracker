"""Release-specific recovery, consistency, and resource regression tests."""
import concurrent.futures, tempfile, unittest, sys, sqlite3
from pathlib import Path
from datetime import timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning,today
from portfolio import Portfolio
from insights import Insights
class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name);self.l=Ledger(self.p/'finance.sqlite3');self.plan=Planning(self.l);self.port=Portfolio(self.l);self.insight=Insights(self.l)
    def test_concurrent_backup_restore_all_modules(self):
        d=today().isoformat()
        self.l.manual(1,d,'400','Wages','Income','income')
        self.l.snapshot(1,d,'700')
        self.plan.budget({'category':'Groceries','period':'weekly','amount':'100'})
        self.plan.goal({'label':'Car','target':'1000','saved':'100'})
        self.port.holdings({'account_id':4,'date':d,'cash':'10','csv':'symbol,units\nVAS,2.5','confirmed':True})
        self.insight.ordinary({'weekly':'50'})
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            names=list(pool.map(lambda _:self.l.backup(),range(8)))
        self.assertEqual(len(set(names)),1)
        self.assertEqual(len(self.l.backup_status()['backups']),1)
        self.assertEqual(list((self.p/'backups').glob('*.tmp')),[])
        with self.l.open_backup(names[0]) as f:(self.p/'restored.sqlite3').write_bytes(f.read())
        restored=Ledger(self.p/'restored.sqlite3')
        self.assertTrue(restored.integrity()['ok'])
        self.assertEqual(restored.stats()['transactions'],1)
        self.assertEqual(Planning(restored).view()['budgets'][0]['amount_minor'],10000)
        self.assertEqual(Portfolio(restored).view()['accounts'][0]['estimate']['positions'][0]['units'],'2.5')
        self.assertEqual(Insights(restored).view()['ordinary_weekly_minor'],5000)
        self.assertEqual(restored.accounts()[0]['balance_minor'],70000)
    def test_backup_retention_and_paths(self):
        folder=self.p/'backups';folder.mkdir()
        for i in range(1,10):(folder/('2020-01-%02d.sqlite3'%i)).write_bytes(b'old')
        self.l.backup();self.assertEqual(len(self.l.backup_status()['backups']),7)
        for name in ['../finance.sqlite3','/etc/passwd','finance.sqlite3','2020-02-02.sqlite3']:
            with self.assertRaises(ValueError):self.l.open_backup(name)
    def test_corrupt_foreign_key_detected(self):
        with sqlite3.connect(self.l.path) as c:
            c.execute('PRAGMA foreign_keys=OFF')
            c.execute("INSERT INTO balance_snapshots(account_id,as_of,amount_minor,source) VALUES(999,'2020-01-01',1,'test')")
        self.assertFalse(self.l.integrity()['ok'])
        with self.assertRaises(RuntimeError):self.l.backup()
        self.assertFalse(list((self.p/'backups').glob('*.sqlite3')))
    def test_future_balance(self):
        future=(today()+timedelta(days=1)).isoformat()
        with self.assertRaises(ValueError):self.l.snapshot(1,future,'10')
        with self.l.db() as c:c.execute("INSERT INTO balance_snapshots(account_id,as_of,amount_minor,source) VALUES(1,?,1234,'legacy')",(future,))
        self.assertIsNone(self.l.accounts()[0]['balance_minor'])
    def test_consistent_export(self):
        d=today().isoformat();self.l.manual(1,d,'1','First','Income','income')
        gen=self.l.export_rows();self.assertEqual(next(gen)['description'],'First')
        self.l.manual(1,d,'2','Second','Income','income')
        self.assertEqual(list(gen),[]);self.assertEqual(len(list(self.l.export_rows())),2)
