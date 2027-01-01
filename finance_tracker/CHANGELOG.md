# 1.3.6
- Optional local UniSuper estimated balance from the latest confirmed snapshot, explicit allocation percentages, imported official daily cumulative returns and actual variable super cash movements.
- Separate dated estimate history, missing-rate and cash coverage warnings, precise compounded return factors, re-anchor when a new statement snapshot or allocation is confirmed.
- No automatic UniSuper data download, private account connection or fixed employer contribution prediction. No changes to confirmed balances or bank feed.

# 1.3.5
- Separate Overview cards for bank net worth (bank cash/savings minus debts, excluding manually tracked cash), Vanguard indicative or confirmed value and UniSuper confirmed balance. Remove the Safe to spend Overview box and explanation; underlying planning logic remains intact.
- Automatically calculate a separate, dated Vanguard investment snapshot history using recorded holdings, recorded platform cash and dated prices.
- Show the calculated estimate on Accounts and Investments, including when a same-date confirmed balance takes precedence. Missing or stale quotes and later recorded activity leave explicit history gaps.
- Confirmed balances, historical net worth, bank feeds, and available cash remain unchanged.

# 1.3.4
- Optional EODHD closing-price feed for one verified recorded ASX ticker.
- Local encrypted key storage, explicit preview/enable, daily capped requests and source/date labels.
- Estimates remain separate from confirmed account snapshots; no changes to Openfeed or ledger transactions.

# 1.3.3

- Exact, Contains, and Starts with literal matching for recurring bill descriptions; existing settings remain exact.
- Edit matching independently of due dates, with explicit confirmation of recalculated payment matches. Existing manual overrides preserved.
- Original account, amount, category, posted-import, date-window and ambiguity protections remain.

# 1.3.2

- Calendar-anchored recurring commitments, independent due/overdue occurrences, conversion of unpaid one-offs, future schedule revisions, pause/resume and skip.
- Optional conservative exact matching against imported classified payment records, with manual overrides and ambiguity handling. No financial transactions created.
- Recurring cost estimates and forecast/reminder integration; StepPay stays manual.

# 1.3.1

- Show the recorded Vanguard holdings estimate in the investment account cards when a confirmed balance is missing, or when a newer valuation uses holdings at least as recent as the confirmed snapshot.
- Current overview shows explicitly estimated net worth or a labelled partial subtotal with missing-account and stale-input notices. Confirmed net worth history, Home Assistant sensors, balance records and available-to-spend calculations remain unchanged.
- Shared valuation logic flags subsequent recorded investment activity; incomplete quotes are never treated as zero. No new market price feed.

# 1.3.0

- Opt-in read-only Openfeed schedule, encrypted grant-bound credential persistence and refresh rotation.
- Posted AUD transactions, live current balance snapshots, one-to-one account mapping locks, transaction-ID deduplication and cross-source cutover enforcement.
- Status, manual sync and stop controls, strict validation and atomic batch writes. No automatic credit purchases. First real sync requires local review.

# 1.2.3

- Opt-in SQLCipher ledger encryption, checked migration preserving the original, encrypted daily backups, and separate unlock after restart.
- Local one-to-one Openfeed account mapping preparation, including multiple Smart Access accounts. No scheduled imports or persistent OAuth credentials yet.
- ARM64/amd64 SQLCipher wheels; encrypted migration and backup tests in the add-on build.

# 1.2.2
- Phase 12B: temporary Openfeed consent and read-only account/transaction count test. No persistent bank imports or balance changes yet.
- Keeps OAuth credentials in backend memory, validates state/issuer and consent grant, supports DPoP nonce retry; no public callback listener.

# 1.2.1
- Phase 12A: local encrypted RSA signing key and public JWKS for private Openfeed application registration.
- No Openfeed requests, grant creation, credits or live imports yet. Existing ledger and CSV inbox unchanged.

# 1.2.0
- Opt-in free CSV inbox for Smart Access and NetBank Saver. New app-specific public configuration mount; private DB unchanged.
- Account-specific ready files, periodic scanning, conservative overlap checks, review retention, generic optional local notification.
- No live bank fetch or added subscription.

# 1.1.0
- Optional disabled-by-default Redbark read-only CommBank transaction integration; paid provider plan required.
- Account mapping, six-hour reads, stable transaction IDs, overlap guard, status/manual read.
- No automatic balance confirmation, payment initiation or credential scraping.
- Git repository deployment and safe offline migration guidance.

# 1.0.0
- Local ledger, planning, HA bridge, portfolio and Insights, backup and integrity tools.
