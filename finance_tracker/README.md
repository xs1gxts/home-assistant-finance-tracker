# v1.3.6 — UniSuper estimate from recorded returns and actual cash movements

Optional UniSuper estimate imports a user-downloaded public Super/TTR cumulative return CSV. Configure investment and contribution allocations from the member's latest confirmed statement; use actual posted contributions/deductions. See [SUPER_ESTIMATE_SETUP.md](SUPER_ESTIMATE_SETUP.md). No change to actual balances, no UniSuper login, no direct feed.

# v1.3.5 – Separate financial overview and calculated investment history

Overview now separates bank net worth, Vanguard and UniSuper. The bank figure excludes investment, super and manually tracked cash; debt is subtracted. Missing account balances are labelled as incomplete. Vanguard's indicative closing-price estimate is distinct from confirmed balances. Safe to spend is no longer displayed on Overview; backend planning continues unchanged. Calculated investment snapshots are reconstructed from dated recorded holdings, cash and prices without rewriting confirmed history.

# v1.3.4 – Optional automatic ASX prices

See [QUOTE_FEED_SETUP.md](QUOTE_FEED_SETUP.md). Opt-in encrypted EODHD key, exact AUD ASX ticker test, weekday evening quote estimates, daily request cap; confirmed balances and banking are unchanged.

# v1.3.3 – Flexible recurring payment matching

Choose Exact match (default), Contains or Starts with when configuring a recurring bill. Partial matches are literal, case/whitespace insensitive, and require at least six letters or digits of a distinctive merchant phrase. All existing rules stay exact. Exact amount, account, category, imported posted-expense status, two-day window and one-to-one uniqueness checks remain. Use Edit matching to revise only the matching rule without rescheduling due dates; existing automatic matches for that schedule are recalculated and manual overrides remain unchanged. Review any changed matches and re-confirm planning coverage.

# v1.3.2 – Recurring bills and subscriptions

Choose a repeat frequency in Bills & subscriptions (weekly, fortnightly, monthly, quarterly or yearly). Existing bills remain one-off unless converted using Make recurring. Month-end and leap-day schedules keep their original anchor, clamping to the last valid day when necessary. Due and overdue occurrences remain visible independently; the next due date is generated even before previous bills are paid. Edit, pause or cancel future occurrences after today; resume with an explicit next date. Skip or reset individual occurrences without changing the schedule. StepPay remains manual.

Optional auto-match uses a selected cash/savings account, exact bank transaction description (case/whitespace insensitive), exact amount, matching Bills or Subscriptions category and uniquely attributable posted imported expense within two days. Ambiguous matches require review. Payment status is recalculated from the ledger; manual overrides take precedence. Neither schedules nor matching create bank transactions or initiate payments. Recurring equivalents use 52 weeks / 26 fortnights per year and are estimates, not actual spending. Recurring commitments feed current safe-to-spend gating, forecasts and existing opt-in HA reminders. Keep the encrypted ledger unlocked for background reminders.

# v1.3.1 – Automatically show estimated investment values in overview

See [INVESTMENT_SETUP.md](INVESTMENT_SETUP.md). No market feed or credential changes.

# v1.3.0 – Automatic Openfeed banking imports

See [OPENFEED_LIVE.md](OPENFEED_LIVE.md). Explicitly enable only after encrypted storage and account mapping.

# v1.2.3 – Encrypted storage and Openfeed account mapping preparation

See [STORAGE_SETUP.md](STORAGE_SETUP.md). Automatic imports remain disabled.

# v1.2.2 – Openfeed temporary connection test

See OPENFEED_SETUP.md. Test OAuth and permitted CommBank accounts without adding ledger rows. No token or unlocked key is persisted; no scheduled bank requests.

# v1.2.1 – Openfeed registration preparation

See OPENFEED_SETUP.md. Generate an encrypted signing key locally and register its public JWKS. This release does not contact Openfeed or activate automatic imports.

# v1.2.0 – Subscription-free CSV inbox

See CSV_INBOX_SETUP.md for setup, review and security guidance. Existing provider integration remains disabled by default.

# Finance Tracker v1.0.0 (Phase 9 release candidate)

See RELEASE_GUIDE.md for upgrade, backup/download/recovery, security and device acceptance. All nine planned development phases are included, with manual financial data acquisition and optional HA grocery/sensor integrations.

# Phase 8 (0.8.0)

New Insights tab: reviewed Wednesday pay weeks, low/median/high cash-flow scenarios, spending trends, budget pacing, unusual-expense candidates, subscription breakdown and hypothetical savings goal projections. See INSIGHTS_SETUP.md.

# Phase 7 (0.7.0)

Vanguard holdings and manually supplied dated AUD pricing, investment activity, UniSuper contribution register, confirmed balance history and financial-year summaries. See INVESTMENT_SETUP.md. All data stays local; no live pricing or provider credentials.

# Finance Tracker — Phase 6 (0.6.0)

See HOME_ASSISTANT_SETUP.md for upgrade steps, opt-in sensors, reminders, mobile notifications and the separate optional grocery companion. All monetary sharing is disabled by default. Existing database schema and controls remain intact.

## Previous release documentation
# Finance Tracker — Phase 5 (0.5.0)

## Upgrade from 0.4.0
1. Use Backup now in the existing Finance UI and create a protected Home Assistant backup including the add-on data.
2. Stop Finance Tracker. Extract this archive and merge/overwrite the existing finance_tracker folder in the Samba addons share. Keep the same slug/folder. Do not uninstall or delete /data.
3. Reload/check for updates in the add-on store. Update to 0.5.0 if offered, or rebuild after verifying the displayed version. Start and open Web UI with the existing passphrase. Use a hard refresh if the previous interface is cached.
4. Verify the ten pages and existing balances, transactions, budgets and goals. The database schema is unchanged from Phase 4 (schema 2). Backup/restore remains available.

## Dashboard
- Overview: net worth, safe-to-spend, Wednesday countdown, emergency target, cash flow and category bars, recent records, commitments.
- Accounts: manual balance confirmation, account creation, NetBank CSV preview and commit, manual entries, filtered transaction ledger, matched transfer review, full export and backup.
- Budget: category limits and planning/available cash settings.
- Savings: manual goals and emergency target.
- Bills & subscriptions: due dates, partial payments, cancellation and recurring candidates.
- Debts & loans: outstanding debt snapshots, open StepPay items; manage payments in Bills.
- Vehicle: Fuel and Vehicle category totals, quick ledger filters and manual expense shortcut.
- Groceries: category totals, grocery budgets and recent records. Grocery price collector still not connected.
- Investments & forecasts: confirmed Vanguard and UniSuper snapshots, income/cash-flow scenarios, net-worth trend with at least two complete snapshots; price/statement adapters still pending.
- Reports: classified weekly, monthly and financial year summaries, CSV and backup.

Responsive navigation, local light/dark/system preference, no CDNs or remote images. Calculated figures are actual recorded data, with unknown/stale/incomplete information disclosed; no fictional data seeded. No trading facilities, no live bank feed, no credential scraping.

24 local Python tests passed, including HTTP access, filters, navigation/HTML contract and retained earlier calculation tests. JavaScript syntax checks passed. Full visual browser rendering and deployment on HA Supervisor/Green still need testing. 

## Previous release documentation
### Phase 4 reference (historical)

Local-first ledger and planning engine for Home Assistant OS, ARM64/AMD64.

## Upgrade from 0.3.0 (important)
1. Open Finance and use Backup now. Also create a protected Home Assistant backup that includes this add-on's data before upgrading.
2. Stop Finance Tracker. Extract the archive and merge/overwrite the existing finance_tracker folder in the Samba addons share. Keep the same slug and folder name. Do not delete/uninstall the existing add-on or erase /data.
3. Reload/check for updates in the add-on store. Select Finance Tracker, and update to 0.4.0 if offered; otherwise use Rebuild in the add-on's menu after verifying its displayed version. Start it and open Web UI. Keep the same passphrase.
4. The migration adds planning tables and leaves accounts, transactions and balance snapshots intact. A pre-migration SQLite backup is created at /data/pre_phase4.sqlite3 (not overwritten when already present). Do not downgrade directly against schema 2; restore the previous add-on backup if rolling back.
5. Check the original accounts/transactions and new financial planning controls. Backups and data are private; don't upload them to chat.

## New features
- Weekly Wednesday–Tuesday, fortnightly anchored to a selected Wednesday, or calendar monthly budgets. Category expense/refund net, exclude transfers and review items. Configure warning percentage; warnings appear inside the add-on, not yet HA notifications.
- Wage estimate from up to eight completed Wednesday pay weeks; four observed weeks minimum. Low/median/high from observed weeks, missing weeks excluded, not assumed zero. Four-week scenarios subtract entered commitments only; not full future balance forecasts.
- Safe-to-spend estimate requires today's eligible confirmed balances, explicit essential spending, cash reserve and buffer, and same-day confirmation of commitments and spending coverage. Uses available cash minus open due obligations (including overdue and those due on next Wednesday), reserves, essentials, and buffer. No future pay/credit/super. Same-day balance updates, new transactions, classification changes and obligation changes require re-confirmation. Select only eligible cash/savings; don't double-count excluded savings goals.
- Wednesday countdown, goals, manually allocated savings, emergency fund target, bills and StepPay entries with partial/total paid and cancellation. Payment records are reminders, not ledger entries; enter actual transactions separately. No invented instalment schedules.
- Recurring bill/subscription suggestions from >=3 matching classified payments. Exact amounts and approximate cadence; verify due dates. Create commitments manually.
- Reviewed transfer pair candidates from equal opposite amounts in separate accounts within three days, with transfer/repayment text. Confirm or unlink. Imported StepPay coverage still manual; don't double count purchases and repayments.
- Known/complete net worth, historical observed balance dates (latest confirmed prior values; oldest balance date shown). Unknown account balances prevent complete total. Reports for week, calendar month, July–June financial year-to-date (not a tax calculation).
- Existing CSV import and local backup functions remain available.

## Planning setup
Start by importing the bank CSV locally and classifying all review rows; confirm actual account balances including debts (positive owed amount). Under Planning settings select available cash accounts, enter amounts (including zero where appropriate), and set a Wednesday fortnight anchor if wanted. Set budget limits and savings goals, enter each actual bill/StepPay due date, then review and confirm settings. Only mark today's confirmation checkboxes if the information is accurate. A zero/unknown result is not permission to spend; missing data is shown explicitly. Forecasts are informational planning estimates and do not include investment guidance.

## Local verification
22 Python unittest cases passed including authenticated HTTP routes, v1→v2 migration, repeated imports, stale/missing balance gates, bad input, refunds, transfer reconciliation, date boundaries and backup checks. JavaScript syntax checked. Full visual browser test blocked by unavailable browser binary; Docker/HA deployment still requires user testing. No real personal data accessed.

## New installation (if you have not installed Phase 3)
1. Unzip the package on your computer. Using the Samba add-ons share previously set up for your grocery tracker, copy the **finance_tracker** folder into the **addons** share (not the config share). The resulting path should be /addons/finance_tracker/config.yaml, not /addons/finance_tracker/finance_tracker/config.yaml.
2. In Home Assistant, go to Settings > Apps/Add-ons > Store, use the three-dot menu to check for updates/reload, and locate Finance Tracker under Local apps/add-ons. If it is absent, refresh/reload the store and check the path.
3. Install. In the add-on Configuration tab, set dashboard_passphrase to a new unique password of at least 12 characters (not your bank password). Save and Start. If already started, restart after saving.
4. Open Web UI or Finance on the sidebar. Use that passphrase to unlock the ledger. Account labels are pre-created with unknown balances.
5. Use an HTTPS connection to Home Assistant wherever possible. No additional ports are exposed. Do not share the configuration/backup with other people.

## First import
In NetBank, select Smart Access, use Export, choose CSV. On the Finance web UI choose Smart Access and preview that CSV. Verify the sample and count, then confirm. Repeat with NetBank Saver selected. **Do not upload bank CSV files into ChatGPT.** Imported amounts use signed dollars (negative expenses). Headers are optional; expected file fields: date, signed amount, description, optional running balance. If a provider's real format differs, use anonymised column names/fictional sample rows only to report it.

The preview shows up to 100 rows; large files can have ambiguous overlaps. Exact file repeats are skipped. Identical rows within a first import are retained, matching rows on overlapping imports are skipped, and possible duplicates without running balances require explicit review. There is not yet an individual duplicate override: use non-overlapping date ranges if uncertain. Cash/savings CSV only; StepPay, investments and super have manual account snapshots, not provider-specific import adapters. The Frollo and Vanguard export formats are unverified and not enabled in this release. Imported running balances are stored on each transaction but do not replace manually confirmed snapshots. Confirm each balance separately from the bank's displayed balance. Never assume a missing balance means zero.

Auto-classification uses conservative merchant rules; transfers and unknowns are marked review, and manual correction is available. Use Planning to confirm candidate transfer pairs and configure budgets. Manual entries are supported. For StepPay enter outstanding debt owed as a positive snapshot; confirmed debt is distinct from spendable cash. Do not treat repayment as a new purchase.

## Persistence and security
The SQLite DB is /data/finance.sqlite3. Transactions, user classifications, snapshots and account settings persist across restart. Backup uses SQLite's online backup API, validates integrity, saves up to seven recent daily files in /data/backups and runs once on startup and each Brisbane date change, plus a manual backup. These local backups aren't protection against device loss; enable protected off-device Home Assistant backups and test restore. SQLite and configured passphrase are not encrypted at rest. HA administrators can access add-on files/options and backups; protect your host and HA account. Ingress source IP is restricted and app requires a separate expiring session, CSRF token and rate-limited login. The passphrase is a local dashboard secret and must never be your banking credentials. No raw CSV files are stored by the backend. Web UI is entirely local. Keep backups private.

## Local test (no Docker needed)
From the finance_tracker directory, Python 3.12:
    python -m unittest discover -s tests -v

Optional test server (loopback only, synthetic data):
    FINANCE_DEV=1 FINANCE_DATA=/tmp/finance-test FINANCE_PASSPHRASE=local-test-only-12345 python app/server.py

Then visit http://127.0.0.1:8099/ locally. No external Python libraries required. The packaged add-on is NOT tested on a live Home Assistant Supervisor or Green device. Docker build requires access to the Python image registry. On installation failure, share only non-sensitive logs.

## Next phase
Full visual interface, then HA notifications and integrations. Vanguard and UniSuper provider-specific imports, pricing, grocery integration and live connections remain future work subject to verified formats/access.
