"""Interactive fallback for systems with restricted loopback access."""
from worker import Desk, ROOT
import sys
desk=Desk(sys.argv[1] if len(sys.argv)>1 else ROOT/'state')
desk.scan()
print('Synthetic only. Commands: approve S01 | reject S01 | reply S01 YES | withdraw S03 | advance 1 | history S01 | quit')
print(desk.snapshot()['template'])
try:
    while True:
        data=desk.snapshot()
        print(f"Hour +{data['hour']} | Unique check-ins {data['receipts']} | Confirmed {data['resolved']}/{data['eligible']}")
        for r in data['rows']:
            print(r['id'],r['registry'],r['shop'],r['state'])
        try:
            parts=input('desk> ').strip().split(maxsplit=2)
            if not parts: continue
            cmd=parts[0].lower()
            if cmd=='quit': break
            if cmd=='advance': desk.scan(int(parts[1]))
            elif cmd=='history':
                for e in reversed(data['events']):
                    if e['ticket']==parts[1].upper(): print(e)
            else: desk.act(parts[1].upper(),cmd,parts[2] if len(parts)>2 else '')
        except (ValueError, IndexError) as exc: print('Check your command:',exc)
except (EOFError,KeyboardInterrupt):
    pass
finally:
    desk.close()
