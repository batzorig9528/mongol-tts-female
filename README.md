# Mongol TTS: Эмэгтэй

Эмэгтэй хоолой. Монгол текстийг таны компьютер дээр дуу болгоно, текст гадагш явахгүй.

*Offline Mongolian text to speech: female voice. Command line, Python library and local HTTP API.*

Жишээ: [samples/sample.mp3](samples/sample.mp3)

## Суулгах (Windows 10/11)

[Git](https://git-scm.com/download/win) хэрэгтэй. NVIDIA GPU (6 GB) зөвлөнө, GPU-гүй бол удаан ажиллана.

```powershell
git clone https://github.com/batzorig9528/mongol-tts-female
cd mongol-tts-female
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Python болон бүх сан энэ хавтсанд сууна. Суурь загварыг (~1.4 GB) анх удаа Hugging Face-ээс татна. Өөр төсөл хэрэггүй.

## Ашиглах

```powershell
.venv\Scripts\mongol-tts say "Сайн байна уу. Өнөөдөр тэнгэр цэлмэг байна." -o hello.mp3
.venv\Scripts\mongol-tts read nom.pdf -o nom.mp3        # TXT, MD, PDF
.venv\Scripts\mongol-tts read nom.txt --check           # дуудлагаа шалгаж, алдаатай бол дахин уншина (удаан)
.venv\Scripts\mongol-tts serve                          # локал API: http://127.0.0.1:8760
```

```python
from mongol_tts import Reader
Reader().save('Сайн байна уу.', 'hello.mp3', speed=1.0)
```

Догол мөр бүрийг шинэ мөрөөс, харилцан яриаг `—` зураасаар эхлүүлнэ. Тоо, огноог үгээр уншина.

## Бусад хоолой

[Астра](https://github.com/batzorig9528/mongol-tts-astra) · [Астра (OmniVoice)](https://github.com/batzorig9528/mongol-tts-astra-omni) · [Зохиол уншигч](https://github.com/batzorig9528/mongol-tts-zohiol) · [Шүлэг уншигч](https://github.com/batzorig9528/mongol-tts-shuleg) · [Эрэгтэй](https://github.com/batzorig9528/mongol-tts-male)

Цонхтой апп: [Vnoval Generate](https://github.com/batzorig9528/vnoval-generate).

## Лиценз

Код MIT. Хоолой болон үүсгэсэн дуу **арилжааны бус** хэрэглээнд (CC BY-NC 4.0). Бодит хүнийг дуурайх, залилахад
ашиглахыг хориглоно. [NOTICE.md](NOTICE.md)-ийг үзнэ үү.
