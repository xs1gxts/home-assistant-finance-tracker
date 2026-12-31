# Optional grocery tracker publisher (v0.2.0 source only)
This separately opt-in patch is NOT required to install Finance. Do not change the grocery tracker if you are unsure which version is installed.
The saved GroceryTracker-Install.ps1 (v0.2.0) defines state() in tracker_v2/tracker.py and already uses the Home Assistant Core API. If your actual file matches that layout:
1. Make a protected backup of the grocery add-on and its original source, then stop the grocery add-on.
2. Copy finance_basket_bridge.py into the grocery add-on's existing tracker_v2 folder beside tracker.py.
3. Open tracker.py and find the final main block (if __name__=="__main__":). Immediately after its existing threading.Thread(target=loop,daemon=True).start() line, add the following two indented lines (four spaces):
       from finance_basket_bridge import start as start_finance_bridge
       start_finance_bridge(state)
   Do not remove or replace other lines. Only apply once. If these landmarks are absent, stop. Do not guess.
4. Verify its Dockerfile copies tracker_v2 (the saved v0.2.0 installer does). Rebuild and start the grocery add-on. Its config must already have homeassistant_api: true. In Developer Tools > States, inspect sensor.grocery_tracker_basket_estimate.
5. In Finance Configuration enable ha_grocery_bridge, save and restart. Under Finance > Groceries, a complete current estimate appears; missing prices/empty list/stale connection remain unknown. The publisher runs every 15 min; Finance polls every 5 min and rejects an estimate older than 30 min. checked_at is the calculation time, not a retailer's price timestamp.
6. To disable, remove the two added lines and rebuild grocery; turn off ha_grocery_bridge and delete the aggregate sensor via Core if desired. Finance will reject an old estimate after 30 min. Existing grocery data and calculations are not changed.
No item names, transactions, financial data or passwords are transmitted from Finance to the grocery add-on. Grocery sends an aggregate remaining-basket estimate to HA Core; other HA users may see it. Do not enable if this is unwanted. Grocery estimates are never booked as bank expenses, used to silently reduce spendable funds, or treated as a complete shopping cost if prices are unavailable.
The exact installed grocery source and both add-ons' live interaction remain untested. The companion logic was tested with synthetic v0.2.0 state-shaped fixtures.
