# v1.3.0: automatic Openfeed CommBank sync

This release adds an opt-in, read-only feed after the encrypted storage and
connection test have succeeded. It polls every four hours, matching the provider's
banking batch refresh schedule. Balances are requested on demand and may be cached
by Openfeed. The status shows the time of a successful request, not an assurance
that the bank data is current or complete.

## Activation
1. Update Finance Tracker, restart and unlock the encrypted database in Finance.
   Download a checked encrypted backup and keep the database passphrase separately.
2. In Accounts, use Add account to create another CommBank cash account if you
   have two Smart Access accounts. Keep them distinct. In Openfeed, run the
   connection test again with your app-prefixed OAuth client ID and signing-key
   unlock passphrase. Approve only the intended bank accounts.
3. Check accounts, choose the correct local ledger accounts by masked number,
   and select Save account mappings. Do not use the same local account twice.
4. Select the initial import date (today or within the previous 90 days).
   The date must be strictly later than the last existing transaction on EVERY
   mapped account. If starting with a new ledger, choose the desired historical
   date. The same start applies to each mapped account. Reconnecting keeps the
   prior windows instead of changing them. Do not run Redbark concurrently.
5. Read and acknowledge the encryption and cutover warning, then select
   Enable automatic Openfeed sync. Check the status and account balances after
   the initial run. Refresh status or Sync now (manual requests are throttled).
   Confirm balances and several posted transactions match the CommBank app.
   The first real import should be reviewed before relying on the dashboard.
6. Following an add-on restart or update, unlock the encrypted database once.
   The scheduler then resumes if enabled; no signing-key passphrase or new
   bank authorization is needed unless the grant/token is invalid. The running
   app can sync even while the dashboard is signed out.

## What is imported
- Only explicitly mapped CommBank Smart Access, NetBank Saver and StepPay.
- Posted transactions with stable provider IDs. Pending transactions are skipped.
  Incoming money is positive; outgoing money is negative. Posted date-times are
  converted to Brisbane dates; missing trustworthy posting dates halt the batch.
  Currency defaults to AUD only when omitted under CDR rules. Non-AUD and malformed
  amounts halt the batch without partial writes.
- Current AUD balances, including StepPay converted from the negative CDR
  balance to positive debt owed. The available credit limit is not cash and
  isn't imported as such. A positive StepPay credit balance needs manual review.
  Same-day automated snapshots are replaced; daily history is preserved.
- Provider digests prevent repeating the same transaction. Overlap of 14 days
  is rechecked after the last successful requested window. Changes to a previously
  imported transaction halt the batch for review; there is no silent correction.
  Long gaps above 120 days stop the sync for review. No claim of complete coverage
  is made merely because a request succeeded.
- Existing classification rules are applied and transfers/debt entries need
  review to avoid double counting. StepPay instalment schedules are not imported.
  Coverage confirmation is invalidated when the ledger/balances change.
- To prevent cross-source duplication, manual/CSV/Redbark entries in each
  Openfeed window are rejected, including after stopping the feed. The mapping
  and original start date are fixed once activated. Contact the operator to
  reconcile a changed account ID, unexpected data, or history overlap safely.
  Never downgrade to an earlier release after live imports.

## Security and stopping
The encrypted ledger stores the grant-bound refresh token, app signing private
key, DPoP private key, grant/client IDs and key ID. Access tokens are in process
memory only; token rotation is saved in the encrypted database before further
requests. The database passphrase is never included in the configuration.
Financial information and credentials are not sent to GitHub or logs.
The only data endpoints used are the official Openfeed OAuth and banking endpoints.
No bank passwords, scraping, bank payment actions or purchases are implemented.

Stop automatic sync deletes the active credential record and disables the
scheduler; revoke the app disclosure grant in Openfeed to terminate access.
Consent/token/credit errors disable the integration and require reconnection;
transient failures retry on the four-hour schedule. No automatic credit purchase
or extra subscription is implemented. Openfeed's own credit pricing is separate
from this free add-on. Check its pricing and available credits.

Encrypted daily backups can include the private keys and refresh token,
including backups created before stopping. Guard the passphrase and revoke
the provider grant before recovering an old backup; otherwise restoring an
old enabled state may attempt a sync when unlocked. Do not share encrypted backups
with others. Old pre-encryption backups remain plaintext; see STORAGE_SETUP.md.
Exports and optional Home Assistant sensors/notifications may disclose selected
data if explicitly used/configured. Disable amount sharing if not wanted.
An encrypted database does not protect a compromised host or unlocked process.

## Reference
- https://openfeed.au/developers/api — Banking endpoint schemas and signs.
- https://openfeed.au/llms-full.txt — security, consent and refresh details.
- https://docs.commbank.com.au/open-banking/balances/get-balances/ — balance signs.
- https://consumerdatastandardsaustralia.github.io/standards/ — transaction currency and amount semantics.

Local and GitHub tests use synthetic provider responses. Live production behaviour
and Green hardware performance must be checked on your own installation.
