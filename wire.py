import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.payload = {'error': code, 'message': message, **details}
        if status == 202:
            self.payload['status'] = 'pending'


def identifier(value, name):
    if (not isinstance(value, str) or not value.strip()
            or any(not char.isprintable() for char in value)):
        raise Problem(400, 'INVALID_IDENTIFIER', f'{name} must be a nonblank printable string')
    return value


def positive_int(value, name):
    if type(value) is not int or value < 1:
        raise Problem(400, 'INVALID_INTEGER', f'{name} must be a positive integer')
    return value


def json_text(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'), sort_keys=True)


def resource(path, *keys):
    return path + ''.join('/' + quote(str(key), safe='') for key in keys)


def request_json(base, path, body=None, *, timeout=10):
    data = None if body is None else json_text(body).encode('ascii')
    request = Request(base + path, data=data, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        payload = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError('Expected a JSON object from the service')
        return response.code, payload


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0:
                raise ValueError('empty body')
            body = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError) as error:
            raise Problem(400, 'INVALID_JSON', 'Expected a JSON object') from error
        if not isinstance(body, dict):
            raise Problem(400, 'INVALID_JSON', 'Expected a JSON object')
        return body

    def _dispatch(self):
        parts = tuple(unquote(part) for part in urlsplit(self.path).path.split('/')[1:])
        try:
            body = self._read_body() if self.command == 'POST' else None
            result = self.route(self.command, parts, body)
        except Problem as error:
            result = error.status, error.payload
        if result is None:
            self.close_connection = True
            return
        status, payload = result
        content = json_text(payload).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def loopback_server(handler, port):
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


def server_url(server):
    return f'http://127.0.0.1:{server.server_address[1]}'


@contextmanager
def running_server(server):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join()
