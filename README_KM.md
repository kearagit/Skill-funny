# វីដេអូកំប្លែង Stickman ជាភាសាខ្មែរ (Khmer Stickman Comedy Skit)

គម្រោងនេះប្រើប្រាស់ `stickman-comedy-skit-video-skill.zip` ហើយត្រូវបានកែសម្រួលបន្ថែមក្នុងថត `stickman-km/` ដើម្បីគាំទ្រ៖
- អក្សរខ្មែរ (`Khmer Unicode`) និងរកពុម្ពអក្សរខ្មែរស្វ័យប្រវត្តិ (`Noto Sans Khmer`, `Battambang`, `Hanuman`, `Khmer OS`)
- សំឡេងសន្ទនាភាសាខ្មែរតាម Microsoft Edge Neural TTS ឥតគិតថ្លៃ៖
  - `sokha` (បុគ្គលិក)៖ `km-KH-PisethNeural`
  - `boss` (ថៅកែ)៖ `km-KH-SreymomNeural`
- ដំណើរការបានទោះគ្មាន `numpy` ឬ `ffmpeg` (ប្រើ pure Python + PyAV fallback)

## របៀបបង្កើតវីដេអូពេញលេញ (មានសំឡេងខ្មែរ + អក្សរខ្មែរច្បាស់)

ដំណើរការលើកុំព្យូទ័រដែលមានអ៊ីនធឺណិត៖

```bash
bash run_km_video.sh
```

ឬដំណើរការដោយផ្ទាល់៖

```bash
pip install pillow numpy edge-tts
# (Ubuntu/Debian) ដំឡើងពុម្ពអក្សរខ្មែរ៖
sudo apt-get install -y ffmpeg fonts-noto-core

python3 stickman-km/engine/render.py skits/raise-day-km.json --voice free --out out/raise-day-km.mp4
```

## ឯកសារសំខាន់ៗ
- `skits/raise-day-km.json`៖ សាច់រឿងកំប្លែងការិយាល័យ «សុំឡើងប្រាក់ខែ»
- `stickman-km/engine/render.py`៖ កម្មវិធី Render វីដេអូ (គាំទ្រអក្សរខ្មែរ)
- `stickman-km/engine/sfx.py`៖ សំឡេងបែបផែនកំប្លែង (whoosh, boing, drum, pop)
- `run_km_video.sh`៖ ស្គ្រីបរត់ម្ដងបានទាំងអស់
