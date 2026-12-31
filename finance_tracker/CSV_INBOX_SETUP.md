# Free CSV inbox (v1.2.0)

This feature processes exported bank files locally. It does not fetch your NetBank data, store your bank password, use credential scraping or require a subscription. Redbark remains optional and disabled; for a subscription-free setup leave redbark_enabled false and its API key blank.

## Update
Use your existing Git repository and same branch/address. Replace its source files with this release after backing up the existing app and its data. Check the diff, then publish version 1.2.0 to the same release branch. The Home Assistant Supervisor detects the version; update manually or let the already-enabled auto-update run. Do not uninstall or switch repository URL. If still using the original local app, update the finance_tracker source folder in place; migration instructions only apply if changing repository identity.

## Enable
Open Settings > Apps/Add-ons > Finance Tracker > Configuration. Set:
```yaml
inbox_enabled: true
inbox_notify: true
redbark_enabled: false
```
Keep existing other options, save, and restart. The notification option is optional; it sends a generic local Home Assistant persistent notification after files are processed (including those requiring review). It never sends merchant names or amounts. It is not a phone push unless you separately configure a Home Assistant automation.

The app now mounts only its own public configuration directory at /config, using the Home Assistant addon_config map. This is a NEW configuration mount, distinct from private /data, which retains the ledger, backups and secrets. The inbox is disabled by default because raw CSVs in the configuration share are visible to authorized Samba/HA file-access users. Enable only on a trusted local network and restrict SMB credentials and share access. No SMB port is opened by Finance Tracker. Do not expose SMB to the internet. If your Samba share cannot access the directory or you cannot restrict access, use the existing authenticated in-dashboard CSV import instead.

## Copy exported files
Use your existing authenticated Samba connection. In Windows File Explorer, open the Home Assistant network share named addon_configs or app_configs (name depends on Home Assistant version). Open the folder belonging to this installed Finance Tracker instance; use the actual repository-qualified identifier, e.g. a1b2c3d4_finance_tracker (example only; local app identifier is local_finance_tracker). The folder is created after first scan with the feature enabled. Inside it:
```
finance-inbox/
  smart_access/
    _processing/
    _review/
  netbank_saver/
    _processing/
    _review/
```
1. In NetBank, manually export a separate transaction CSV for the corresponding account. Prefer non-overlapping date ranges. Preserve a private copy of the original.
2. Copy the finished file into smart_access for Everyday Smart Access or netbank_saver for NetBank Saver. To prevent reading partial downloads, wait for the copy to finish and then rename the file so it ends with .ready.csv, e.g. my-export.ready.csv (ensure Windows shows file extensions). That rename is your explicit signal that the correct account and complete file have been selected. Don't alter it again while it's being imported.
3. On Accounts > Free automatic CSV inbox, see the history and optional Scan now. Each scan runs every 60 seconds and handles up to ten files. Click Refresh status to reload computed dashboard data (or reopen the dashboard). The existing Home Assistant bridge updates according to its original settings. Account balances, pay-week coverage and StepPay schedules still require confirmation.
4. Successful imports (including exact repeats) remove the WORKING COPY from the folder after a committed SQLite transaction. Do not use the folder as your archive. The original NetBank download is unaffected. If a scan is interrupted, a claimed file stays in _processing and will be retried; exact file replay is duplicate-safe. Invalid or uncertain files are retained in the account's _review folder under a generated job filename matching the dashboard history. Do not edit _processing files. For review, securely retrieve the held CSV, use the existing manual import preview with the correct account, resolve any ambiguity/reconcile existing records and remove your held copy only after verification. No automatic analysis of PDF/XLSX, bank account number inference or direct use of StepPay exports.

## Duplicate protections
- Exact file digest per account; identical file already imported for another account is held.
- Matching known transaction signatures with running balances can be skipped. Repeated identical transactions without running balance and any newly seen row on a previously recorded transaction date require manual review. This intentionally holds some legitimate overlapping exports rather than silently double-counting; manually inspect any overlap.
- Existing Redbark windows still block overlapping manual/import entries. This is a fallback only; no provider connection is needed.
- 2 MB file size, 10,000 rows, 3/4-column UTF-8 NetBank CSV (date, signed amount, description, optional balance), no future-dated new transactions, regular files only, no symlink traversal/hardlinks, account-specific directories. Other formats remain available only if supported through manual workflows. Identical history with different exported formatting cannot always be identified as a duplicate; verify account assignment and dates. No guessed automatic balances.

## Local testing
74 Python tests passed, including exact repeats, overlapping dates, ambiguous rows, wrong-account repeats, invalid and oversized files, symlinks/hardlinks, disabled behavior, crash replay, authenticated status/scan routes and existing functionality. JavaScript syntax checked. Actual HA Green mount, Samba directory access, notifications and UI rendering not tested on the device. Sources for mapping and Samba:
- https://contributors.home-assistant.io/apps/reference/configuration/
- https://www.home-assistant.io/common-tasks/os/
