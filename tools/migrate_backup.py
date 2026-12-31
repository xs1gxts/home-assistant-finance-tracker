"""Offline migration of a trusted Finance Tracker backup to a NEW empty add-on DB.
Run only on a machine with direct, authorized access to private add-on data.
Both instances must be STOPPED. Does not infer or discover destination paths.
"""
import argparse, os, sqlite3, tempfile
from pathlib import Path

MUST_HAVE={'accounts','categories','transactions','imports','balance_snapshots','settings','budgets','goals','commitments','transfer_pairs','planning_accounts','portfolio_sets','portfolio_positions','portfolio_quotes','portfolio_activity','insight_coverage','insight_goal_plan','insight_options'}
FINANCIAL=MUST_HAVE-{'accounts','categories','settings','planning_accounts'}|{'bank_bindings','bank_remote_transactions'}
def check(c):
    if c.execute('PRAGMA user_version').fetchone()[0]!=2:raise ValueError('Unexpected database version.')
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not MUST_HAVE<=tables:raise ValueError('Backup is not a v1 Finance Tracker database.')
    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Database checks failed.')
    return tables
def readonly(p):
    c=sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)
    c.execute('PRAGMA trusted_schema=OFF');return c
def migrate(source,dest):
    source,dest=Path(source).absolute(),Path(dest).absolute()
    if source.is_symlink() or dest.is_symlink() or source.resolve()==dest.resolve():raise ValueError('Invalid source or destination.')
    if not source.is_file() or dest.name!='finance.sqlite3' or not dest.parent.is_dir():raise ValueError('Provide the actual backup and known new private finance.sqlite3 path.')
    for p in (source,dest):
        if any(Path(str(p)+suffix).exists() for suffix in ('-wal','-shm','-journal')):raise ValueError('SQLite sidecars exist; stop the service and use an online backup, not an active DB.')
    with readonly(source) as c:
        check(c)
        if dest.exists():
            with readonly(dest) as target:
                tables=check(target)
                if any(target.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in FINANCIAL&tables) or target.execute('SELECT count(*) FROM accounts').fetchone()[0]!=6:raise ValueError('Destination is not an empty new installation. No changes made.')
        fd,tmp=tempfile.mkstemp(prefix='.finance-migrate-',suffix='.tmp',dir=dest.parent);os.close(fd);tmp=Path(tmp)
        try:
            with sqlite3.connect(tmp) as new:
                c.backup(new);check(new)
            with tmp.open('rb') as f:os.fsync(f.fileno())
            if dest.exists():
                # Preserve the empty destination separately; refuse to overwrite an earlier migration copy.
                previous=dest.with_name('finance.before-migration.sqlite3')
                if previous.exists():raise ValueError('Previous migration copy already exists.')
                os.link(dest,previous)
            os.replace(tmp,dest)
        finally:tmp.unlink(missing_ok=True)
    print('Verified backup copied to new database. Original source preserved.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup');p.add_argument('destination')
    p.add_argument('--both-stopped-and-new-destination',action='store_true',required=True)
    a=p.parse_args();migrate(a.backup,a.destination)
