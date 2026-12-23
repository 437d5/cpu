import concurrent.futures
import http.client
import io
from types import SimpleNamespace
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from server import ScoreStore, make_handler


class ScoresTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'scores.json'
        self.store = ScoreStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_best_and_restart(self):
        self.assertEqual(self.store.leaders(), [])
        self.store.save(' Игрок ', 20)
        self.assertFalse(self.store.save('игрок', 10)['improved'])
        self.assertEqual(ScoreStore(self.path).leaders()[0]['score'], 20)
        self.store.save('ИГРОК', 50)
        self.assertEqual(len(self.store.leaders()), 1)
        self.assertEqual(self.store.leaders()[0]['score'], 50)

    def test_concurrent_writes(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i: self.store.save('Player', i * 10), range(30)))
        self.assertEqual(ScoreStore(self.path).leaders()[0]['score'], 290)

    def test_invalid_input(self):
        for name, score in [('', 0), ('x'*25, 0), ('a\n', 1), ('a\x00b', 0), ('a', True), ('a', -10), ('a', 4000), ('a', 11), ('a', '20')]:
            with self.subTest(name=name, score=score), self.assertRaises(ValueError):
                self.store.save(name, score)
        self.assertFalse(self.path.exists())

    def test_corrupt_file_preserved(self):
        self.path.write_text('broken')
        with self.assertRaises(ValueError):
            self.store.save('a', 10)
        self.assertEqual(self.path.read_text(), 'broken')

    def test_api_without_socket(self):
        class Connection:
            def __init__(self, raw):
                self.input = io.BytesIO(raw)
                self.output = io.BytesIO()
            def makefile(self, *args):
                return self.input
            def sendall(self, data):
                self.output.write(data)

        def request(method, path, payload=None):
            data = json.dumps(payload).encode() if payload is not None else b''
            raw = (f'{method} {path} HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n').encode() + data
            connection = Connection(raw)
            make_handler(self.store)(connection, ('127.0.0.1', 1234), SimpleNamespace(server_name='localhost', server_port=8000))
            headers, body = connection.output.getvalue().split(b'\r\n\r\n', 1)
            return int(headers.split()[1]), body

        status, body = request('POST', '/api/scores', {'nickname': 'Тест', 'score': 40})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['best'], 40)
        status, body = request('GET', '/api/scores')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['scores'][0]['nickname'], 'Тест')
        self.assertEqual(request('POST', '/api/scores', {'nickname': '', 'score': 5})[0], 400)
        self.assertEqual(request('POST', '/api/missing', {})[0], 404)
        status, body = request('GET', '/api/emulator/presets')
        self.assertEqual(status, 200)
        self.assertIn('1', json.loads(body)['presets'])
        status, body = request('POST', '/api/emulator', {'preset': '2', 'action': 'run'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['result32'], 1220000)
        self.assertEqual(request('POST', '/api/emulator', {'source': 'NOPE'})[0], 400)
        for path in ('/', '/snake.html', '/snake.js', '/snake.css', '/emulator.html', '/emulator.js', '/emulator.css'):
            self.assertEqual(request('GET', path)[0], 200)

    def test_http(self):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.store))
        except PermissionError:
            self.skipTest('Окружение запрещает открывать сетевые сокеты')
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connection = http.client.HTTPConnection(*server.server_address, timeout=3)
        try:
            connection.request('POST', '/api/scores', json.dumps({'nickname':'Test', 'score':30}), {'Content-Type':'application/json'})
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())['best'], 30)
            connection.request('GET', '/api/scores')
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())['scores'][0]['score'], 30)
            for url in ('/', '/snake.html', '/snake.js', '/snake.css'):
                connection.request('GET', url)
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                response.read()
            connection.request('POST', '/api/scores', '{}', {'Content-Type':'application/json','Origin':'http://other.example'})
            response=connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
