"""Opt-in local CSV inbox. No external bank network or credentials."""
import os, stat, uuid, threading, time, hashlib, csv, io, re
from contextlib import contextmanager
from ledger import stamp, parse_csv
FOLDERS={'smart_access':'Smart Access','netbank_saver':'NetBank Saver'}
MAX_BYTES=2_000_000
MAX_FILES=10
SCHEMA="""
CREATE TABLE IF NOT EXISTS inbox_history(id INTEGER PRIMARY KEY,at TEXT NOT NULL,folder TEXT NOT NULL,job TEXT NOT NULL,outcome TEXT NOT NULL,inserted INTEGER NOT NULL,skipped INTEGER NOT NULL,detail TEXT NOT NULL);
"""
@contextmanager
def directory(parent,name=None,create=False):
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    if create:
        try:os.mkdir(parent if name is None else name,0o700,dir_fd=None if name is None else parent)
        except FileExistsError:pass
    fd=os.open(parent if name is None else name,flags,dir_fd=None if name is None else parent)
    try:yield fd
    finally:os.close(fd)
def regular(fd,name):
    try:s=os.stat(name,dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError:return False
    return stat.S_ISREG(s.st_mode) and s.st_nlink==1
def read_file(fd,name):
    # Never follow symlinks, read special files or hard links.
    f=os.open(name,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW,dir_fd=fd)
    with os.fdopen(f,'rb') as handle:
        before=os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1:raise ValueError('Not a standalone regular CSV file.')
        if before.st_size>MAX_BYTES:raise ValueError('File exceeds 2 MB.')
        raw=handle.read(MAX_BYTES+1);after=os.fstat(handle.fileno())
        if len(raw)>MAX_BYTES:raise ValueError('File exceeds 2 MB.')
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('File changed during read; retry only after copy completes.')
        return raw.decode('utf-8-sig')
def validate_format(raw):
    # Require a NetBank-shaped 3/4 column export, not a generic ledger or arbitrary spreadsheet.
    rows=[r for r in csv.reader(io.StringIO(raw),strict=True) if any(x.strip() for x in r)]
    if not rows or len(rows[0]) not in (3,4) or any(len(r)!=len(rows[0]) for r in rows):
        raise ValueError('Expected consistent 3- or 4-column NetBank CSV.')
    header=[re.sub(r'[^a-z]','',x.lower()) for x in rows[0]]
    if header[0] in ('date','transactiondate','posteddate'):
        if header[1] not in ('amount','transactionamount') or header[2] not in ('description','transactiondetails','details','transactiondescription') or (len(header)==4 and header[3] not in ('balance','accountbalance','runningbalance')):
            raise ValueError('Unsupported column order; use NetBank CSV.')
    parse_csv(raw)
class Inbox:
    def __init__(self,ledger,root,config,notify=None):
        self.ledger=ledger;self.root=str(root);self.config=config;self.notify=notify
        self.lock=threading.Lock();self.state='Not scanned';self.last=None
        with ledger.db() as c:c.executescript(SCHEMA)
    def enabled(self):return self.config.get('inbox_enabled') is True
    def view(self):
        with self.ledger.db() as c:
            history=[dict(r) for r in c.execute('SELECT at,folder,job,outcome,inserted,skipped,detail FROM inbox_history ORDER BY id DESC LIMIT 20')]
        return {'enabled':self.enabled(),'state':self.state,'last_scan':self.last,'folders':list(FOLDERS),'history':history}
    def record(self,folder,job,outcome,detail,inserted=0,skipped=0):
        with self.ledger.db() as c:
            c.execute('INSERT INTO inbox_history(at,folder,job,outcome,inserted,skipped,detail) VALUES(?,?,?,?,?,?,?)',(stamp(),folder,job,outcome,inserted,skipped,detail))
            c.execute('DELETE FROM inbox_history WHERE id NOT IN (SELECT id FROM inbox_history ORDER BY id DESC LIMIT 200)')
    def process(self,folder,processing,review,job,account):
        if not regular(processing,job):return False
        try:
            raw=read_file(processing,job);validate_format(raw)
            result=self.ledger.commit(account,raw,expected=hashlib.sha256(raw.encode()).hexdigest(),automatic=True)
        except (ValueError,UnicodeError,csv.Error):
            # No row values or bank details in event text. Keep raw file for manual review.
            os.rename(job,job,src_dir_fd=processing,dst_dir_fd=review)
            self.record(folder,job,'review','Invalid, ambiguous or overlapping CSV. Inspect held file and use manual preview.')
            return True
        self.record(folder,job,'imported','Imported; original CSV removed after commit.',result['inserted'],result['skipped'])
        # SQLite commit happened first; a crash before deletion safely replays the exact file.
        os.unlink(job,dir_fd=processing)
        return True
    def scan(self):
        if not self.enabled():return
        if not self.lock.acquire(blocking=False):return
        changed=0
        try:
            self.state='Scanning';self.last=stamp()
            with directory(self.root,create=True) as root:
                for folder,label in FOLDERS.items():
                    with self.ledger.db() as c:
                        a=c.execute("SELECT id FROM accounts WHERE label=? AND provider='CommBank' AND type IN ('cash','savings')",(label,)).fetchone()
                    if a is None:continue
                    with directory(root,folder,True) as fd, directory(fd,'_processing',True) as proc, directory(fd,'_review',True) as review:
                        # Resume interrupted claimed files before claiming new ones.
                        for job in sorted(os.listdir(proc)):
                            if changed>=MAX_FILES:break
                            if re.fullmatch(r'[a-f0-9]{32}\.csv',job) and self.process(folder,proc,review,job,a['id']):changed+=1
                        for name in sorted(os.listdir(fd)):
                            if changed>=MAX_FILES:break
                            if not name.lower().endswith('.ready.csv') or not regular(fd,name):continue
                            job=uuid.uuid4().hex+'.csv'
                            os.rename(name,job,src_dir_fd=fd,dst_dir_fd=proc)
                            if self.process(folder,proc,review,job,a['id']):changed+=1
            self.state='Scan complete'
        except Exception:
            self.state='Scan interrupted; check folder access and scan again. Claimed files retained unless already handled.'
        finally:
            self.lock.release()
        if changed and self.config.get('inbox_notify') is True and self.notify:
            try:self.notify('POST','services/persistent_notification/create',{'title':'Finance CSV inbox','message':'Bank CSV files have been processed. Open Finance to check import results.','notification_id':'finance_csv_inbox'})
            except Exception:pass
    def loop(self):
        while True:
            self.scan();time.sleep(60)
