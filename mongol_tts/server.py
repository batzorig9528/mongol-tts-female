"""Small local HTTP API, standard library only. It listens on this computer alone (127.0.0.1).

GET  /voices
POST /tts   {"text": "...", "voice": "astra", "speed": 1.0, "format": "mp3"}  -> audio
"""
from __future__ import annotations

import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import Reader, default_voice, voices

LIMIT = 200_000
_lock = threading.Lock()  # one synthesis at a time: a single GPU model is loaded
_reader: Reader | None = None


def synthesize(text: str, voice: str, speed: float, fmt: str) -> bytes:
    global _reader
    with _lock:
        if _reader is None or _reader.voice.id != voice:
            _reader = None  # free the old voice before loading the next
            import gc
            import torch
            gc.collect()
            torch.cuda.empty_cache()
            _reader = Reader(voice)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f'voice.{fmt}'
            _reader.save(text, path, speed)
            return path.read_bytes()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code: int, body: bytes, kind='application/json; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def fail(self, code: int, message: str):
        self.reply(code, json.dumps({'error': message}, ensure_ascii=False).encode())

    def do_GET(self):
        if self.path != '/voices':
            return self.fail(404, 'GET /voices эсвэл POST /tts')
        self.reply(200, json.dumps([{'id': v.id, 'label': v.label} for v in voices().values()],
                                   ensure_ascii=False).encode())

    def do_POST(self):
        # Requiring JSON makes browsers ask permission first, so web pages cannot use the API unnoticed.
        if self.path != '/tts' or 'application/json' not in self.headers.get('Content-Type', ''):
            return self.fail(404, 'POST /tts, Content-Type: application/json')
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= LIMIT * 4:
                return self.fail(413, 'Текст хэт урт эсвэл хоосон байна.')
            job = json.loads(self.rfile.read(size))
            fmt, voice = job.get('format', 'mp3'), job.get('voice') or default_voice()
            if fmt not in ('mp3', 'wav') or voice not in voices():
                raise ValueError('format нь mp3/wav, voice нь /voices дотроос байна.')
            audio = synthesize(str(job['text']), voice, float(job.get('speed', 1.0)), fmt)
        except (ValueError, KeyError, TypeError) as exc:
            return self.fail(400, str(exc))
        except Exception as exc:
            return self.fail(500, str(exc)[:400])
        self.reply(200, audio, 'audio/mpeg' if fmt == 'mp3' else 'audio/wav')


def serve(port: int):
    with ThreadingHTTPServer(('127.0.0.1', port), Handler) as httpd:
        print(f'http://127.0.0.1:{port}  (Ctrl+C дарж зогсооно)', flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
