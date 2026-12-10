"""Expose capture, compilation and replay through a standard-library HTTP adapter."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
from urllib.parse import urlsplit

from pulsetape.ledger.service import Database
from pulsetape.workbench import service as flow
from pulsetape.workbench.contracts import LIMIT, unique_fields

POSTS = {
    '/capture': (flow.capture, {'name','ticks','width','fragments_input'}, set()),
    '/compile': (flow.compile_card, {'name','alias'}, {'profile'}),
    '/apply': (flow.apply_page, {'device','alias','number'}, set()),
    '/apply-wire': (flow.apply_delivery, {'device','bundle','number'}, set()),
    '/wire': (flow.portable, {'alias','start','count'}, set()),
}
GETS = ['/healthz','/routes','/inventory','/device/{id}','/card/{alias}','/export/{id}']


def get(db, route):
    parts = route.strip('/').split('/')
    match parts:
        case ['healthz']:
            return db.inspect()
        case ['routes']:
            return {'GET': GETS, 'POST': sorted(POSTS)}
        case ['inventory']:
            return flow.inventory(db)
        case ['device', name]:
            return flow.device_status(db,name)
        case ['card', alias]:
            return flow.manifest(db,alias)
        case ['export', name]:
            return flow.export(db,name)
        case _:
            raise LookupError('unknown route')


def post(db, route, body):
    if route not in POSTS:
        raise LookupError('unknown route')
    handler, required, optional = POSTS[route]
    if not isinstance(body, dict) or not required <= body.keys() or body.keys() - required - optional:
        raise ValueError('fields do not match route')
    return handler(db, **body)


def serve(file, interface, port):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(8)
            super().setup()

        def payload(self):
            count = int(self.headers.get('Content-Length','0'))
            if not 0 < count <= LIMIT:
                raise ValueError('request size is outside limit')
            return json.loads(self.rfile.read(count).decode('utf-8'),object_pairs_hook=unique_fields)

        def respond(self, write):
            path = urlsplit(self.path).path
            try:
                with Database(file) as db:
                    value = post(db,path,self.payload()) if write else get(db,path)
            except LookupError as exc:
                status, value = 404, {'error': str(exc)}
            except (ValueError, RecursionError) as exc:
                status, value = 400, {'error': str(exc)}
            except sqlite3.Error:
                status, value = 503, {'error': 'ledger unavailable'}
            else:
                status = 200
            raw = json.dumps(value).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self.respond(False)

        def do_POST(self):
            self.respond(True)

    with ThreadingHTTPServer((interface,port), Handler) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
