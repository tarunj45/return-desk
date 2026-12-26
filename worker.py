"""Return Desk | offline, synthetic service follow-up worker."""
import json, re, sqlite3, sys, math, time
from pathlib import Path
from collections import Counter
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
P = json.loads((ROOT/'policy.json').read_text(encoding='utf-8-sig'))
# ticket, consent register, shop record, age in hours, simulated gateway mode
CASES = [('S01','yes','yes',30,'ok'), ('S02','yes','no',35,'ok'),
         ('S03','yes','yes',40,'lost_ack'), ('S04','yes','yes',28,'ok'),
         ('S05','yes',None,29,'ok'), ('S06','yes','yes',12,'ok'),
         ('S07','yes','yes',31,'offline')]
def tokens(s):
    return re.findall('[a-z]+',s.lower())

# Multinomial Naive Bayes, add-one smoothing, uniform class priors.
counts = {k:Counter(w for s in rows for w in tokens(s)) for k,rows in P['training'].items()}
vocab = set().union(*counts.values())
def predict(s):
    words = [w for w in tokens(s) if w in vocab]
    scores = {k:sum(math.log((c[w]+1)/(c.total()+len(vocab))) for w in words)
              for k,c in counts.items()}
    weights = {k:math.exp(v-max(scores.values())) for k,v in scores.items()}
    best = max(weights,key=weights.get)
    return best, round(weights[best]/sum(weights.values()),4)

def route(s):
    label,score = predict(s)
    phrase = ' '.join(tokens(s))
    if re.search(r'\b(stop|unsubscribe|remove me|do not contact|no messages|opt out)\b',phrase):
        return 'OPTED_OUT'
    # Never silently strip a qualifier in another script or a question mark.
    if not re.fullmatch(r'[a-zA-Z ]+[.! ]*',s.strip()):
        return 'REVIEW'
    if phrase in ('yes','yes fixed','resolved','fixed','all done','yes resolved'):
        return 'RESOLVED'
    if phrase=='no':
        return 'NEEDS_HELP'
    if label=='stop' and score>=.60:
        return 'OPTED_OUT'
    return 'NEEDS_HELP' if label=='help' and score>=.55 else 'REVIEW'

class Desk:
    def __init__(self,folder=ROOT/'state'):
        folder = Path(folder)
        folder.mkdir(exist_ok=True,parents=True)
        self.db = sqlite3.connect(folder/'desk.db', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.q = self.db.execute
        self.gateway = sqlite3.connect(folder/'provider.db', isolation_level=None)
        self.gateway.execute('CREATE TABLE IF NOT EXISTS receipts(key TEXT PRIMARY KEY, body TEXT, accepted INTEGER)')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, registry TEXT, shop TEXT,
          age INTEGER, fault TEXT, state TEXT DEFAULT 'NEW', attempts INTEGER DEFAULT 0,
          due INTEGER DEFAULT 0, sent INTEGER, approved TEXT, eligible INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, hour INTEGER,
          ticket TEXT REFERENCES tickets(id), actor TEXT, action TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS clock(hour INTEGER);
        PRAGMA foreign_keys=ON;
        """)
        with self.tx():
            if not self.q('SELECT * FROM clock').fetchone():
                self.q('INSERT INTO clock VALUES(0)')
                self.db.executemany('INSERT INTO tickets(id,registry,shop,age,fault) VALUES(?,?,?,?,?)',CASES)
    def close(self):
        self.db.close()
        self.gateway.close()
    @contextmanager
    def tx(self):
        self.q('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
    def now(self):
        return self.q('SELECT hour FROM clock').fetchone()[0]
    def rows(self):
        return [dict(r) for r in self.q('SELECT * FROM tickets ORDER BY id')]
    def event(self,i,actor,action,detail):
        self.q('INSERT INTO events(hour,ticket,actor,action,detail) VALUES(?,?,?,?,?)',
               (self.now(),i,actor,action,detail))
    def move(self,i,state,actor,detail):
        self.q('UPDATE tickets SET state=? WHERE id=?',(state,i))
        self.event(i,actor,state,detail)
    def scan(self,advance=0,crash=False):
        if not isinstance(advance,int) or advance<0:
            raise ValueError('Use positive whole hours')
        with self.tx():
            self.q('UPDATE clock SET hour=hour+?',(advance,))
            for r in self.rows():
                i,s = r['id'],r['state']
                if s=='WAITING' and self.now()-r['sent']>=P['window_hours']:
                    self.move(i,'EXPIRED','monitor','48h elapsed. No repeat contact.')
                if s not in ('NEW','APPROVAL','READY','RETRY'):
                    continue
                if r['registry']!='yes' or r['shop']!='yes':
                    self.move(i,'BLOCKED','policy',f"Consent registry={r['registry']}, shop={r['shop']}. Verify offline.")
                elif s=='NEW' and r['age']+self.now()>=P['min_age_hours']:
                    self.q('UPDATE tickets SET eligible=1 WHERE id=?',(i,))
                    self.move(i,'APPROVAL','planner',f"{P['version']} | age {r['age']+self.now()}h | both sources agree")
                elif s in ('READY','RETRY') and self.now()>=r['due']:
                    self.deliver(r,crash)
    def deliver(self,r,crash):
        i,n = r['id'],r['attempts']+1
        if r['approved']!=json.dumps(P,sort_keys=True):
            self.move(i,'APPROVAL','policy','Policy changed. Review again.')
            return
        key = 'checkin/'+i
        self.q('UPDATE tickets SET attempts=? WHERE id=?',(n,i))
        if r['fault']!='offline':
            inserted = self.gateway.execute('INSERT OR IGNORE INTO receipts VALUES(?,?,?)',(key,P['template'],self.now())).rowcount
            if crash:
                raise InterruptedError('Stopped after independent gateway commit')
            if not inserted or r['fault']!='lost_ack':
                accepted = self.gateway.execute('SELECT accepted FROM receipts WHERE key=?',(key,)).fetchone()[0]
                self.q('UPDATE tickets SET sent=? WHERE id=?',(accepted,i))
                self.move(i,'EXPIRED' if self.now()-accepted>=P['window_hours'] else 'WAITING','gateway',key+(' accepted' if inserted else ' receipt reused, duplicate prevented'))
                return
        reason = 'ack lost' if r['fault']=='lost_ack' else 'provider offline'
        if n>=P['max_attempts']:
            self.move(i,'ESCALATED','gateway',reason+' | retry limit reached')
        else:
            due = self.now()+2**(n-1)
            self.q('UPDATE tickets SET due=? WHERE id=?',(due,i))
            self.move(i,'RETRY','gateway',f'{key} | {reason} | attempt {n}, retry at +{due}h')
    def act(self,i,action,value='',actor='operator'):
        with self.tx():
            r = self.q('SELECT * FROM tickets WHERE id=?',(i,)).fetchone()
            if not r:
                raise ValueError('Unknown ticket')
            s = r['state']
            if action=='withdraw':
                self.q("UPDATE tickets SET registry='no' WHERE id=?",(i,))
                self.move(i,'OPTED_OUT',actor,'Consent withdrawn')
            elif s=='APPROVAL' and action in ('approve','reject'):
                self.q('UPDATE tickets SET approved=? WHERE id=?',(json.dumps(P,sort_keys=True),i))
                self.move(i,'READY' if action=='approve' else 'REJECTED',actor,action+' | '+P['template'])
            elif s=='WAITING' and action=='reply' and 0<len(value.strip())<=160:
                self.event(i,'simulator','REPLY',value)
                label,score = predict(value)
                result = route(value)
                self.move(i,result,'triage',f'NB {label} {score:.2f} | policy {P["version"]}')
                if result=='OPTED_OUT':
                    self.q("UPDATE tickets SET registry='no' WHERE id=?",(i,))
            else:
                raise ValueError('Action unavailable in '+s)
        self.scan()
    def snapshot(self):
        rows = self.rows()
        return dict(hour=self.now(),rows=rows,template=P['template'],
                    eligible=sum(r['eligible'] for r in rows),
                    resolved=sum(r['state']=='RESOLVED' for r in rows),
                    receipts=self.gateway.execute('SELECT COUNT(*) FROM receipts').fetchone()[0],
                    events=[dict(r) for r in self.q('SELECT * FROM events ORDER BY seq DESC')])
