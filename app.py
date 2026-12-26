from http.server import HTTPServer, BaseHTTPRequestHandler
import json, webbrowser, sys
from worker import Desk, ROOT

class Handler(BaseHTTPRequestHandler):
    def respond(self,data,status=200,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.path=='/':
            self.respond((ROOT/'index.html').read_bytes(),200,'text/html')
        elif self.path=='/state':
            self.respond(json.dumps(desk.snapshot()).encode())
        else:
            self.send_error(404)
    def do_POST(self):
        if self.path!='/action' or self.headers.get('Origin')!=url or self.headers.get('Content-Type')!='application/json':
            return self.send_error(403)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=1000:
                raise ValueError('Invalid request size')
            d=json.loads(self.rfile.read(length))
            if d['action']=='advance':
                desk.scan(int(d['value']))
            else:
                desk.act(d['id'],d['action'],d.get('value',''))
            self.respond(json.dumps(desk.snapshot()).encode())
        except (KeyError,TypeError,ValueError,AttributeError) as exc:
            self.respond(json.dumps({'error':str(exc)}).encode(),400)

if __name__=='__main__':
    desk=Desk(sys.argv[1] if len(sys.argv)>1 else ROOT/'state')
    desk.scan()
    url='http://127.0.0.1:8765'
    with HTTPServer(('127.0.0.1',8765),Handler) as server:
        print('Return Desk',url,flush=True)
        if '--quiet' not in sys.argv:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            desk.close()
