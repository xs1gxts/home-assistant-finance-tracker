# Finance Tracker 1.0.0 — Phase 9 release candidate

## Upgrade from Phase 8
1. Create a full Home Assistant backup including Finance Tracker and its data; retain an off-device copy. Also use Reports > Backup now and download the database copy if desired. **Do not rely on a same-day automatic backup alone**: the daily copy is replaced when a newer verified copy is made.
2. Stop Finance Tracker. Replace the local add-on source folder with the included finance_tracker folder. Keep the slug finance_tracker and do not uninstall.
3. Reload local add-ons, update/rebuild to version 1.0.0 and start. Existing /data/finance.sqlite3, add-on options, HA bridge state and all financial tables remain. No new permissions, dependencies or external financial services are required.
4. Open Finance, sign in, verify the balances/transaction counts and go to Reports > Data management. Check database, create a backup and download it to a trusted device.
5. Complete the device acceptance checklist below.

## Changes
- Race-safe backup creation using a serialized lock, unique temporary files, SQLite online backup, full integrity and foreign-key checks, atomic replacement and up to seven daily copies. On failure the old copy stays intact. The daily backup on startup and existing manual backups still work.
- Reports shows backup dates/sizes, version, main database size and available storage. Authenticated download of named local copies only; no general file reading or destructive web restore. Database quick check plus foreign-key check is available on demand. The database size metric excludes separate WAL/SHM files.
- Query indexes for transaction date and category, 100-row dashboard pagination, streaming SQL cursor plus disk-spooled consistent CSV export, integer-cent formatting, consistent read snapshots for planning and portfolio views.
- Request concurrency limited to 16, socket timeout 20 seconds, strict JSON body/framing and existing login throttling/session/CSRF protections retained. CSV spreadsheet formula-prefix protection; no sensitive detailed logs.
- Form double-submit guard, expired-session reload, reliable Brisbane date formatting, narrow-screen CSS, keyboard textarea focus and wrapping. Future-dated balance snapshots are rejected for new input; pre-existing future records remain in the DB but are not shown as confirmed current balances until their date.
- Same local-first architecture as previous phases; no bank or investment account passwords, no subscription API, no direct financial payments.

## Backup and recovery
The internal SQLite snapshots are in the add-on private /data/backups folder, named YYYY-MM-DD.sqlite3. Daily/manual copies for the same Brisbane calendar day overwrite the earlier same-day copy only after a successful new verification. Keep downloaded copies or full Home Assistant backups separately for more history. The DB contains sensitive financial records and is not encrypted by the application; store copies privately on encrypted storage. Do not share CSV or backup files in chat.

Preferred recovery: use a full Home Assistant backup containing the add-on and its data, following your Home Assistant restoration interface. Save a new full backup of the current installation first if possible. A raw SQLite copy is not a full add-on backup (does not include add-on options or HA reminder state). For database-only recovery, a person with authorized maintenance access to the add-on's private persistent data directory should stop the add-on, preserve the entire existing data directory elsewhere including any WAL/SHM files, verify the downloaded backup with SQLite integrity_check and foreign_key_check, then replace finance.sqlite3 with the checked backup and ensure no old WAL/SHM sidecars remain at the active path before restarting. Do not restore by copying into a running database. If unsure, use the Home Assistant backup restore route rather than editing private data. Keep the original files until acceptance passes. No automatic rollback or destructive restore has been added.

## Device acceptance checklist
- [ ] Existing add-on starts and shows version 1.0.0 without errors. No uninstall required.
- [ ] Login works with your existing unique dashboard passphrase; sign-out prevents viewing private endpoints.
- [ ] Verify account balances, past transactions, budget categories, StepPay commitments, savings goals and existing investment/super records against Phase 8.
- [ ] Test an anonymized duplicate CSV import using preview, verify totals and ensure financial dates are correct; no extra test transactions in your real ledger.
- [ ] Wednesday payday and Wednesday–Tuesday budget dates are correct for Brisbane.
- [ ] Reports shows backup status, database check passes, download opens on a trusted device. Verify full Home Assistant backup exists separately.
- [ ] Check Overview, Accounts, Budget, Savings, Bills, Debts, Vehicle, Groceries, Investments, Insights and Reports on desktop and phone. Confirm scrolling, account selectors, forms and dashboards fit.
- [ ] If enabled, Home Assistant sensors update and reminders deliver only as configured. Amount sharing is opt-in. Verify grocery companion if you use it.
- [ ] Review eight historical weeks before using coverage-gated forecasts; estimates are not guaranteed outcomes.
- [ ] Check Home Assistant resource usage after startup, with a normal import and backup.

## Local verification record
- 55 Python tests passed (existing functionality plus concurrent backups, restoration of all modules, retention, invalid download names, database integrity, CSV consistency, future balance guard, authenticated routes/CSRF, DOM structure).
- All JavaScript syntax checks passed.
- Extracted the actual 0.8.0 ZIP, generated a synthetic database using the old modules, then opened it with 1.0.0: transaction, balance, budget, savings goal, holding and Insights allowance preserved and integrity passed.
- Synthetic 50,000 transactions, on the development host (not a Green benchmark): planning 0.033 s; portfolio 0.001 s; Insights 0.068 s; 100-row ledger page 0.001 s; export-row traversal 0.065 s; checked backup 0.196 s. Indicative one-run timings, not production guarantees.
- Chromium smoke test could not start: browser launcher present, executable missing. No visual/browser rendering or real mobile testing completed. Actual HAOS ARM64 image build and installation remain for device acceptance; no live bank data was accessed.
- No external security audit or penetration test was performed. Existing local authentication requires a unique passphrase and trusted HA ingress. Prefer HTTPS where configured; add-on options store the app passphrase, and any enabled HA sensor values may enter HA Recorder history.

## Remaining limitations
- Automatic bank imports / live balances: not enabled. Use reviewed CommBank exports and balance confirmations; StepPay manual due schedule. No verified free, permitted personal production CDR provider was found in Phase 2.
- Vanguard and UniSuper: confirmed manual balances and normalized CSV data; no native live feed or automatic market quotes. No credential scraping.
- Grocery bridge: optional companion installation; requires complete fresh grocery basket data.
- Forecasts and outlier detection use reviewed local records and user assumptions; they are not fraud determinations, guaranteed returns or complete tax calculations.
- The nine development phases have been packaged; the v1.0.0 release candidate is not certified on your specific Green until the device checks pass. The earlier setup guides remain included.
