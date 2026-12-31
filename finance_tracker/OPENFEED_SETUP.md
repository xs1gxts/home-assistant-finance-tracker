# Openfeed private app registration and connection test — Phase 12B (v1.2.2)

This release adds an opt-in temporary Openfeed connection test to the local signing identity. It does not import into the ledger or change existing balance snapshots. Creating a disclosure grant may use one of the free credits; no payments or automatic top-ups are performed. Keep CSV imports enabled if desired; keep Redbark
disabled unless you intentionally use that paid service.

1. In the Openfeed consumer portal, connect CommBank and confirm it is active.
   Check which accounts are visible; StepPay support must be verified.
2. In Finance Tracker (Accounts, Openfeed connection setup), generate the
   key using a separate key unlock passphrase of at least 16 characters.
   Save the passphrase in your password manager. Use a trusted local network
   or HTTPS; do not send it to ChatGPT or use your banking password.
3. Copy **only** the displayed public JWKS JSON.
4. Open https://app.openfeed.au/registered-apps/new in your own browser.
   Register a private app named Finance Tracker with a description such as
   "Local personal finance dashboard, read-only bank transaction and balance
   tracking". Select banking data read access, not energy or write access.
   Choose private_key_jwt and inline JWKS; paste the public JSON, not a PEM.
   If a logout redirect field is required, use your actual trusted HTTPS
   application URL with a trailing slash; do not invent a public server.
   Keep the app private; do not grant broad scopes or pay for credits.
5. Note the OAuth client ID (app-prefixed) and app ID in your local records.
   Do not share authentication tokens, private keys, account IDs, banking
   credentials or CSV files in chat or GitHub. The connection test collects the client ID locally and establishes consent before attempting any API read.

Openfeed documentation:
- https://openfeed.au/resources/quickstart
- https://openfeed.au/resources/security-and-data-handling
- https://openfeed.au/llms-full.txt
- https://openfeed.au/pricing

## Security and limitations

The RSA signing key is generated with OpenSSL inside the add-on and kept
encrypted in /data/openfeed-registration/client.pem (0600, parent 0700).
Only public fields are displayed. The separate unlock passphrase is passed
through a local subprocess pipe and not written to disk. Key generation is
authenticated and CSRF-protected. This key is not an Openfeed access token,
and cannot read accounts without app registration and consent.

The private folder is outside the public /config CSV inbox. The ordinary
SQLite database backup does not include the signing key; use protected
Home Assistant backups to preserve the private add-on data. Do not export
the private key into the public repo. If its passphrase is lost, a new
registration key and provider-side key rotation are required; no automatic
reset is offered to prevent accidental loss.

The connection test implements a separate DPoP key and OAuth/consent. Account mapping, posted transaction ID deduplication, conservative balance handling and polling are not enabled.
A fully unattended restart requires a secure key-unlock/storage design; the
current release deliberately does not persist the unlock passphrase. Provider
auth and account coverage are not yet tested on a real device.


## Local connection test

1. Install v1.2.2, then open Accounts > Openfeed connection setup. Enter the
   app-prefixed client ID from registration and your separate key unlock passphrase.
2. Click Start connection test; immediately open the generated Openfeed link.
   The PAR link expires quickly. Openfeed authenticates the operator.
3. The browser returns to a random HTTP loopback address (127.0.0.1). This
   deliberately requires no public listener or HA ingress URL. The browser
   may show a connection-refused page: copy the complete address bar URL
   and paste it into the local return URL field. Click Complete this step
   promptly; authorization codes are short-lived. Do not paste in chat.
4. If the second consent link appears, open it, review and share only the
   desired accounts, then copy its loopback return URL into the same form.
5. Click Check CommBank accounts and recent transaction counts. A successful
   test shows account names, masked last digits, and the number of returned
   records for the last seven Brisbane dates. No transaction history,
   account IDs, balance values, access tokens, or private keys are displayed
   or persisted by the test; the count is not proof of complete coverage.
6. End local connection test when finished. The memory-only session expires
   after 15 minutes; restarting the add-on or signing out also removes it.
   Use Openfeed itself to revoke its disclosure consent if you wish.

This uses server-side PAR, PKCE-S256, issuer and state validation,
private_key_jwt (PS256), separate in-memory DPoP signing key, nonce retry,
and grant-bound token refresh. The existing dashboard authentication is
not replaced by Openfeed SSO. The loopback flow is based on Openfeed's local
development examples but has not been tested against the actual service;
if the provider rejects loopback redirects, stop and review a supported
alternative. Do not use a third-party callback service.

Next stage: after real-account verification, implement explicit account
mapping, conservative date cutover, deduplication and persistent imports.
No scheduled bank requests are enabled in v1.2.2 or v1.2.3. See STORAGE_SETUP.md for the opt-in encryption and mapping preparation in v1.2.3.

For opt-in automatic sync in v1.3.0 see [OPENFEED_LIVE.md](OPENFEED_LIVE.md). The connection test remains temporary until you explicitly enable the scheduler.
