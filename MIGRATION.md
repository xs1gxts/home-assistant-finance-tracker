# Migrate the existing local Finance Tracker
The local and repository add-ons are different IDs. Keep the old app intact until the repository version has been verified.

1. In old Finance Tracker v1.0.0 Reports, make a checked database backup, download it to private storage, and make a full Home Assistant backup that includes the old app. Record old options privately (not in this repo).
2. Disable old app HA publishing, amount sharing, reminders and grocery bridge; restart briefly to let its cleanup finish, then stop it. If the old bridge cannot clean up, keep new publishing off and resolve entity ownership first.
3. Install the repository app and set the same dashboard passphrase and other configuration via its own Configuration tab, leaving HA publishing, bank sync and reminders off. Start once to initialize a truly empty database. Stop it before migration. Do not enter transactions/budgets/goals in the new app.
4. An authorized administrator with private data-directory access may use tools/migrate_backup.py on the host with Python 3, supplying the downloaded, trusted old .sqlite3 copy and the **verified new add-on private finance.sqlite3 path**. These paths differ between repositories. Standard Samba add-on source shares are not the private database directory. Do not guess directories or use an active SQLite file. Both apps must be stopped. The tool checks schema/version, integrity, foreign keys, sidecars and that the destination has no financial records, saves an empty destination copy and atomically transfers the checked backup. If you do not have authorized maintenance access, stop here and seek help with the migration; do not uninstall the old app.
   Example (replace both placeholders with actual verified private paths):
   ```
   python migrate_backup.py "/private/old-backup.sqlite3" "/verified/new/private/finance.sqlite3" --both-stopped-and-new-destination
   ```
5. Start the new app, sign in, check Reports > Check database, verify transaction counts, account balances, budgets, goals, StepPay and investment/super history. Re-enable desired HA sensors/reminders/grocery bridge only after verifying them. If a reminder can fire twice on migration day, leave reminders disabled until next day.
6. Enable automatic updates on the new app's Info tab. Keep original and external backups until you're confident. If migration fails, stop new app and restart the old instance with its original settings; never run both HA-publishing instances simultaneously.

DB backup transfer does not transfer add-on options, HA bridge reminder state, existing HA recorder history or platform credentials. The new bank feed must be configured separately. No personal data belongs in Git.
