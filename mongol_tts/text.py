"""Reading documents and splitting Mongolian text into pieces a voice can speak."""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path


def decode(data: bytes) -> str:
    if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
        return data.decode('utf-32')
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    head = data[:2048]
    for offset, codec in [(1, 'utf-16-le'), (0, 'utf-16-be')]:
        lane = head[offset::2]
        if lane and sum(b in (0, 4) for b in lane) / len(lane) > .68:
            try:
                return data.decode(codec)
            except UnicodeDecodeError:
                pass
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1251')


def paragraphs(text: str):
    """Join wrapped lines; a dialogue dash, blank line or sentence end starts a new paragraph."""
    block = ''
    for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = ' '.join(line.replace('\u00ad', '').split())
        if not line or line.startswith(('—', '–', '- ')) or re.search(r'[.!?…][»”"]?$', block):
            if block:
                yield block
                block = ''
        if line:
            block = (block + ' ' + line).strip()
    if block:
        yield block


def tessdata() -> Path | None:
    for p in (os.environ.get('TESSDATA_PREFIX'), Path(__file__).parents[1] / 'tessdata'):
        if p and (Path(p) / 'mon.traineddata').is_file():
            return Path(p)
    return None


def pdf_text(path: Path, status=lambda message: None) -> tuple[str, int, int]:
    """Text of a PDF, the page count and how many pages needed OCR (only if tesserocr and its data exist)."""
    import pypdfium2 as pdfium
    pages, recognised, ocr = [], 0, None
    try:
        with pdfium.PdfDocument(path) as pdf:
            total = len(pdf)
            for i in range(total):
                page = pdf[i]
                textpage = page.get_textpage()
                text = textpage.get_text_bounded()
                textpage.close()
                if sum(c.isalpha() for c in text) < 8:
                    if ocr is None and tessdata():
                        try:
                            from tesserocr import PyTessBaseAPI
                            ocr = PyTessBaseAPI(path=str(tessdata()), lang='mon+eng')
                        except ImportError:
                            ocr = False
                    if ocr:
                        status(f'{i + 1}/{total} хуудасны зургийг таньж байна…')
                        bitmap = page.render(scale=min(3.5, 3100 / max(*page.get_size(), 1)))
                        with bitmap.to_pil().convert('RGB') as image:
                            ocr.SetImage(image)
                            found = ocr.GetUTF8Text().strip()
                        bitmap.close()
                        if len(found) >= len(text.strip()):
                            text, recognised = found, recognised + bool(found)
                page.close()
                pages.append(text)
    except pdfium.PdfiumError as exc:
        locked = 'password' in str(exc).lower()
        raise ValueError('PDF нууц үгээр хамгаалагдсан байна.' if locked else 'PDF файлыг уншиж чадсангүй.') from exc
    finally:
        if ocr:
            ocr.End()
    return '\n\n'.join(pages), len(pages), recognised


def read_document(path, status=lambda message: None) -> dict:
    path = Path(path)
    if path.suffix.lower() not in ('.txt', '.md', '.pdf'):
        raise ValueError('TXT, MD эсвэл PDF файл сонгоно уу.')
    pages = recognised = 0
    if path.suffix.lower() == '.pdf':
        body, pages, recognised = pdf_text(path, status)
    else:
        body = decode(path.read_bytes())
    lines = [p for p in paragraphs(unicodedata.normalize('NFC', body)) if any(c.isalnum() for c in p)]
    if not lines:
        raise ValueError('Унших текст олдсонгүй. Зурган PDF бол OCR (tesserocr) хэрэгтэй.')
    return dict(text='\n'.join(lines), pages=pages, ocr=recognised, words=sum(len(p.split()) for p in lines))


def style_of(line: str) -> str:
    """narration, dialogue, question or shout, judged from the dash and the punctuation."""
    if line.lstrip()[:1] in ('—', '–', '-'):
        return 'shout' if '!' in line else 'question' if '?' in line else 'dialogue'
    return 'narration'


def split(text: str, limit: int) -> list[str]:
    """Pieces of at most `limit` characters, cut at sentence ends, then commas, then spaces."""
    out, cur = [], ''
    for s in (s.strip() for s in re.split(r'(?<=[.!?…])\s+', text.strip())):
        while len(s) > limit:
            cut = max(s.rfind(mark, int(limit * .4), limit) for mark in (', ', '; ', ': '))
            cut = cut if cut > 0 else s.rfind(' ', 0, limit)
            if cut < 1:
                raise ValueError('Хэт урт, зайгүй үг байна: ' + s[:36] + '…')
            if cur:
                out.append(cur)
                cur = ''
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if cur and len(cur) + 1 + len(s) > limit:
            out.append(cur)
            cur = s
        else:
            cur = f'{cur} {s}'.strip()
    return [p for p in out + [cur] if any(c.isalnum() for c in p)]


ROMAN = [(100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I')]


def roman(numeral: str) -> int | None:
    for value in range(1, 200):
        rest, spelled = value, ''
        for v, s in ROMAN:
            while rest >= v:
                spelled, rest = spelled + s, rest - v
        if spelled == numeral:
            return value
    return None


def chapter_heading(line: str) -> str:
    """"III. Наргүй гудамж" -> "3-р бүлэг, Наргүй гудамж"; voices skip a bare Roman numeral."""
    m = re.fullmatch(r'([IVXLC]{1,7})\.\s+([^.!?…]{1,80})', line)
    return f'{roman(m[1])}-р бүлэг, {m[2]}' if m and roman(m[1]) else line


def speakable(text: str) -> str:
    """Spelling the OronTTS model pronounces better: lower-case sentence starts, joined question particle."""
    text = re.sub(r'\b([А-ЯЁӨҮ])(?=[а-яёөү])', lambda m: m.group(1).lower(), text)
    return re.sub(r'(?<=[а-яёөүА-ЯЁӨҮ]) (уу|үү|юу|юү)(?=\s*\?)', r'\1', text)


def sentences(text: str) -> list[str]:
    """One sentence each; a one-word sentence is too short to speak alone and joins the next one."""
    out: list[str] = []
    for s in (s.strip() for s in re.split(r'(?<=[.?!…])\s+', text) if s.strip()):
        if out and len(out[-1].split()) < 2:
            out[-1] += ' ' + s
        else:
            out.append(s)
    return out
