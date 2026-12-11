"""Hosted entry point; run one worker because rooms are held in memory."""
import json
import re
from server import BANK, ROOT, LOCK, handle

public_bank = {k: [{a: b for a, b in p.items() if a != 'solution'} for p in ps] for k, ps in BANK.items()}
html = re.sub(r'/\*BANK_START\*/.*?/\*BANK_END\*/', lambda _: json.dumps(public_bank, separators=(',', ':')), (ROOT / 'index.html').read_text(encoding='utf-8'), flags=re.S).encode('utf-8')

def app(environ, start_response):
    method, path = environ.get('REQUEST_METHOD'), environ.get('PATH_INFO')
    status = '200 OK'
    content_type = 'application/json; charset=utf-8'
    if method == 'GET' and path in ('/', '/index.html'):
        content_type, body = 'text/html; charset=utf-8', html
    elif method == 'GET' and path == '/health':
        body = b'{"ok":true}'
    elif method == 'POST' and path == '/api':
        try:
            n = int(environ.get('CONTENT_LENGTH') or 0)
            if not 1 <= n <= 32000:
                raise ValueError('요청 크기 오류')
            request = json.loads(environ['wsgi.input'].read(n))
            if not isinstance(request, dict):
                raise ValueError('잘못된 요청')
            with LOCK:
                result = handle(request)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as e:
            status, result = '400 Bad Request', {'error': str(e)}
        body = json.dumps(result, ensure_ascii=False).encode('utf-8')
    else:
        status, body = '404 Not Found', b'{"error":"Not found"}'
    start_response(status, [('Content-Type', content_type), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('X-Robots-Tag', 'noindex, nofollow')])
    return [body]
