"""Command line: python -m mongol_tts voices | say | read | batch | download | serve"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import threading
from pathlib import Path


def watch_parent(pid: int):
    """Exit when the app that started us closes; Windows leaves child processes running."""
    if os.name != 'nt' or not pid:
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    handle = k32.OpenProcess(0x00100000, False, pid)

    def run():
        if handle:
            k32.WaitForSingleObject(handle, 0xFFFFFFFF)
        os._exit(3)
    threading.Thread(target=run, daemon=True).start()


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(prog='mongol-tts', description='Монгол текстийг дуу болгоно.')
    sub = cli.add_subparsers(dest='action', required=True)
    sub.add_parser('voices', help='хоолойнуудыг жагсаах')
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('-v', '--voice', help='хоолойн нэр (voices командаар харна)')
    common.add_argument('-s', '--speed', type=float, default=1.0)
    common.add_argument('--check', action='store_true', help='дуудлагыг таних загвараар шалгаж, сайныг нь сонгох')
    common.add_argument('--json', action='store_true', help='явцыг JSON мөрөөр хэвлэх')
    common.add_argument('--parent', type=int, default=0, help=argparse.SUPPRESS)
    say = sub.add_parser('say', parents=[common], help='бичсэн текстийг унших')
    say.add_argument('text')
    say.add_argument('-o', '--output', default='voice.mp3')
    read = sub.add_parser('read', parents=[common], help='TXT, MD, PDF файлыг унших')
    read.add_argument('file', type=Path)
    read.add_argument('-o', '--output')
    batch = sub.add_parser('batch', parents=[common], help='JSON жагсаалт [{"text","output"}] унших')
    batch.add_argument('jobs', type=Path)
    get = sub.add_parser('download', help='суурь загваруудыг урьдчилж татах')
    get.add_argument('--engine', choices=['oron', 'omnivoice', 'all'], default='all')
    get.add_argument('--check', action='store_true', help='дуудлага шалгагч загварыг ч татах')
    serve = sub.add_parser('serve', help='локал HTTP API')
    serve.add_argument('--port', type=int, default=8760)
    args = cli.parse_args(argv)

    out = sys.stdout
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding='utf-8')
    use_json = getattr(args, 'json', False)

    def event(kind, **values):
        if use_json:
            print(json.dumps(dict(kind=kind, **values), ensure_ascii=True), file=out, flush=True)
        elif kind == 'progress':
            print(f"  {values['done']}/{values['total']} {values['sample']}", file=out, flush=True)
        else:
            print(values.get('message', ''), file=out, flush=True)

    def progress(done, total, sample):
        event('progress', done=done, total=total, sample=sample[:85])

    from . import Reader, voices
    if args.action == 'voices':
        for v in voices().values():
            print(f'{v.id:12} {v.label}  [{v.engine}]')
        return 0
    if args.action == 'serve':
        from .server import serve as run
        run(args.port)
        return 0
    try:
        with contextlib.redirect_stdout(sys.stderr):  # model libraries print to stdout
            if args.action == 'download':
                from .engines import ASR, BASES, fetch
                for name in BASES if args.engine == 'all' else [args.engine]:
                    for source, files in BASES[name]:
                        print('татаж байна:', source[0])
                        fetch(source, files)
                if args.check:
                    fetch(ASR)
                return 0
            watch_parent(args.parent)
            if args.action == 'say':
                jobs = [dict(text=args.text, output=args.output)]
            elif args.action == 'read':
                from .text import read_document
                doc = read_document(args.file, lambda m: event('status', message=m))
                event('ready', message=f"{doc['words']} үг", words=doc['words'], pages=doc['pages'], ocr=doc['ocr'])
                jobs = [dict(text=doc['text'], output=args.output or str(args.file.with_suffix('.mp3')))]
            else:
                jobs = json.loads(args.jobs.read_text('utf-8'))
            event('status', message='Загварыг ачаалж байна… (анх удаа бол интернэтээс татна)')
            reader = Reader(args.voice, args.check)
            for index, job in enumerate(jobs):
                seconds = reader.save(job['text'], job['output'], args.speed, progress)
                event('done', message=f"Бэлэн: {job['output']} ({seconds:.0f} сек)", index=index,
                      output=str(job['output']), seconds=round(seconds, 2))
        return 0
    except Exception as exc:
        import traceback
        traceback.print_exc(file=sys.stderr)
        event('error', message='Алдаа: ' + (str(exc)[:700] or type(exc).__name__))
        return 1


if __name__ == '__main__':
    sys.exit(main())
