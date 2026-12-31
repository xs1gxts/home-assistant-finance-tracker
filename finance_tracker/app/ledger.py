import csv, io, hashlib, sqlite3, re, os, json, threading, tempfile, shutil
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, label TEXT NOT NULL UNIQUE, provider TEXT NOT NULL, type TEXT NOT NULL CHECK(type IN ('cash','savings','debt','investment','super')), currency TEXT NOT NULL DEFAULT 'AUD');
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), posted_date TEXT NOT NULL, amount_minor INTEGER NOT NULL, description TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id), kind TEXT NOT NULL CHECK(kind IN ('income','expense','transfer','refund','review')), running_balance_minor INTEGER, signature TEXT, source TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS tx_date_id ON transactions(posted_date,id);
CREATE INDEX IF NOT EXISTS tx_category_date ON transactions(category_id,posted_date);
CREATE INDEX IF NOT EXISTS tx_account_date ON transactions(account_id,posted_date);
CREATE INDEX IF NOT EXISTS tx_signature ON transactions(account_id,signature);
CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), sha256 TEXT NOT NULL, imported_at TEXT NOT NULL, inserted INTEGER NOT NULL, skipped INTEGER NOT NULL, UNIQUE(account_id,sha256));
CREATE TABLE IF NOT EXISTS balance_snapshots(id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), as_of TEXT NOT NULL, amount_minor INTEGER NOT NULL, source TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS snapshots_account_date ON balance_snapshots(account_id,as_of,id);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""
CATEGORIES = ['Uncategorised','Groceries','Fuel','Vehicle','Dining','Shopping','Subscriptions','Bills','Income','Interest','Transfers','Fees','Entertainment','Health','Other']
ACCOUNTS = [('Smart Access','CommBank','cash'),('NetBank Saver','CommBank','savings'),('StepPay','CommBank','debt'),('Vanguard Personal Investor','Vanguard','investment'),('UniSuper','UniSuper','super'),('Cash','Manual','cash')]
RULES = [('Groceries',r'\b(woolworths|coles|drakes|aldi|iga)\b'),('Fuel',r'\b(ampol|bp|caltex|7-eleven|shell|freedom fuels|eg fuel)\b'),('Vehicle',r'\b(supercheap|repco|registration|rego)\b'),('Dining',r'\b(mcdonald|kfc|hungry jack|doordash|uber eats|zarraffa)\b'),('Subscriptions',r'\b(netflix|spotify|disney\+?|youtube premium)\b'),('Bills',r'\b(telstra|optus|vodafone|electricity|insurance)\b'),('Fees',r'\b(fee|late fee)\b'),('Interest',r'\binterest\b'),('Income',r'\b(salary|payroll|wages)\b')]
def stamp(): return datetime.now(timezone.utc).isoformat()
def money(s):
    try:
        v=Decimal(str(s).strip().replace('$','').replace(',',''))
        if not v.is_finite() or v != v.quantize(Decimal('.01')) or abs(v)>Decimal('1000000000'): raise ValueError
        return int(v*100)
    except (InvalidOperation,ValueError,TypeError): raise ValueError('Invalid dollar amount (maximum two decimal places).')
def day(s):
    for fmt in ('%Y-%m-%d','%d/%m/%Y','%d-%m-%Y','%d/%m/%y'):
        try: return datetime.strptime(str(s).strip(),fmt).date().isoformat()
        except ValueError: pass
    raise ValueError('Invalid date. Use YYYY-MM-DD or DD/MM/YYYY.')
def classify(desc, amount, account_type):
    if re.search(r'\b(transfer|steppay repayment|step pay repayment|repayment)\b',desc,re.I):
        return 'Transfers','review'
    if account_type in ('investment','super','debt'): return 'Uncategorised','review'
    for cat, pat in RULES:
        if re.search(pat,desc,re.I):
            if amount > 0 and cat not in ('Income','Interest'): return cat,'refund'
            if amount < 0 and cat in ('Income','Interest'): return 'Uncategorised','review'
            return cat, 'income' if amount>0 else 'expense'
    return 'Uncategorised','review'
def parse_csv(raw):
    if len(raw.encode('utf-8'))>2_000_000: raise ValueError('File exceeds 2 MB.')
    try: rows=list(csv.reader(io.StringIO(raw.lstrip('\ufeff')),strict=True))
    except csv.Error: raise ValueError('Invalid CSV.')
    rows=[r for r in rows if any(x.strip() for x in r)]
    if not rows: raise ValueError('No transactions found.')
    header=[re.sub(r'[^a-z]','',x.lower()) for x in rows[0]]
    aliases={'date':('date','transactiondate','posteddate'),'amount':('amount','transactionamount'),'description':('description','transactiondetails','details','transactiondescription'),'balance':('balance','accountbalance','runningbalance')}
    mapping={}
    for key,names in aliases.items():
        mapping[key]=next((i for i,v in enumerate(header) if v in names),None)
    if all(mapping[k] is not None for k in ('date','amount','description')):
        rows=rows[1:]
    else:
        if len(rows[0]) not in (3,4): raise ValueError('Expected NetBank date, amount, description, optional balance.')
        mapping={'date':0,'amount':1,'description':2,'balance':3 if len(rows[0])==4 else None}
    if not rows or len(rows)>10000: raise ValueError('Use 1–10,000 rows per file.')
    result=[]
    for i,r in enumerate(rows,1):
        try:
            d=day(r[mapping['date']]); a=money(r[mapping['amount']]); desc=r[mapping['description']].strip()
            b=money(r[mapping['balance']]) if mapping['balance'] is not None and r[mapping['balance']].strip() else None
            if not desc or len(desc)>1000 or not a: raise ValueError('Empty description or zero amount.')
        except (IndexError,ValueError) as e: raise ValueError(f'CSV data row {i}: {e}') from None
        sig=hashlib.sha256(json.dumps([d,a,' '.join(desc.casefold().split()),b],ensure_ascii=False).encode()).hexdigest()
        result.append({'posted_date':d,'amount_minor':a,'description':desc,'running_balance_minor':b,'signature':sig})
    return result

class Ledger:
    def __init__(self,path,passphrase=None):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True); self.backup_lock=threading.Lock()
        self.db_lock=threading.RLock()
        self.passphrase=passphrase
        if passphrase is not None:
            if not self.path.is_file(): raise ValueError('Encrypted database is missing.')
            try:
                with self.db() as c:
                    if c.execute('PRAGMA user_version').fetchone()[0]!=2:raise ValueError('Invalid encrypted database schema.')
            except Exception:raise ValueError('Could not unlock the encrypted database.') from None
        with self.db() as c:
            c.execute('PRAGMA journal_mode=WAL')
            version=c.execute('PRAGMA user_version').fetchone()[0]
            if version>2: raise RuntimeError('Database created by newer version.')
            c.executescript(SCHEMA)
            c.executemany('INSERT OR IGNORE INTO categories(name) VALUES(?)',[(x,) for x in CATEGORIES])
            c.executemany('INSERT OR IGNORE INTO accounts(label,provider,type) VALUES(?,?,?)',ACCOUNTS)
            c.executemany('INSERT OR IGNORE INTO settings VALUES(?,?)',[('timezone','Australia/Brisbane'),('payday','Wednesday'),('income','variable')])
            if version<1: c.execute('PRAGMA user_version=1')
    @staticmethod
    def cipher_connection(path,passphrase=None):
        from sqlcipher3 import dbapi2 as driver
        c=driver.connect(str(path),timeout=10)
        try:
            if passphrase is not None:
                # SQLCipher PRAGMA does not support bound parameters. Quote as a SQL literal.
                c.execute("PRAGMA key = '"+passphrase.replace("'","''")+"'")
                if not c.execute('PRAGMA cipher_version').fetchone():raise RuntimeError('SQLCipher unavailable.')
                c.execute('PRAGMA temp_store=MEMORY')
            c.row_factory=driver.Row
            return c
        except BaseException:c.close();raise
    @contextmanager
    def db(self):
        with self.db_lock:
            if self.passphrase is None:
                c=sqlite3.connect(self.path,timeout=10);c.row_factory=sqlite3.Row
            else:c=self.cipher_connection(self.path,self.passphrase)
            try:
                c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=10000')
                with c:yield c
            finally:c.close()
    @staticmethod
    def validate_passphrase(value):
        if not isinstance(value,str) or not 20<=len(value)<=128 or '\x00' in value or not value.strip():
            raise ValueError('Choose a separate database passphrase of 20–128 characters.')
        return value
    @staticmethod
    def checked_copy(src,dst):
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or dst.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise RuntimeError('Database copy failed integrity check.')
    @staticmethod
    def sync_file(path):
        with path.open('rb') as f:os.fsync(f.fileno())
    @staticmethod
    def sync_directory(path):
        fd=os.open(path,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    def enable_encryption(self,password):
        password=self.validate_passphrase(password)
        with self.backup_lock,self.db_lock:
            if self.passphrase is not None:raise ValueError('Database is already encrypted.')
            target=self.path.parent/'finance-encrypted.sqlite3'
            if target.exists():raise ValueError('Existing encrypted database detected. Restart and unlock it.')
            if not self.path.is_file():raise ValueError('Original ledger missing.')
            fd,tmp=tempfile.mkstemp(prefix='.encrypted-',suffix='.tmp',dir=target.parent);os.close(fd);temp=Path(tmp)
            try:
                src=self.cipher_connection(self.path)
                try:
                    # Plain and cipher databases have different page layouts; export
                    # logical schema and records rather than copying raw pages.
                    version=src.execute('PRAGMA user_version').fetchone()[0]
                    if version!=2:raise RuntimeError('Unsupported database version.')
                    src.execute('ATTACH DATABASE ? AS encrypted KEY ?',(str(temp),password))
                    src.execute("SELECT sqlcipher_export('encrypted')")
                    src.execute('PRAGMA encrypted.user_version=2')
                    src.commit()
                    src.execute('DETACH DATABASE encrypted')
                finally:src.close()
                # Verify the actual encrypted on-disk copy with a fresh connection.
                with temp.open('rb') as f:
                    if f.read(16)==b'SQLite format 3\x00':raise RuntimeError('Database copy is not encrypted.')
                check=self.cipher_connection(temp,password)
                try:
                    if check.execute('PRAGMA user_version').fetchone()[0]!=2 or check.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Encrypted copy verification failed.')
                finally:check.close()
                self.sync_file(temp);os.replace(temp,target)
                self.path=target;self.passphrase=password
                self.sync_directory(target.parent)
                # A missing encrypted file must not silently reopen an obsolete plaintext ledger.
                marker=target.parent/'finance-encryption-enabled'
                with marker.open('wb') as f:
                    f.write(b'1\n');f.flush();os.fsync(f.fileno())
                self.sync_directory(target.parent)
            finally:temp.unlink(missing_ok=True)
    def backup_folder(self):
        return self.path.parent/('encrypted-backups' if self.passphrase is not None else 'backups')
    def openfeed_mappings(self,candidates,selected=None):
        # This preparation step persists only a digest and the local ledger ID.
        # No account identifiers, access tokens, balances or transactions are stored.
        if self.passphrase is None:raise ValueError('Encrypt the ledger in Reports before saving account mappings.')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS openfeed_mappings(provider_digest TEXT PRIMARY KEY,local_id INTEGER NOT NULL UNIQUE REFERENCES accounts(id))')
            if selected is not None:
                if not isinstance(selected,dict) or set(selected)!=set(candidates):raise ValueError('Map every displayed CommBank account, or explicitly leave it unmapped.')
                ids=[v for v in selected.values() if v is not None]
                if any(type(v) is not int for v in ids) or len(set(ids))!=len(ids):raise ValueError('Choose a distinct local account for each bank account.')
                for key,id in selected.items():
                    if id is None:continue
                    a=self.account(c,id)
                    if a['provider'].casefold()!='commbank' or a['type']!=candidates[key]['type']:raise ValueError('Choose a matching CommBank account type.')
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='openfeed_windows'").fetchone():
                    frozen={r[0]:r[1] for r in c.execute('SELECT provider_digest,local_id FROM openfeed_windows')}
                    if frozen:
                        if {k:v for k,v in selected.items() if v is not None}!=frozen:raise ValueError('Previously activated account mappings are locked to protect import history.')
                        return frozen
                # Replacing a mapping is safe before the first live import.
                for key in candidates:c.execute('DELETE FROM openfeed_mappings WHERE provider_digest=?',(key,))
                for key,id in selected.items():
                    if id is None:continue
                    if c.execute('SELECT 1 FROM openfeed_mappings WHERE local_id=?',(id,)).fetchone():raise ValueError('Local account is already mapped to another bank account.')
                    c.execute('INSERT INTO openfeed_mappings VALUES(?,?)',(key,id))
            return {r[0]:r[1] for r in c.execute('SELECT provider_digest,local_id FROM openfeed_mappings') if r[0] in candidates}
    def account(self,c,id):
        row=c.execute('SELECT * FROM accounts WHERE id=?',(id,)).fetchone()
        if row is None: raise ValueError('Select a valid account.')
        return row
    def accounts(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("""SELECT a.*,s.amount_minor AS balance_minor,s.as_of,s.source AS balance_source
            FROM accounts a LEFT JOIN balance_snapshots s ON s.id=(SELECT id FROM balance_snapshots WHERE account_id=a.id AND as_of<=? ORDER BY as_of DESC,id DESC LIMIT 1) ORDER BY a.id""",(datetime.now(timezone(timedelta(hours=10))).date().isoformat(),))]
    def create_account(self,label,provider,typ):
        label=str(label).strip(); provider=str(provider).strip()
        if not label or not provider or len(label)>100 or len(provider)>100 or typ not in ('cash','savings','debt','investment','super'): raise ValueError('Invalid account.')
        with self.db() as c:
            try: return c.execute('INSERT INTO accounts(label,provider,type) VALUES(?,?,?)',(label,provider,typ)).lastrowid
            except Exception as e:
                if type(e).__name__=='IntegrityError':raise ValueError('Account label already exists.') from None
                raise
    def snapshot(self,id,d,amount):
        d=day(d); a=money(amount)
        if d>datetime.now(timezone(timedelta(hours=10))).date().isoformat(): raise ValueError('Balance date cannot be in the future.')
        with self.db() as c:
            acc=self.account(c,id)
            if acc['type']=='debt' and a<0: raise ValueError('Enter debt owed as a positive amount.')
            c.execute('INSERT INTO balance_snapshots(account_id,as_of,amount_minor,source) VALUES(?,?,?,?)',(id,d,a,'manual'))
            c.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
    def _plan(self,c,id,raw):
        acc=self.account(c,id)
        if acc['type'] not in ('cash','savings'): raise ValueError('CSV import currently supports cash/savings accounts only.')
        rows=parse_csv(raw); digest=hashlib.sha256(raw.encode()).hexdigest()
        exact=c.execute('SELECT 1 FROM imports WHERE account_id=? AND sha256=?',(id,digest)).fetchone()
        counts=Counter(r['signature'] for r in rows); seen=Counter()
        existing=Counter({r[0]:r[1] for r in c.execute('SELECT signature,COUNT(*) FROM transactions WHERE account_id=? AND signature IS NOT NULL GROUP BY signature',(id,))})
        for r in rows:
            sig=r['signature']; seen[sig]+=1
            r['duplicate']=bool(exact or seen[sig]<=existing[sig])
            r['category'],r['kind']=classify(r['description'],r['amount_minor'],acc['type'])
        ambiguous=any(r['duplicate'] and r['running_balance_minor'] is None for r in rows) and not exact
        return digest,rows,ambiguous,bool(exact)
    def preview(self,id,raw):
        with self.db() as c:
            digest,rows,ambiguous,exact=self._plan(c,id,raw)
            return {'rows':rows[:100],'total':len(rows),'new':sum(not r['duplicate'] for r in rows),'duplicates':sum(r['duplicate'] for r in rows),'ambiguous':ambiguous,'exact':exact,'sha256':digest}
    def commit(self,id,raw,review=False,expected=None,automatic=False):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            digest,rows,ambiguous,exact=self._plan(c,id,raw)
            if expected!=digest: raise ValueError('Preview the same file first.')
            if automatic and c.execute('SELECT 1 FROM imports WHERE account_id!=? AND sha256=?',(id,digest)).fetchone():
                raise ValueError('Same file was imported for another account; check the account assignment.')
            if exact: return {'inserted':0,'skipped':len(rows)}
            if automatic:
                signature_counts=Counter(r['signature'] for r in rows)
                if ambiguous or any(r['running_balance_minor'] is None and signature_counts[r['signature']]>1 for r in rows):raise ValueError('Possible duplicate without running balance; review manually.')
                if any(r['posted_date']>datetime.now(timezone(timedelta(hours=10))).date().isoformat() for r in rows):raise ValueError('Future transaction dates; review manually.')
                # Only unattended append of genuinely non-overlapping dates. Exact matching
                # rows with running balances can be skipped, but new rows on existing dates need review.
                existing_dates={r[0] for r in c.execute('SELECT DISTINCT posted_date FROM transactions WHERE account_id=?',(id,))}
                if any(not r['duplicate'] and r['posted_date'] in existing_dates for r in rows):
                    raise ValueError('New rows overlap existing transaction dates; review manually.')
            if ambiguous and not review: raise ValueError('Review possible identical transactions without balances before confirming.')
            n=0
            for r in rows:
                if r['duplicate']: continue
                self._insert(c,id,r['posted_date'],r['amount_minor'],r['description'],r['category'],r['kind'],r['running_balance_minor'],r['signature'],'netbank_csv'); n+=1
            c.execute('INSERT INTO imports(account_id,sha256,imported_at,inserted,skipped) VALUES(?,?,?,?,?)',(id,digest,stamp(),n,len(rows)-n))
            return {'inserted':n,'skipped':len(rows)-n}
    def _insert(self,c,id,d,a,desc,cat,kind,b=None,sig=None,source='manual'):
        if source!='openfeed' and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='openfeed_windows'").fetchone() and c.execute('SELECT 1 FROM openfeed_windows WHERE local_id=? AND cutover<=?',(id,d)).fetchone():raise ValueError('Date belongs to the Openfeed import window; do not import CSV or manual transactions there.')
        if source!='redbark' and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bank_bindings'").fetchone() and c.execute('SELECT 1 FROM bank_bindings WHERE local_id=? AND cutover<=? AND last_read>=?',(id,d,d)).fetchone():raise ValueError('Date overlaps a bank feed window; reconcile before importing manual history.')
        category=c.execute('SELECT id FROM categories WHERE name=?',(cat,)).fetchone()
        if not category: raise ValueError('Invalid category.')
        if kind not in ('income','expense','transfer','refund','review'): raise ValueError('Invalid transaction type.')
        if (kind=='income' or kind=='refund') and a<0 or kind=='expense' and a>0: raise ValueError('Amount sign does not match transaction type.')
        c.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
        return c.execute('INSERT INTO transactions(account_id,posted_date,amount_minor,description,category_id,kind,running_balance_minor,signature,source) VALUES(?,?,?,?,?,?,?,?,?)',(id,d,a,desc,category[0],kind,b,sig,source)).lastrowid
    def manual(self,id,d,amount,desc,cat,kind):
        d=day(d); a=money(amount); desc=str(desc).strip()
        if not desc or len(desc)>1000 or not a: raise ValueError('Description and non-zero amount required.')
        with self.db() as c:
            self.account(c,id); return self._insert(c,id,d,a,desc,cat,kind)
    def edit(self,id,cat,kind):
        with self.db() as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='transfer_pairs'").fetchone() and c.execute('SELECT 1 FROM transfer_pairs WHERE negative_id=? OR positive_id=?',(id,id)).fetchone(): raise ValueError('Unlink the transfer in Planning before editing.')
            row=c.execute('SELECT amount_minor FROM transactions WHERE id=?',(id,)).fetchone()
            category=c.execute('SELECT id FROM categories WHERE name=?',(cat,)).fetchone()
            if not row or not category or kind not in ('income','expense','transfer','refund','review'): raise ValueError('Invalid transaction/category/type.')
            a=row[0]
            if (kind in ('income','refund') and a<0) or (kind=='expense' and a>0): raise ValueError('Amount sign does not match transaction type.')
            c.execute('UPDATE transactions SET category_id=?,kind=? WHERE id=?',(category[0],kind,id))
            c.execute("UPDATE settings SET value='' WHERE key='coverage_review_date'")
    def transactions(self,limit=500,offset=0,search='',account=None,category='',kind=''):
        if len(search)>100 or len(category)>100: raise ValueError('Filter too long.')
        if kind and kind not in ('income','expense','transfer','refund','review'): raise ValueError('Invalid transaction type.')
        clauses=[];params=[]
        if search:clauses.append('instr(lower(t.description),lower(?))>0');params.append(search)
        if account is not None:clauses.append('t.account_id=?');params.append(account)
        if category:clauses.append('c.name=?');params.append(category)
        if kind:clauses.append('t.kind=?');params.append(kind)
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT t.*,a.label AS account,c.name AS category FROM transactions t JOIN accounts a ON a.id=t.account_id JOIN categories c ON c.id=t.category_id'+where+' ORDER BY posted_date DESC,t.id DESC LIMIT ? OFFSET ?',(*params,limit,offset))]
    def stats(self):
        with self.db() as c:
            return dict(c.execute("SELECT COUNT(*) AS transactions, COALESCE(SUM(kind='review'),0) AS review, COUNT(DISTINCT account_id) AS imported_accounts FROM transactions").fetchone())
    def export_rows(self):
        with self.db() as c:
            c.execute('BEGIN')
            yield from c.execute("""SELECT t.posted_date,t.amount_minor,t.description,t.kind,a.label account,ca.name category
                FROM transactions t JOIN accounts a ON a.id=t.account_id JOIN categories ca ON ca.id=t.category_id
                ORDER BY t.posted_date DESC,t.id DESC""")
    def backup_status(self):
        with self.backup_lock:
            folder=self.backup_folder()
            files=[]
            for p in sorted(folder.glob('*.sqlite3'),reverse=True):
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}\.sqlite3',p.name) or p.is_symlink() or not p.is_file():continue
                st=p.stat();files.append({'name':p.name,'bytes':st.st_size,'modified':datetime.fromtimestamp(st.st_mtime,timezone.utc).isoformat()})
            return {'backups':files,'database_bytes':self.path.stat().st_size,'free_bytes':shutil.disk_usage(self.path.parent).free,'encrypted':self.passphrase is not None}
    def integrity(self):
        with self.db() as c:
            c.execute('BEGIN')
            ok=c.execute('PRAGMA quick_check').fetchall()
            fk=c.execute('PRAGMA foreign_key_check').fetchone()
            return {'ok':len(ok)==1 and ok[0][0]=='ok' and fk is None}
    def open_backup(self,name):
        if not isinstance(name,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}\.sqlite3',name):raise ValueError('Invalid backup name.')
        with self.backup_lock:
            path=self.backup_folder()/name
            if not path.is_file() or path.is_symlink():raise ValueError('Backup not found.')
            # Open under the lock; file descriptor stays valid if a later backup replaces the name.
            return path.open('rb')
    def backup(self):
        with self.backup_lock:
            folder=self.backup_folder();folder.mkdir(exist_ok=True)
            dest=folder/(datetime.now(timezone(timedelta(hours=10))).date().isoformat()+'.sqlite3')
            fd,tmp=tempfile.mkstemp(prefix='.backup-',suffix='.tmp',dir=folder);os.close(fd);temp=Path(tmp)
            try:
                with self.db() as c:
                    dst=sqlite3.connect(temp) if self.passphrase is None else self.cipher_connection(temp,self.passphrase)
                    try:
                        self.checked_copy(c,dst)
                    finally:dst.close()
                with temp.open('rb') as f:os.fsync(f.fileno())
                os.replace(temp,dest)
                for p in sorted(folder.glob('*.sqlite3'),reverse=True)[7:]:
                    if re.fullmatch(r'\d{4}-\d{2}-\d{2}\.sqlite3',p.name) and not p.is_symlink():p.unlink()
                return dest.name
            finally:temp.unlink(missing_ok=True)
