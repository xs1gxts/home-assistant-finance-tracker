import sys,tempfile,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning,today
from portfolio import Portfolio
from insights import Insights
try:import sqlcipher3
except ImportError:sqlcipher3=None
@unittest.skipUnless(sqlcipher3,'SQLCipher dependency installed in add-on image')
class EncryptedStorageTest(unittest.TestCase):
    def test_migration_backup_and_mapping(self):
        with tempfile.TemporaryDirectory() as f:
            p=Path(f);old=p/'finance.sqlite3';l=Ledger(old);plan=Planning(l);port=Portfolio(l);ins=Insights(l)
            d=today().isoformat();l.manual(1,d,'400','Synthetic wages','Income','income')
            l.snapshot(1,d,'700');plan.budget({'category':'Groceries','period':'weekly','amount':'100'})
            port.holdings({'account_id':4,'date':d,'cash':'10','csv':'symbol,units\nVAS,2.5','confirmed':True})
            ins.ordinary({'weekly':'50'});l.backup()
            password="unique test passphrase ' synthetic"
            with self.assertRaises(ValueError):l.openfeed_mappings({'x':{'type':'cash'}},{'x':1})
            l.enable_encryption(password)
            self.assertTrue(old.read_bytes().startswith(b'SQLite format 3'))
            self.assertFalse(l.path.read_bytes().startswith(b'SQLite format 3'))
            self.assertNotIn(b'Synthetic wages',l.path.read_bytes())
            self.assertEqual(l.stats()['transactions'],1);self.assertTrue(l.integrity()['ok'])
            # Simulate upgrade of an existing encrypted v1.3.1 ledger.
            with l.db() as c:
                c.execute('DROP TABLE bill_overrides');c.execute('DROP TABLE bill_schedules')
            plan=Planning(l)
            plan.commitment({'label':'Synthetic recurring bill','kind':'bill','frequency':'weekly','amount':'15','due_date':d})
            occurrence=next(r for r in plan.view()['commitments'] if r.get('schedule_id'))
            plan.pay({'id':occurrence['id'],'paid_total':'15'})
            # Upgrade the v1.3.2 schedule schema without decrypting the ledger.
            with l.db() as c:c.execute('ALTER TABLE bill_schedules DROP COLUMN match_mode')
            plan=Planning(l)
            schedule=plan.view()['bill_schedules'][0]
            self.assertEqual(schedule['match_mode'],'exact')
            plan.schedule({'action':'matching','id':schedule['id'],'match_account':1,'match_description':'synthetic merchant','match_mode':'contains','acknowledge':True})
            self.assertEqual(plan.view()['commitments'][0]['status'],'paid')
            self.assertNotIn(b'Synthetic recurring bill',l.path.read_bytes())
            self.assertEqual(plan.view()['budgets'][0]['amount_minor'],10000)
            self.assertEqual(port.view()['accounts'][0]['estimate']['positions'][0]['units'],'2.5')
            self.assertEqual(ins.view()['ordinary_weekly_minor'],5000)
            self.assertEqual(l.accounts()[0]['balance_minor'],70000)
            second=l.create_account('Second account','CommBank','cash')
            candidates={'digest1':{'type':'cash'},'digest2':{'type':'cash'},'digest3':{'type':'savings'}}
            with self.assertRaises(ValueError):l.openfeed_mappings(candidates,{'digest1':1,'digest2':1,'digest3':2})
            with self.assertRaises(ValueError):l.openfeed_mappings(candidates,{'digest1':1,'digest2':second,'digest3':3})
            self.assertEqual(l.openfeed_mappings(candidates,{'digest1':1,'digest2':second,'digest3':2}),{'digest1':1,'digest2':second,'digest3':2})
            l.manual(1,d,'5','Synthetic new','Income','income')
            name=l.backup();self.assertTrue(l.backup_status()['encrypted'])
            with l.open_backup(name) as stream:
                recovered=p/'restored.sqlite3';recovered.write_bytes(stream.read())
            self.assertFalse(recovered.read_bytes().startswith(b'SQLite format 3'))
            with self.assertRaises(ValueError):Ledger(l.path,'wrong-but-long-enough-password')
            restored=Ledger(recovered,password)
            self.assertTrue(restored.integrity()['ok']);self.assertEqual(restored.stats()['transactions'],2)
            self.assertEqual(restored.openfeed_mappings(candidates)['digest2'],second)
            self.assertEqual(Planning(restored).view()['bill_schedules'][0]['label'],'Synthetic recurring bill')
            self.assertEqual(Planning(restored).view()['bill_schedules'][0]['match_mode'],'contains')
            self.assertEqual(Planning(restored).view()['commitments'][0]['status'],'paid')
            with sqlite3.connect(old) as c:self.assertEqual(c.execute('SELECT count(*) FROM transactions').fetchone()[0],1)
    def test_invalid_or_already_migrated(self):
        with tempfile.TemporaryDirectory() as f:
            l=Ledger(Path(f)/'finance.sqlite3');Planning(l)
            with self.assertRaises(ValueError):l.enable_encryption('short')
            self.assertFalse(l.backup_status()['encrypted'])
            l.enable_encryption('synthetic password for test')
            with self.assertRaises(ValueError):l.enable_encryption('another synthetic test password')
if __name__=='__main__':unittest.main()
