# Openfeed private app registration — Phase 12A (v1.2.1)

This release prepares a locally generated signing identity only. It does not
call Openfeed, create a grant, import bank data, consume credits, or change
existing balance snapshots. Keep CSV imports enabled if desired; keep Redbark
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
   credentials or CSV files in chat or GitHub. The next stage will collect
   setup details locally and establish consent before attempting any API read.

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

Phase 12B will implement the separate DPoP key, OAuth/consent, account mapping,
posted transaction ID deduplication, conservative balance handling and polling.
A fully unattended restart requires a secure key-unlock/storage design; the
current release deliberately does not persist the unlock passphrase. Provider
auth and account coverage are not yet tested on a real device.
