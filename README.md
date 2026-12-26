# Return Desk | Eko internship prototype

A small service-shop owner has open requests in a register. Calling every person takes time, and closing a ticket without checking can hide a complaint. Return Desk checks which requests need attention, asks the owner to approve a single check-in, monitors synthetic replies and separates confirmed resolutions from requests needing help.

## Run in two minutes

Extract the archive first. Open the extracted folder in VS Code and use Terminal → New Terminal. Use Python 3.10 or later with SQLite. Tested on Windows with Python 3.13. No pip packages, internet, account, API key or phone number needed.

~~~sh
python verify.py
python app.py
~~~

The first command recreates traces.json in a temporary simulation and runs 13 tests. The dashboard opens at http://127.0.0.1:8765. Use Ctrl+C to stop. Restart to resume. For a clean independent session use python app.py session2 with a new folder name. On Windows, py can replace python.

If localhost is restricted, run python terminal.py session3 and enter the commands below, one at a time. The terminal uses exactly the same worker. Keep all inputs fictional. There is no live messaging integration.

~~~text
history S02
approve S01
reply S01 YES
approve S03
advance 1
history S03
reply S03 still waiting please
approve S04
reply S04 yes but not fixed
approve S07
advance 1
advance 2
history S07
quit
~~~

## Try it in the dashboard

1. Inspect S02. The two consent records disagree. No approval button is offered.
2. Open S01 and approve the text. Simulate YES. Confirmed becomes 1 of 4.
3. Approve S03. The gateway stores a receipt, then loses its acknowledgement. Refresh, choose S03 again and advance one hour. The receipt count stays at two. Reply with still waiting please.
4. Approve S04 and type yes but not fixed. Observe REVIEW even though the model favors resolved.
5. Approve S07. Advance one hour, then two more in one-hour steps. The third failure ends in ESCALATED.
6. In a fresh session, try withdrawing consent during S03's retry or leaving S01 unanswered for 48 hours.

## Execution evidence

The replay generates traces.json with ordered events, simulated approvals, model scores and final states. Architecture.svg shows the system design. The separate report covers the outcomes and limitations. The video advances the simulated clock in a slightly different order from the automated replay.

## Scope

This is a single-user local simulation. Each fictional ticket represents one customer. The gateway writes to a separate local SQLite database. No network messaging, real customer records or external inference services are used. The clock advances only when requested. The local dashboard has no login and should remain on loopback.
