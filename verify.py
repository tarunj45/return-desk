import tempfile, unittest, json
from worker import Desk, P, ROOT, route, predict

class Check(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.d=Desk(self.temp.name)
        self.d.scan()
    def tearDown(self):
        self.d.close()
        self.temp.cleanup()
    def state(self,i):
        return self.d.rows()[i-1]['state']
    def test_approval(self):
        self.d.scan()
        self.assertEqual(self.d.snapshot()['receipts'],0)
        self.d.act('S01','approve')
        self.d.act('S01','reply','yes')
        self.assertEqual(self.d.snapshot()['resolved'],1)
    def test_consent(self):
        for i in [2,5]:
            self.assertEqual(self.state(i),'BLOCKED')
            with self.assertRaises(ValueError):
                self.d.act(f'S0{i}','approve')
    def test_refusal(self):
        self.d.act('S01','reject')
        self.d.scan(48)
        self.assertEqual(self.d.snapshot()['receipts'],0)
    def test_cutoff(self):
        self.assertEqual(self.state(6),'NEW')
        self.d.scan(12)
        self.assertEqual(self.state(6),'APPROVAL')
    def test_retry(self):
        self.d.act('S03','approve')
        self.assertEqual(self.state(3),'RETRY')
        self.d.scan(1)
        self.assertEqual(self.state(3),'WAITING')
        self.assertEqual(self.d.snapshot()['receipts'],1)
    def test_timeout(self):
        self.d.act('S03','approve')
        self.d.scan(48)
        self.assertEqual(self.state(3),'EXPIRED')
    def test_outage(self):
        self.d.act('S07','approve')
        self.d.scan(1)
        self.d.scan(2)
        self.assertEqual(self.state(7),'ESCALATED')
    def test_optout(self):
        self.d.act('S03','approve')
        self.d.act('S03','withdraw')
        self.d.scan(5)
        self.assertEqual(self.state(3),'OPTED_OUT')
        self.assertEqual(self.d.rows()[2]['attempts'],1)
    def test_recheck(self):
        self.d.act('S07','approve')
        self.d.q("UPDATE tickets SET shop='no' WHERE id='S07'")
        self.d.scan(1)
        self.assertEqual(self.state(7),'BLOCKED')
    def test_crash(self):
        with self.assertRaises(InterruptedError):
            with self.d.tx():
                self.d.q("UPDATE tickets SET state='READY',approved=? WHERE id='S01'",(json.dumps(P,sort_keys=True),))
            self.d.scan(crash=True)
        self.d.close()
        self.d=Desk(self.temp.name)
        self.d.scan()
        self.assertEqual(self.state(1),'WAITING')
        self.assertEqual(self.d.snapshot()['receipts'],1)
    def test_language(self):
        for s,target in probes.items():
            self.assertEqual(route(s),target,s)
    def test_qualified_yes(self):
        for reply in ['YES?', 'yes 123', 'yes \u0928\u0939\u0940\u0902']:
            self.assertEqual(route(reply),'REVIEW')
    def test_changed_policy(self):
        self.d.act('S07','approve')
        self.d.q("UPDATE tickets SET approved='old' WHERE id='S07'")
        self.d.scan(1)
        self.assertEqual(self.state(7),'APPROVAL')

probes={'YES':'RESOLVED','yes resolved':'RESOLVED','no':'NEEDS_HELP',
        'still waiting please':'NEEDS_HELP','no still broken':'NEEDS_HELP',
        'yes but not fixed':'REVIEW','maybe tomorrow':'REVIEW',
        'STOP please':'OPTED_OUT','yes stop':'OPTED_OUT','leave me alone':'OPTED_OUT'}

def replay():
    with tempfile.TemporaryDirectory() as folder:
        d=Desk(folder)
        d.scan()
        for i in ('S01','S03','S04','S07'):
            d.act(i,'approve',actor='scripted owner')
        d.act('S01','reply','YES')
        d.act('S04','reply','yes but not fixed')
        d.close()
        d=Desk(folder)
        d.scan(1)
        d.act('S03','reply','still waiting please')
        d.scan(2)
        result=d.snapshot()
        result['events'].reverse()
        result['rows']=[{k:v for k,v in row.items() if k!='approved'} for row in result['rows']]
        result['probes']={s:[*predict(s),route(s)] for s in probes}
        (ROOT/'traces.json').write_text(json.dumps(result,indent=2),encoding='utf8')
        print('eligible, unique receipts, confirmed:',result['eligible'],result['receipts'],result['resolved'])
        d.close()
if __name__=='__main__':
    replay()
    unittest.main(verbosity=2)
