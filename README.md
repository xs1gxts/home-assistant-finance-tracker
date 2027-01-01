# Local Home Finance Apps
Git-ready repository for Home Assistant OS (ARM64/amd64). Finance Tracker v1.3.5 retains the local SQLite ledger, budgets, investment history, Insights, HA sensors and backups. The optional Redbark feed is disabled by default; the core application remains free and no bank password is used.

## Publish and automatic updates
1. Create a Git repository on GitHub (or another Git server that the Supervisor can reach). Upload the **contents of this extracted repository root**, including repository.yaml, the finance_tracker directory and optional CI workflow. Keep .gitignore. **Do not upload any account records, backup, token, password, account ID, HA config or real bank export.** This archive contains only source and synthetic tests. If using a public repository, understand that the source is public; do not publicly share it until you have reviewed it. Repository access must be reachable by Supervisor without placing credentials in its URL; private Git authentication needs separate supported infrastructure. Do not publish a repository without your approval.
2. In Home Assistant use Settings > Apps/Add-ons > Install app/App Store > menu > Repositories. Enter the stable repository URL. Install Finance Tracker from this repository, not the local listing. New installation gets a different repository-qualified ID; it does not inherit the old private database.
3. Before migration, turn off HA publishing/reminders on the original install or otherwise remove old app-managed sensors using its documented controls, then stop it. See MIGRATION.md. Do not uninstall or delete the original installation until the new one is validated. Enable Auto update only after migration and acceptance.
4. Future releases: update source files and tests in a branch, run CI, review changelog, bump finance_tracker/config.yaml version (and visible application version), then merge tested release to the branch registered in Home Assistant. Supervisor builds from Dockerfile on the Green. No external registry or fees required for this source-build design. The CI builds amd64, so ARM64 still needs Green validation. Keep repository URL/branch stable. Do not push half-tested updates directly to your release branch. Mark breaking_versions in config.yaml where necessary so they are not auto-installed.

No GitHub repository has been created or published by this package. You must upload it or authorize a separate GitHub action. Updating the ChatGPT Library ZIP does not publish updates to GitHub automatically.

## Openfeed read-only bank sync
See [OPENFEED_LIVE.md](finance_tracker/OPENFEED_LIVE.md) for opt-in activation, security, pricing and cutover constraints.

## Openfeed registration preview
See [encrypted storage and mapping setup](finance_tracker/STORAGE_SETUP.md) for the optional security upgrade.
See finance_tracker/OPENFEED_SETUP.md. Locally generate an encrypted app signing key and explicitly test banking consent and recent transaction counts. The connection-test itself remains temporary; automatic imports are separately enabled in v1.3.0. See PRIVACY.md.

## Free CSV inbox
See finance_tracker/CSV_INBOX_SETUP.md. Opt-in automatic processing of user-exported NetBank CSV files through the add-on configuration folder; no provider fees.

## Bank feeds
See finance_tracker/BANK_FEED_SETUP.md. The Redbark adapter supports a read-only scheduled pull, not a third-party payment system. Redbark's Developer API plan is paid (as of 31 December 2026). No subscription or live connection is activated by installing this repository.

## Local testing
Run python -m unittest discover -s finance_tracker/tests -v, followed by JS syntax checks. Do not include financial data in tests or logs.

## Optional daily ASX quote estimates
See [QUOTE_FEED_SETUP.md](finance_tracker/QUOTE_FEED_SETUP.md). No brokerage credentials or direct portfolio data feed. The EODHD key is configured locally in the encrypted ledger, not repository or HA options.
