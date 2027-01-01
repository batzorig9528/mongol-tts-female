"""The two speech engines. Each speaks one prepared piece of text at a time."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from . import text as T

RATE = 24000
ORON = ('btsee/oron-tts', '86946b23a59753dc6a074f59a81dc717b4d18535')
VOCOS = ('charactr/vocos-mel-24khz', '0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21')
OMNI = ('k2-fsa/OmniVoice', '3fc979d1cd72492cd679c5ac2611e0d7ac047ba1')
ASR = ('bayartsogt/wav2vec2-large-xlsr-mongolian', None)
BASES = {'oron': [(ORON, ['model.safetensors', 'vocab.txt']), (VOCOS, ['config.yaml', 'pytorch_model.bin'])],
         'omnivoice': [(OMNI, None)]}


def fetch(source, files=None) -> Path:
    """Folder of a Hugging Face model: from the local cache, downloaded the first time."""
    from huggingface_hub import snapshot_download
    repo, revision = source
    try:
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files, local_files_only=True))
    except Exception:
        return Path(snapshot_download(repo, revision=revision, allow_patterns=files))


def device() -> str:
    import torch
    return 'cuda' if torch.cuda.is_available() else 'cpu'


def make_normalizer(vocab: Path):
    from .normalizer.oron_tts.text import MongolianNormalizer
    return MongolianNormalizer(vocab_path=vocab)


class OronEngine:
    """OronTTS (F5-TTS). A voice adds its own small weights and reference recordings."""

    def __init__(self, voice):
        import torch
        from f5_tts.api import F5TTS
        base, vocoder = (fetch(*b) for b in BASES['oron'])
        vocab = base / 'vocab.txt'
        self.voice, self.params = voice, voice.params
        self.normalizer = make_normalizer(vocab)
        self.tts = F5TTS(model='F5TTS_v1_Base', ckpt_file=str(base / 'model.safetensors'), vocab_file=str(vocab),
                         use_ema=False, vocoder_local_path=str(vocoder), device=device())
        if voice.adapter:
            from safetensors.torch import load_file
            weights = load_file(str(voice.adapter))
            params = dict(self.tts.ema_model.named_parameters())
            with torch.no_grad():
                for name, value in weights.items():
                    if name.endswith('.lora_B'):
                        continue
                    if name.endswith('.lora_A'):  # low-rank difference from the base weight
                        target = params[name[:-7]]
                        a, b = value.float(), weights[name[:-1] + 'B'].float()
                        target.copy_((target.float().cpu() + b @ a).to(target))
                    else:
                        params[name].copy_(value)
        self.refs = {}
        import soundfile as sf
        for style, (wav, label) in voice.refs.items():
            label = self.normalizer.normalize(label, strict=True)
            self.refs[style] = (str(wav), label, sf.info(str(wav)).duration / len(label.encode('utf-8')))

    def plan(self, line: str) -> list[tuple[str, str, float]]:
        spoken = T.speakable(self.normalizer.normalize(T.chapter_heading(line), strict=True).strip())
        kind = T.style_of(line)
        pieces = [p for s in T.sentences(spoken) for p in T.split(s, self.params.get('max_chars', 148))]
        pause, end = self.params.get('pause', .17), self.params.get('para_pause', .29)
        return [(p, 'question' if p.endswith('?') else kind, end if i + 1 == len(pieces) else pause)
                for i, p in enumerate(pieces)]

    def speak(self, piece: str, style: str, speed: float, seed: int):
        wav, label, timing = self.refs.get(style) or self.refs['narration']
        y, rate, _ = self.tts.infer(
            ref_file=wav, ref_text=label, gen_text=piece, nfe_step=self.params.get('steps', 32), cfg_strength=2.0,
            sway_sampling_coef=-1.0, speed=speed * self.params.get('speed', 1.0) * timing / self.refs['narration'][2],
            seed=seed, cross_fade_duration=.09, show_info=lambda *a, **k: None, progress=None)
        if rate != RATE:
            raise RuntimeError(f'Дууны давтамж буруу: {rate}')
        return y


class OmniEngine:
    """OmniVoice with a LoRA adapter per voice."""

    def __init__(self, voice):
        import torch
        from omnivoice.models.omnivoice import OmniVoice
        self.voice, self.params, where = voice, voice.params, device()
        base = os.environ.get('MONGOL_TTS_OMNIVOICE') or fetch(*BASES['omnivoice'][0])
        self.model = OmniVoice.from_pretrained(str(base), device_map=where,
                                               dtype=torch.float16 if where == 'cuda' else torch.float32)
        if voice.adapter:
            from omnivoice.utils.lora import load_lora_adapter
            self.model = load_lora_adapter(self.model, str(voice.adapter))
        # The bundled vocabulary is only used to spell out numbers, dates and abbreviations.
        self.normalizer = make_normalizer(Path(__file__).parent / 'normalizer' / 'vocab.txt')

    def _normalize(self, text: str) -> str:
        try:
            return self.normalizer.normalize(text, strict=True).strip() or text
        except Exception:
            return text  # OmniVoice reads raw text too, so an unusual symbol is not fatal

    def plan(self, line: str) -> list[tuple[str, str, float]]:
        kind, pieces = T.style_of(line), T.split(T.chapter_heading(line), self.params.get('max_chars', 200))
        pause, end = self.params.get('pause', .35), self.params.get('para_pause', .8)
        return [(self._normalize(p), kind, end if i + 1 == len(pieces) else pause) for i, p in enumerate(pieces)]

    def speak(self, piece: str, style: str, speed: float, seed: int):
        import numpy as np
        import torch
        torch.manual_seed(seed)
        wav, label = self.voice.refs.get(style) or self.voice.refs['narration']
        y = self.model.generate(text=piece, language='mn', ref_audio=str(wav), ref_text=label,
                                num_step=self.params.get('steps', 32), guidance_scale=2.0,
                                speed=speed * self.params.get('speed', 1.0))[0]
        return shorten_gaps(np.asarray(y, dtype='float32'), self.params.get('max_gap', .4))


ENGINES = {'oron': OronEngine, 'omnivoice': OmniEngine}


def shorten_gaps(x, max_gap: float, frame=.02, floor_db=-40):
    """Cut silences inside a piece down to max_gap seconds."""
    import numpy as np
    n = int(frame * RATE)
    frames = len(x) // n
    if max_gap <= 0 or frames < 2:
        return x
    rms = np.sqrt(np.mean(x[:frames * n].reshape(frames, n) ** 2, axis=1) + 1e-12)
    silent = 20 * np.log10(rms / rms.max()) < floor_db
    keep, limit, i = np.ones(len(x), bool), int(max_gap / frame), 0
    while i < frames:
        j = i
        while j < frames and silent[j]:
            j += 1
        if 0 < i < j < frames and j - i > limit:
            keep[(i + limit // 2) * n:(j - (limit - limit // 2)) * n] = False
        i = max(j, i + 1)
    return x[keep]


def _distance(a, b) -> int:
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


class Checker:
    """Listens to a take with a Mongolian speech recogniser; lower scores are better."""

    def __init__(self):
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
        path = str(fetch(ASR))
        self.processor = Wav2Vec2Processor.from_pretrained(path)
        self.model = Wav2Vec2ForCTC.from_pretrained(path).to(device()).eval()

    def score(self, piece: str, audio) -> float:
        import torch
        import torchaudio
        x = torchaudio.functional.resample(torch.as_tensor(audio, dtype=torch.float32), RATE, 16000).numpy()
        inputs = self.processor(x, sampling_rate=16000, return_tensors='pt').input_values.to(self.model.device)
        with torch.no_grad():
            heard = self.processor.batch_decode(self.model(inputs).logits.argmax(-1))[0]
        piece = re.sub(r'(?<=[а-яёөү])(уу|үү|юу|юү)(?=\s*\?)', r' \1', piece.lower())
        words = lambda s: ''.join(c for c in s.lower() if c.isalpha() or c == ' ').split()
        want, got = words(piece), words(heard)
        if not want:
            return 0.
        first = _distance(want[0], got[0] if got else '')
        return (_distance(''.join(want), ''.join(got)) + first + 3 * max(0, len(got) - len(want))) / len(''.join(want))


def log(message):
    print(message, file=sys.stderr, flush=True)
