# Phase 12C preparation: encrypted ledger and local account mapping

Version 1.2.3 is an opt-in security and account-mapping update. It does not
enable unattended requests, persist Openfeed tokens or import balances or
transactions. The app remains local and free; Openfeed's separate credit
terms still apply.

## Upgrade and encrypt

1. Update the existing repository-installed Finance Tracker. Create a Home
   Assistant backup and a Finance database backup first. Protect these copies.
2. Open Finance > Reports > Data management > Encrypt local ledger. Create
   and save a unique 20–128 character database passphrase (different from
   the dashboard and Openfeed signing-key passwords). Confirm it and the
   recovery warning. Do not send the passphrase to anyone or put it in GitHub.
3. Select Encrypt ledger. The app verifies a SQLCipher-encrypted copy and
   changes to it; the original is preserved. Confirm Storage says Encrypted,
   run Check database, and download a new encrypted backup. Verify your existing
   records are present. Do not downgrade to a release without encrypted storage.
4. Restart the add-on, sign in and provide the separate database passphrase.
   This unlocks the encrypted ledger for the running process only. It is held
   in memory, not recorded in configuration. Signing out of the dashboard
   does not lock the running ledger. Restart to clear the in-memory unlock.
   All ledger tasks wait for this unlock after restart. A lost passphrase
   cannot be recovered by the app.

## Prepare mappings

In Accounts, add a second local cash account if you have two Smart Access
accounts (provider: CommBank; choose a separate name). Re-run the Openfeed
connection test and check accounts. Match each masked bank account to its
own local account, or leave it unmapped. Select Save account mappings.
This stores a provider account digest and the local ledger ID in the encrypted
database, not the raw account ID or OAuth credentials. The local Smart Access
account used as your primary account should match your actual primary account.
This version does not alter existing balances or import transactions. Mapping
selections can be edited before the live importer is enabled.

## Recovery and limitations

The active encrypted database is /data/finance-encrypted.sqlite3. The marker
/data/finance-encryption-enabled prevents reopening stale plaintext data if
the encrypted database is missing. New rolling backups are in
/data/encrypted-backups/; keep the database passphrase separately. For restoration,
stop the app, preserve the damaged active file and its sidecars, and restore
a known-good encrypted backup to the active encrypted path (never leave old
WAL/SHM files alongside a restored database). Restart and unlock using the
backup's passphrase. Do not use the plaintext migration helper to restore
an encrypted backup. If unsure, preserve all copies and ask for support.

The older /data/finance.sqlite3, /data/backups/ and any pre-phase migration
copies remain unencrypted and are NOT automatically removed. These are
recovery copies, not a second live ledger. After verifying your encrypted
ledger and recovery backup, decide how to securely retain or dispose of the
old copies, including older HA backups. CSV exports, other external files, HA
history and ordinary add-on configuration are not protected by SQLCipher.
The database encryption does not protect against malicious host administrators,
a compromised running process or insecure external backups. Use trusted local
network access or HTTPS. No claim of regulatory certification is made.
