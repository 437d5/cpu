"""Serve documentation, CPU demonstration, Snake, and a file-backed leaderboard."""
import argparse
import json
import os
import threading
import unicodedata
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from emulator_api import execute, PRESETS

ROOT = Path(__file__).resolve().parent


class ScoreStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def _read(self):
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding='utf-8'))

    def leaders(self):
        with self.lock:
            return sorted(self._read(), key=lambda r: (-r['score'], r['updated_at'], r['nickname'].casefold()))

    def save(self, nickname, score):
        if not isinstance(nickname, str):
            raise ValueError('Введите никнейм.')
        nickname = unicodedata.normalize('NFKC', nickname).strip()
        if not 1 <= len(nickname) <= 24 or any(unicodedata.category(c).startswith('C') for c in nickname):
            raise ValueError('Никнейм: от 1 до 24 символов без управляющих символов.')
        if type(score) is not int or not 0 <= score <= 3970 or score % 10:
            raise ValueError('Некорректное количество очков.')
        with self.lock:
            records = self._read()
            record = next((r for r in records if r['nickname'].casefold() == nickname.casefold()), None)
            improved = record is None or score > record['score']
            if improved:
                if record is not None:
                    records.remove(record)
                record = {'nickname': nickname, 'score': score, 'updated_at': datetime.now(timezone.utc).isoformat()}
                records.append(record)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix('.tmp')
                try:
                    with temporary.open('w', encoding='utf-8') as f:
                        json.dump(records, f, ensure_ascii=False, indent=2)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(temporary, self.path)
                finally:
                    temporary.unlink(missing_ok=True)
            return {'nickname': record['nickname'], 'best': record['score'], 'improved': improved}


def make_handler(store):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / 'dist'), **kwargs)

        def respond(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if urlsplit(self.path).path == '/api/emulator/presets':
                self.respond(200, {'presets': PRESETS})
            elif urlsplit(self.path).path == '/api/scores':
                try:
                    self.respond(200, {'scores': store.leaders()})
                except (OSError, ValueError, KeyError, TypeError):
                    self.respond(500, {'error': 'Не удалось прочитать файл рекордов.'})
            elif urlsplit(self.path).path.startswith('/api/'):
                self.respond(404, {'error': 'Не найдено.'})
            else:
                super().do_GET()

        def do_POST(self):
            if urlsplit(self.path).path not in ('/api/scores', '/api/emulator'):
                self.respond(404, {'error': 'Не найдено.'})
                return
            # Browser requests must originate from this server.
            origin = self.headers.get('Origin')
            if origin and origin not in ('http://' + self.headers.get('Host', ''), 'https://' + self.headers.get('Host', '')):
                self.respond(403, {'error': 'Недопустимый источник запроса.'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 100000:
                    raise ValueError('Недопустимый размер запроса.')
                if self.headers.get_content_type() != 'application/json':
                    raise ValueError('Ожидается JSON.')
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError('Ожидается объект JSON.')
                if urlsplit(self.path).path == '/api/emulator':
                    result = execute(payload)
                else:
                    result = store.save(payload.get('nickname'), payload.get('score'))
            except (ValueError, UnicodeError, SyntaxError, IndexError) as exc:
                self.respond(400, {'error': str(exc)})
                return
            except (OSError, KeyError, TypeError):
                self.respond(500, {'error': 'Не удалось сохранить файл рекордов.'})
                return
            self.respond(200, result)
    return Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--data-file', type=Path, default=ROOT / 'data' / 'scores.json')
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(ScoreStore(args.data_file)))
    print(f'Документация: http://{args.host}:{args.port}/', flush=True)
    print(f'Змейка: http://{args.host}:{args.port}/snake.html', flush=True)
    print(f'Файл рекордов: {args.data_file.resolve()}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
