"""Mongol TTS: Mongolian text to speech with several voices.

    from mongol_tts import Reader
    Reader('astra').save('Сайн байна уу.', 'hello.mp3')
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

__version__ = '0.1.0'
RATE = 24000
SEEDS = (37, 241, 71, 1, 2)
GOOD_ENOUGH = .02


@dataclass
class Voice:
    id: str
    label: str
    engine: str
    folder: Path
    refs: dict
    adapter: Path | None = None
    params: dict = field(default_factory=dict)
    credit: str = ''


def voice_folders() -> list[Path]:
    """Bundled voices, then the folders in MONGOL_TTS_VOICES, where users keep their own."""
    extra = [Path(p) for p in os.environ.get('MONGOL_TTS_VOICES', '').split(os.pathsep) if p]
    return [Path(__file__).parent / 'voices', *extra]


def voices() -> dict[str, Voice]:
    found = {}
    for root in voice_folders():
        for cfg_path in sorted(root.glob('*/voice.json')):
            cfg, folder = json.loads(cfg_path.read_text('utf-8')), cfg_path.parent
            refs = {style: (folder / f'{name}.wav', (folder / f'{name}.txt').read_text('utf-8-sig').strip())
                    for style, name in cfg['refs'].items()}
            found[folder.name] = Voice(folder.name, cfg.get('label', folder.name), cfg['engine'], folder, refs,
                                       folder / cfg['adapter'] if cfg.get('adapter') else None,
                                       cfg.get('params', {}), cfg.get('credit', ''))
    return found


def default_voice() -> str:
    known = voices()
    return 'astra' if 'astra' in known else next(iter(known))


def _trim(y):
    """Cut silence at both ends, tame the peak and fade the edges."""
    import numpy as np
    y = np.asarray(y, dtype='float32')
    if len(y) < 120 or not np.isfinite(y).all():
        return None
    rms = np.sqrt(np.mean(np.pad(y, (0, (-len(y)) % 120)).reshape(-1, 120) ** 2, axis=1))
    active = np.flatnonzero(rms > max(.0014, .014 * np.percentile(rms, 95)))
    if not len(active):
        return None
    y = y[max(0, (active[0] - 6) * 120):min(len(y), (active[-1] + 10) * 120)].copy()
    y *= min(1., .95 / max(float(np.max(np.abs(y))), .001))
    ramp = np.linspace(0., 1., min(96, len(y) // 2), dtype='float32')
    y[:len(ramp)] *= ramp
    y[len(y) - len(ramp):] *= ramp[::-1]
    return y


class Reader:
    """One loaded voice. Loading is slow, so keep the Reader and call it many times."""

    def __init__(self, voice: str | None = None, check: bool = False):
        from .engines import ENGINES, Checker
        known, voice = voices(), voice or default_voice()
        if voice not in known:
            raise ValueError(f'Ийм хоолой алга: {voice}. Боломжтой: {", ".join(known)}')
        self.voice = known[voice]
        self.engine = ENGINES[self.voice.engine](self.voice)
        self.checker = Checker() if check else None

    def _take(self, index, piece, style, speed):
        """The piece as audio. With a checker, tries seeds until one is heard back correctly."""
        best = None
        for seed in SEEDS if self.checker else SEEDS[index % 3:index % 3 + 1]:
            y = _trim(self.engine.speak(piece, style, speed, seed))
            if y is None:
                continue
            score = self.checker.score(piece, y) if self.checker else 0.
            if best is None or score < best[0]:
                best = (score, y)
            if score <= GOOD_ENOUGH:
                break
        if best is None:
            raise RuntimeError(f'{index + 1}-р хэсэгт дуу үүссэнгүй: {piece[:60]}')
        return best[1]

    def stream(self, text: str, speed: float = 1.0, progress=None):
        """Yield audio (float32, 24 kHz, mono) piece by piece. One paragraph per line."""
        import numpy as np
        if not .6 <= speed <= 1.6:
            raise ValueError('Хурд 0.6–1.6 хооронд байна.')
        plan = []
        for number, line in enumerate(text.splitlines(), 1):
            if any(c.isalnum() for c in line):
                try:
                    plan += self.engine.plan(' '.join(line.split()))
                except (ValueError, RuntimeError) as exc:
                    raise ValueError(f'{number}-р мөрийг уншихад алдаа гарлаа. {str(exc)[:240]}') from exc
        if not plan:
            raise ValueError('Унших үг олдсонгүй.')
        for index, (piece, style, pause) in enumerate(plan):
            if progress:
                progress(index, len(plan), piece)
            yield np.concatenate([self._take(index, piece, style, speed), np.zeros(round(RATE * pause), 'float32')])
        if progress:
            progress(len(plan), len(plan), '')

    def save(self, text: str, path, speed: float = 1.0, progress=None) -> float:
        """Write .mp3 or .wav and return its length in seconds. The file appears only when complete."""
        import soundfile as sf
        path = Path(path)
        kind = path.suffix.lower()
        if kind == '.mp3':
            config = dict(format='MP3', subtype='MPEG_LAYER_III', bitrate_mode='VARIABLE', compression_level=.3)
        elif kind == '.wav':
            config = dict(format='WAV', subtype='PCM_16')
        else:
            raise ValueError('Гаралтын файл .mp3 эсвэл .wav байна.')
        partial, frames = path.with_name(path.name + '.partial'), 0
        try:
            with sf.SoundFile(partial, 'w', samplerate=RATE, channels=1, **config) as out:
                for y in self.stream(text, speed, progress):
                    out.write(y)
                    frames += len(y)
            os.replace(partial, path)
        finally:
            partial.unlink(missing_ok=True)
        return frames / RATE
