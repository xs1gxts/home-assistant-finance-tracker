# Finance Tracker — Privacy policy

Last updated: 31 December 2026

## Scope and operator

Finance Tracker is a self-hosted personal finance application for Home Assistant. It is intended for private use by the person operating their own installation, not as a public financial service. The operator controls their own device, local data, backups, and access settings. This policy describes the current connection-test release and the intended handling of optional Openfeed banking data once the integration is enabled.

## Information and purposes

The application records information entered or imported by the operator, including account labels, balances, transaction dates, descriptions and amounts, categories, budgets, savings goals, and related financial records. It uses these records to provide the operator's ledger, spending summaries, forecasts, reminders and reports.

The optional Openfeed integration is intended to retrieve only the read-only banking information the operator explicitly agrees to share, including account identifiers, account balances and transaction records. It is not intended to initiate payments, obtain bank passwords, collect energy data or use financial information for advertising, resale or profiling for third parties. In the connection-test release, the operator may establish consent and explicitly request a temporary read of account labels, masked account details and transaction counts for the preceding seven days. The underlying transaction responses are processed in memory and not written to the ledger or logged. Authorization credentials and decrypted keys are kept in server memory for up to 15 minutes, or until the operator ends the test or restarts the app. No automatic imports or balance snapshots are created.

## Collection and disclosure

Manual entries and CSV imports are provided by the operator. For Openfeed, consent is given through Openfeed and the bank's official consent process. Openfeed is a separate service with its own [privacy policy](https://openfeed.au/privacy) and [Consumer Data Right policy](https://guides.biza.io/policy/cdr/). Its collection, consent and disclosure processes are governed by its own policies and terms.

The Finance Tracker codebase is public on GitHub, but the operator's account records, CSV files, private keys, passwords, tokens and database must not be uploaded to it. The application is designed for local storage; it does not intentionally transmit financial records to GitHub. Optional Home Assistant sensors, integrations, notifications, exports and backups may expose selected information to systems the operator configures. Operators should review their settings and any external backup or notification services before use. No overseas storage or disclosure of financial data is intended by Finance Tracker itself; operator-selected third-party services may have their own locations and policies.

## Storage and security

The current release stores ledger records in a private add-on SQLite database. It uses local dashboard authentication and request protections. The Openfeed registration signing key is encrypted with a separate unlock passphrase; the passphrase is not persisted by the registration feature. Version 1.2.3 adds optional SQLCipher encryption for the active ledger and new daily backups. Its separate passphrase is held only in process memory after unlock; old plaintext database copies and backups are retained for recovery and ordinary add-on configuration remains unencrypted. When the encrypted ledger is enabled, the operator may explicitly save local account mappings consisting of a digest of the provider account identifier and the local ledger account ID. No raw account identifiers or OAuth credentials are persisted by this feature. Protect the Home Assistant host, use HTTPS or a trusted local network, restrict administrator access and protect backups. Before persistent Openfeed data imports are enabled, the operator must review and implement suitable protection for financial information, keys and credentials at rest and in transit.

## Retention, access, correction and deletion

The operator can view their locally stored records, export transactions to CSV, and review or correct transaction classifications and account balance records. Data is retained locally for personal ledger and reporting purposes until the operator removes it; local rolling SQLite backups retain up to seven recent daily copies. Separately managed Home Assistant backups and exported files may persist longer. Installation removal or intentional deletion of the private database and relevant backups can remove records; back up any records that must be retained before doing so.

The operator may withdraw Openfeed disclosure consent in the Openfeed dashboard at any time. Withdrawing consent stops future authorised sharing but does not by itself remove information already imported into Finance Tracker or its backups. Delete local data and backups when no longer needed. For a connection test, use End local connection test to discard its local session and revoke the grant separately in Openfeed. Controls for persistent live imports will be documented before they are enabled.

## Questions and privacy concerns

For a self-hosted installation, contact the person administering that installation to request access, correction or removal of information, or to report a privacy or security concern. For general project questions, use the [project repository](https://github.com/xs1gxts/home-assistant-finance-tracker); do not include financial records, account identifiers, private keys, tokens or other sensitive information in public issues. For concerns about Openfeed's handling of information, follow the contact and complaint process in its privacy policy. General Australian privacy information is available from the [Office of the Australian Information Commissioner](https://www.oaic.gov.au/privacy).

This policy will be updated before automated or persistent Openfeed imports are enabled. It is not a claim of regulatory certification.
