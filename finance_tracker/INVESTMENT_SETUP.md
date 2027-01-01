# Phase 7 – Vanguard Personal Investor and UniSuper
Upgrade in place from Phase 6. Back up the add-on first, stop it, replace the local add-on source directory with this release, reload local add-ons and update/rebuild to 0.7.0. Start it; retain the same slug and /data. Additive SQLite tables are created at startup. No existing balances or transactions are changed. Existing HA settings remain available.

## Confirmed account balances
1. In Vanguard Personal Investor, view your portfolio/account balance including available platform cash. In UniSuper's member portal, view your actual account balance.
2. Finance > Accounts > confirm the appropriate account balance and its actual as-of date. Enter the complete account balance, not separate holdings and cash as additional ledger accounts.
3. Investments & forecasts now shows balance history and change from previous snapshot. Recorded net worth history and HA sensors use these confirmed balance records. In v1.3.1 the current dashboard overview may instead display a clearly labelled estimated net worth or partial subtotal, described below. No super/investment balance is eligible for safe-to-spend.

## Vanguard holdings
Use your statement/portfolio, convert the data to the dashboard's documented **normalized CSV** format (not a native Vanguard export parser). Open Investments & forecasts > Record or replace a complete holdings snapshot. Select account, actual date and platform cash AUD. Review the full list; paste or load a prepared CSV, then confirm. A snapshot for a matching account/date replaces the prior full holdings list; a header-only CSV explicitly records no securities. Example data (fictional quantities):
```csv
symbol,units
VAS,2.125
VGS,3
```
Use consistent identifiers such as ASX tickers or fund identifiers; include exchange prefix if ambiguity is possible. AUD only, up to eight decimal places, no short positions, no unsupported FX conversion.

### Dated public prices
Download or copy official/public prices from a source whose usage terms permit personal dashboard use; normalize into the following CSV:
```csv
symbol,date,basis,price_aud,source
VAS,2026-12-30,market_close,100.1234,Example public closing price
VGS,2026-12-30,nav,50.0123,Example fund NAV
```
Example prices are fabricated and not valid quotes. Allowed bases: market_close, nav, unit_price. Dates cannot be future dates. Each symbol/date/basis is upserted. Latest supplied price is selected; market close wins ties, then NAV, then unit price. The basis, source and date are always shown, and prices older than seven calendar days are flagged. If any price is missing the total is unknown. Valuation uses recorded units times latest supplied prices plus recorded platform cash; it assumes no holdings or cash changes since their snapshot. Mixed price dates/bases are estimates, not a reconciled portfolio balance. No trade is inferred or applied to holdings. Update holdings after trades/corporate actions; refresh prices as desired.

No live quote automation is enabled. Phase 2 research could not verify a free, permitted production ASX quote feed for the user's symbols. A future adapter requires source permission, symbol coverage, entitlement and actual response fixtures. No bank, Vanguard, or super password is ever requested or stored.

## Activity and contributions
For Vanguard, export investment transactions through the provider's online account when available, then map reviewed records into a CSV with the exact header below. For UniSuper, transcribe the contribution/fee/insurance/tax activity from account history or annual statement. Do not upload intact provider files unless they have been normalized; provider-specific CSV/XLSX/PDF parsers are not included because no anonymized format fixtures were available.
```csv
reference,date,type,amount_aud,symbol,units,fee_aud
trade-123,2026-12-30,buy,100,VAS,1,2
interest-123,2026-12-30,interest,3,,,0
```
For super:
```csv
reference,date,type,amount_aud,symbol,units,fee_aud
contribution-123,2026-12-30,employer,100,,,0
insurance-123,2026-12-30,insurance,5,,,0
```
All amounts are positive (type supplies direction); symbol and units only for buy/sell/reinvestment. Trade amount is gross trade amount, fee separate. Use durable unique references per account, from statement or your own stable IDs. Exact repeated rows skip; changed rows with same reference reject entire batch. Delete incorrect activity in UI and then import corrected row. The activity register lists up to 200 latest entries and aggregates all recorded entries by type for the Australian financial year starting 1 July. Totals are not tax advice, not complete unless you entered all records, and not calculated investment returns. Do not also count investment purchases/transfers as ordinary consumption in the bank ledger; reconcile classifications separately.

Confirmed balances remain the only source for account net worth. Historical performance shown is account-balance change, not time-weighted or money-weighted return. No assumed investment allocation or projected super account value.

## Security
All records use the same local SQLite DB and daily backup mechanism. Files are read in the dashboard and parsed server-side only after submission with the existing authenticated session and CSRF token. No network quote or provider integration, no externally served scripts, no raw statement storage. Keep backups private. Phase 6 opt-in HA amount sharing may include net worth (which includes confirmed investment and super balances); detailed holdings, quotes and contribution records are never published by this release.

## Verification
39 local Python tests passed, including duplicate reference and rollback, missing/stale prices, exact fractional units, balance reconciliation, persistence, HTML IDs and authenticated HTTP/CSRF checks. JavaScript syntax checked. No live Home Assistant Green deployment or real-provider statement tested.


## v1.3.1 — current automatic estimated value (no extra balance entry)

After saving the complete holdings snapshot, platform cash and dated quotes, the
Investment account card automatically displays an estimated value if no confirmed
balance exists. If an estimate has newer inputs than a confirmed balance, it may
be used only if the holdings date is at least as recent as the confirmed balance.
A same-date or newer confirmed balance takes priority. Estimates and confirmed
amounts are clearly distinguished; old confirmed amounts are preserved.
The Overview uses a parallel current net worth estimate; if any account value
is missing, the displayed value is explicitly labelled a subtotal, not a total.
Inputs older than seven days are flagged. A recorded investment activity dated
after the holdings snapshot requires refreshing the holdings and platform cash
before the estimate is eligible for this overview. If activity was on the same
date, manually ensure the full snapshot reflects it. Missing quotes never become
zero. UniSuper still needs its own confirmed snapshot. Estimates are read-only:
they never create confirmed balances, transactions, safe-to-spend amounts,
HA net worth sensor readings or historical net worth snapshots.
No market price fetching has been added; update the dated prices and holdings
as needed. The valuation is recalculated automatically whenever the view refreshes.


## v1.3.4 — optional daily provider prices
The opt-in personal EODHD closing-price feed is documented in [QUOTE_FEED_SETUP.md](QUOTE_FEED_SETUP.md). Earlier sections describe manual import only. No live holdings, cash or transaction access to Vanguard is added.

## v1.3.5 — calculated investment snapshot history
Under Investments & forecasts → UniSuper & Vanguard account history, every recorded holdings date and relevant quote date (latest 100 distinct input dates) automatically has a separately labelled calculated snapshot, using only holdings, platform cash and prices dated on or before that day. No repeated weekend/holiday placeholder rows, no valuations before holdings, and no fabricated zero for missing prices. Incomplete, stale-price or post-activity rows show an explicit gap. Older holdings are flagged; keep them updated after trading, distributions, transfers and other cash changes. Editing earlier dated records recalculates the history; it is not an independent verified account statement. Current Accounts and Investments cards can display the latest estimate separately from actual confirmed balances. Same-date confirmed balances retain priority for net worth. No changes to bank imports, manually confirmed snapshots, historical net worth or safe-to-spend.
