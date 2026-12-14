#!/usr/bin/env python3
"""Generate 10 Cantonese TTS samples with local open-source eSpeak NG.

Engine: eSpeak NG 1.51, voice `yue` (Chinese_(Cantonese), sit/yue).
This is a robotic formant synthesizer: it proves Cantonese phonology/tone
generation locally, but it is NOT the iPhone Sin-ji voice, NOT native
Guangzhou quality, and NOT a substitute for real-device + native-speaker
acceptance (both PENDING).

Usage (Ubuntu): apt-get download espeak-ng libespeak-ng1 espeak-ng-data
libpcaudio0 libsonic0; extract debs; set ESPEAK_BIN / ESPEAK_PATH /
LD_LIBRARY_PATH accordingly, then run this script. Or with espeak-ng
installed system-wide, just run it.
"""
import hashlib, json, os, pathlib, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
SAMPLES = [
    ("唔該你，呢個幾多錢？", "谢谢你，这个多少钱？"),
    ("我今日返屋企，聽日見。", "我今天回家，明天见。"),
    ("你食咗飯未？我仲未食。", "你吃饭了吗？我还没吃。"),
    ("早晨，你今日點呀？", "早上好，你今天怎么样？"),
    ("我唔知呢度係邊度。", "我不知道这里是哪里。"),
    ("呢件衫好靚，幾多錢呀？", "这件衣服很漂亮，多少钱？"),
    ("我想飲水，唔該。", "我想喝水，谢谢。"),
    ("而家幾點鐘？我哋快啲行啦。", "现在几点？我们快点走吧。"),
    ("佢聽日返工，琴日休息。", "他明天上班，昨天休息。"),
    ("一百二十三蚊，唔該晒。", "一百二十三块钱，非常感谢。"),
]

def main():
    espeak = os.environ.get("ESPEAK_BIN", "espeak-ng")
    path = os.environ.get("ESPEAK_PATH", "")
    outdir = HERE / "samples"; outdir.mkdir(exist_ok=True)
    manifest = []
    for i, (yue, zh) in enumerate(SAMPLES, 1):
        wav = outdir / f"cantonese-{i:02d}.wav"
        cmd = [espeak]
        if path: cmd.append(f"--path={path}")
        cmd += ["-v", "yue", "-s", "150", "-w", str(wav), yue]
        subprocess.run(cmd, check=True)
        ipa_cmd = [espeak] + ([f"--path={path}"] if path else []) + ["-v", "yue", "--ipa=3", "-q", yue]
        ipa = subprocess.run(ipa_cmd, capture_output=True, text=True, check=True).stdout.strip().replace("\n", " ")
        data = wav.read_bytes()
        # duration from WAV header (PCM16 mono 22050Hz from espeak-ng)
        import wave, contextlib
        with contextlib.closing(wave.open(str(wav))) as w:
            dur = round(w.getnframes() / w.getframerate(), 3)
            rate, ch = w.getframerate(), w.getnchannels()
        manifest.append({
            "file": f"samples/{wav.name}", "cantonese_text": yue, "mandarin_text": zh,
            "engine": "eSpeak NG 1.51 (local, open source)", "voice": "yue Chinese_(Cantonese) sit/yue",
            "ipa_with_tones": ipa, "bytes": len(data), "duration_s": dur,
            "sample_rate": rate, "channels": ch,
            "sha256": hashlib.sha256(data).hexdigest(),
        })
        print(wav.name, dur, "s", manifest[-1]["sha256"][:12], yue)
    (HERE / "samples" / "manifest.json").write_text(
        json.dumps({"engine_note": "Robotic local formant TTS; not iPhone Sin-ji, not native Guangzhou quality proof.",
                    "samples": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("manifest written", len(manifest))

if __name__ == "__main__":
    sys.exit(main())
