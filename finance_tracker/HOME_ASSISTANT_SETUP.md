# Home Assistant integration — Phase 6

## Upgrade
Back up the existing Finance add-on with a protected Home Assistant backup and its own backup function. Stop it, extract the release, merge/overwrite the existing finance_tracker folder via Samba (same slug), reload the store and update/rebuild to 0.6.0. Do not uninstall or erase /data. Start with your existing passphrase. The DB stays at schema 2.

## Enable integrations deliberately
Open Finance Tracker > Configuration. The add-on declares homeassistant_api: true, using Home Assistant's Supervisor-provided token via the local Core proxy. This is an administrator-equivalent credential; the implementation never displays or logs it and only accesses fixed Core routes. It does not require a manually supplied HA or bank password. No port exposure, external network service or paid broker is needed.

Options (restart after saving):
- ha_publish_sensors: false by default. Set true to publish the non-monetary status/count entities listed below.
- ha_share_amounts: false by default. Only takes effect when ha_publish_sensors is also true. Shares four recorded/estimated AUD aggregates with HA. Other Home Assistant users, dashboards, automations, recorder history and backups can see published values. Leave disabled for privacy.
- ha_reminders: false. Set true to request one generic daily persistent notification and one generic daily event after the chosen hour when tasks exist (budget warning/over, bills due within 3 days including overdue, review transactions, Wednesday import reminder if no import that day). The generic text intentionally contains no merchant, account, payment amount or task count. The event can be used to forward a mobile notification.
- ha_reminder_hour: 9 by default, Brisbane time 0–23.
- ha_grocery_bridge: false. Optional read-only aggregate from the separate Grocery Tracker companion (see optional_grocery_bridge/README.md). No grocery estimate is automatically included in actual spending or safe-to-spend.

After restarting, inspect Finance > Reports > Home Assistant integration, and click Check / sync now. It requests an asynchronous check; the status updates automatically within 30 seconds. Scheduled checks run on startup and every 5 minutes thereafter. If Core is unavailable, status reports failure; the next cycle retries sensor publishing. Reminder attempts are made at most once per Brisbane date per channel; a failed/ambiguous reminder attempt is not retried that day to prevent duplicate notifications. This is not guaranteed delivery or a substitute for bank bill reminders.

## Entities
These are transient Core REST-created states, not a registered custom HA integration/device. Locate them in Developer Tools > States (they may not appear in the device registry). Core restart clears them until the next refresh. Add-on stoppage can leave stale states until the next startup or manual deletion. Compare sensor.finance_tracker_last_sync (ISO timestamp) against current time before automations depend on them. Do not use states as a payment trigger or financial authority.

Default opt-in states:
- sensor.finance_tracker_days_until_payday (0 on Wednesday)
- sensor.finance_tracker_budget_warnings (warning only; excludes over-budget)
- sensor.finance_tracker_over_budget
- sensor.finance_tracker_bills_due (open commitments due within 3 days, including overdue)
- sensor.finance_tracker_overdue_bills
- sensor.finance_tracker_steppay_due (open StepPay commitments due within 3 days, including overdue)
- sensor.finance_tracker_transactions_to_review
- binary_sensor.finance_tracker_payday_today
- binary_sensor.finance_tracker_safe_to_spend_ready
- sensor.finance_tracker_last_sync

Optional AUD states (must deliberately enable amount sharing):
- sensor.finance_tracker_safe_to_spend (unavailable when estimate gated)
- sensor.finance_tracker_net_worth (unavailable with missing accounts; oldest balance date attribute)
- sensor.finance_tracker_weekly_income (recorded, not complete bank income)
- sensor.finance_tracker_weekly_expenses (recorded net expenses)

Disabling publishing/amount sharing and restarting removes previously published corresponding states marked as Finance-owned. An existing conflicting non-Finance state is never overwritten. Deletion does NOT erase past recorder history or backups; keep amounts off if you do not want disclosure. To avoid recorder retention altogether, merge the following exclusion into your existing recorder configuration (do not create a second recorder key). Check the configuration and restart Home Assistant:
    
    recorder:
      exclude:
        entity_globs:
          - sensor.finance_tracker_*
          - binary_sensor.finance_tracker_*

There is no automatic YAML change to your existing HA configuration.

## Companion app push notifications
Enable ha_reminders and install/set up the Home Assistant Companion app on your phone first. In Settings > Automations & scenes > Create automation:
- Trigger: Event, event type finance_tracker_reminder.
- Action: Send a notification message to your phone's notify entity OR the older notify.mobile_app_<your_device> action.
- Message: Open your Finance dashboard to review your outstanding tasks.
- Save. Use Run actions to test delivery to your phone; only do this after selecting your actual phone.

Example automation for older mobile_app service-style setups (paste in the automation YAML editor, replace the placeholder action with your actual phone action; do not paste the placeholder unchanged):

    alias: Finance Tracker mobile reminder
    triggers:
      - trigger: event
        event_type: finance_tracker_reminder
    actions:
      - action: notify.mobile_app_YOUR_PHONE
        data:
          title: Finance reminder
          message: Open your Finance dashboard to review your outstanding tasks.
    mode: single

The default HA persistent notification does not need a separate automation. The event is a generic reminder, not a transfer or payment instruction. Mobile push may travel through the Companion app's push infrastructure; do not include sensitive amounts in the notification.

## Grocery bridge
The optional source patch for the previously saved Grocery Specials Tracker v0.2.0 is documented in optional_grocery_bridge/README.md. Install it separately only if your installed tracker source matches that version. It publishes a fresh complete remaining-basket estimate; it does not fix grocery price collectors or fabricate data. Finance will display Unknown until a complete fresh estimate is available. No actual grocery source or price feeds accessed during testing.

## Verification and limitations
32 local automated tests passed (including mock Core calls, privacy defaults, amount cleanup, collisions, deduplication, stale grocery rejection and existing ledger/planning tests). JavaScript syntax checked. Actual Supervisor/Core sensor publishing and phone notification delivery have NOT been tested on the user's system. Grocery companion tested against synthetic state-shaped data only. Bank, investment and super synchronisation remains unverified. References: https://contributors.home-assistant.io/apps/guides/communication/ ; https://contributors.home-assistant.io/core/internals/rest-api/ ; https://www.home-assistant.io/integrations/notify/ .
