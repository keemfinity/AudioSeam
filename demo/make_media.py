"""Makes the sound and pictures used in the demo recording.

The two music tracks are synthesised here. The spoken clip uses the voice lines
in demo/voice (generated with ElevenLabs); if they are missing it falls back to
the Windows speech voice. The demo video contains no third-party media.

    .venv\\Scripts\\python.exe demo\\make_media.py
"""
import os
import subprocess
import wave

import numpy as np

SR = 44100
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "media")
FONT = "C\\:/Windows/Fonts/segoeuib.ttf"
FONT_REG = "C\\:/Windows/Fonts/segoeui.ttf"


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def lowpass(x, fc, order=2):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (f / fc) ** (2 * order)) ** 0.5, len(x))


def highpass(x, fc):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = (f / fc) ** 2
    return np.fft.irfft(np.fft.rfft(x) * (g / (1 + g)), len(x))


def add(buf, t0, sig, gain=1.0, pan=0.0):
    i = int(t0 * SR)
    if i >= buf.shape[1]:
        return
    n = min(len(sig), buf.shape[1] - i)
    buf[0, i:i + n] += sig[:n] * gain * (1 - max(0, pan))
    buf[1, i:i + n] += sig[:n] * gain * (1 + min(0, pan))


def tone(freq, dur, kind="sine", attack=0.005, release=0.05, decay=None):
    t = np.arange(int(dur * SR)) / SR
    if kind == "sine":
        s = np.sin(2 * np.pi * freq * t)
    elif kind == "epiano":
        s = np.sin(2 * np.pi * freq * t + 1.2 * np.exp(-t * 6) * np.sin(2 * np.pi * freq * 2 * t))
    elif kind == "saw":
        s = sum(np.sin(2 * np.pi * freq * k * t) / k for k in range(1, 14) if freq * k < 9000)
    elif kind == "tri":
        s = sum(((-1) ** i) * np.sin(2 * np.pi * freq * (2 * i + 1) * t) / (2 * i + 1) ** 2
                for i in range(6) if freq * (2 * i + 1) < 9000)
    env = np.minimum(1, t / attack) * np.minimum(1, (dur - t) / release)
    if decay:
        env *= np.exp(-t / decay)
    return s * env


def kick():
    t = np.arange(int(0.32 * SR)) / SR
    return np.sin(2 * np.pi * (48 * t + 90 * 0.035 * (1 - np.exp(-t / 0.035)))) * np.exp(-t / 0.11)


def noise_hit(rng, dur, decay, lo, hi=None):
    n = rng.standard_normal(int(dur * SR))
    n = highpass(n, lo)
    if hi:
        n = lowpass(n, hi)
    t = np.arange(len(n)) / SR
    return n * np.exp(-t / decay)


def finish(buf, path, fade=0.02):
    buf = buf - buf.mean(axis=1, keepdims=True)
    buf = np.tanh(buf / np.abs(buf).max() * 1.6) / np.tanh(1.6) * 0.82
    n = int(fade * SR)
    ramp = np.linspace(0, 1, n)
    buf[:, :n] *= ramp
    buf[:, -n:] *= ramp[::-1]
    pcm = (buf.T * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def night_drive(path):
    """Slow, warm track for the desktop player."""
    rng = np.random.default_rng(7)
    beat = 60 / 78
    bar = 4 * beat
    chords = [(57, [60, 64, 67, 71]), (53, [60, 64, 65, 69]), (48, [59, 64, 67, 72]), (55, [59, 62, 66, 69])]
    cycles = 3
    total = cycles * len(chords) * 2 * bar
    buf = np.zeros((2, int(total * SR) + SR))
    scale = [69, 72, 74, 76, 79, 81, 84]
    pos = 3
    for c in range(cycles * len(chords)):
        root, notes = chords[c % len(chords)]
        t0 = c * 2 * bar
        pad = sum(tone(hz(n) * d, 2 * bar, "saw", attack=0.6, release=0.8)
                  for n in notes for d in (0.996, 1.004))
        add(buf, t0, lowpass(pad, 700), 0.035)
        for b in range(8):
            tb = t0 + b * beat
            if b % 4 in (0, 2):
                add(buf, tb, kick(), 0.75)
            if b % 4 in (1, 3):
                add(buf, tb, noise_hit(rng, 0.25, 0.07, 900, 5000), 0.16)
            for h in range(2):
                add(buf, tb + h * beat * 0.56, noise_hit(rng, 0.06, 0.018, 7000), 0.05, pan=0.3)
            if b in (0, 3, 4, 6):
                add(buf, tb + (0.5 * beat if b == 3 else 0), tone(hz(root - 12), beat * 0.9, "sine", release=0.1), 0.42)
            if b in (0, 2, 5):
                for n in notes:
                    add(buf, tb + (0.5 * beat if b == 5 else 0), tone(hz(n), beat * 1.8, "epiano", decay=0.5), 0.07, pan=-0.2)
            for h in range(2):
                if rng.random() < 0.55:
                    pos = int(np.clip(pos + rng.choice([-2, -1, -1, 1, 1, 2]), 0, len(scale) - 1))
                    add(buf, tb + h * beat * 0.56, tone(hz(scale[pos]), beat * 1.2, "tri", decay=0.28), 0.16, pan=0.25)
                    add(buf, tb + h * beat * 0.56 + beat * 0.75, tone(hz(scale[pos]), beat, "tri", decay=0.2), 0.05, pan=-0.4)
    finish(buf[:, :int(total * SR)], path)
    return total


def morning_run(path):
    """Brighter, faster track for the browser music tab."""
    rng = np.random.default_rng(3)
    beat = 60 / 112
    bar = 4 * beat
    chords = [(50, [62, 66, 69]), (47, [62, 66, 71]), (43, [62, 67, 71]), (45, [61, 64, 69])]
    cycles = 8
    total = cycles * len(chords) * bar
    buf = np.zeros((2, int(total * SR) + SR))
    for c in range(cycles * len(chords)):
        root, notes = chords[c % len(chords)]
        t0 = c * bar
        pad = sum(tone(hz(n) * d, bar, "saw", attack=0.08, release=0.25) for n in notes for d in (0.997, 1.003))
        add(buf, t0, lowpass(pad, 1500), 0.03)
        arp = notes + [notes[0] + 12] + notes[::-1] + [notes[1] + 12]
        for s in range(16):
            ts = t0 + s * beat / 4
            n = arp[s % len(arp)] + (12 if (c // 4) % 2 and s % 4 == 3 else 0)
            add(buf, ts, tone(hz(n), beat * 0.5, "tri", decay=0.12), 0.2, pan=0.35 if s % 2 else -0.35)
            if s % 4 == 0:
                add(buf, ts, kick(), 0.8)
            if s % 4 == 2:
                add(buf, ts, noise_hit(rng, 0.08, 0.025, 6500), 0.09)
            if s % 8 == 4:
                add(buf, ts, noise_hit(rng, 0.2, 0.06, 1200, 6000), 0.13)
            if s % 2 == 0:
                add(buf, ts, tone(hz(root - 12), beat * 0.45, "sine", release=0.04), 0.34)
        lead = [notes[2] + 12, notes[1] + 12, notes[2] + 12, notes[0] + 12]
        for i, n in enumerate(lead):
            add(buf, t0 + i * beat, tone(hz(n), beat * 0.9, "epiano", decay=0.35), 0.1)
    finish(buf[:, :int(total * SR)], path)
    return total


SPEECH = [
    (0.8, "This is a video, playing in a browser tab. The moment it started, the music paused, by itself."),
    (12.6, "Here is the video again. This time, two players are waiting behind it. "
           "When it stops, they come back, one at a time."),
]
VIDEO_LEN = 26.0


def speech(path):
    """Spoken clip for the browser video, over a quiet bed."""
    buf = np.zeros((2, int(VIDEO_LEN * SR)))
    for i, (start, text) in enumerate(SPEECH):
        part = os.path.join(HERE, "voice", f"say{i}.mp3")
        made = not os.path.exists(part)
        if made:
            part = os.path.join(OUT, f"say{i}.wav")
            ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$s.SelectVoice('Microsoft Zira Desktop'); $s.Rate = 0; "
                  f"$s.SetOutputToWaveFile('{part}'); $s.Speak('{text}'); $s.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", part, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                             capture_output=True, check=True).stdout
        v = np.frombuffer(raw, "<i2").astype(float) / 32768
        v = v / np.abs(v).max()
        print(f"speech {i}: {start:.1f}s to {start + len(v) / SR:.1f}s")
        add(buf, start, v, 0.9)
        if made:
            os.remove(part)
    for k, n in enumerate([48, 55, 64, 67]):
        bed = tone(hz(n), VIDEO_LEN, "sine", attack=1.5, release=1.5)
        t = np.arange(len(bed)) / SR
        add(buf, 0, bed * (0.75 + 0.25 * np.sin(2 * np.pi * (0.11 + 0.03 * k) * t)), 0.05, pan=(k - 1.5) / 3)
    finish(buf, path)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    a, b, v = (os.path.join(OUT, n) for n in ("night-drive.wav", "morning-run.wav", "talk.wav"))
    la = night_drive(a)
    lb = morning_run(b)
    speech(v)
    print(f"night drive {la:.1f}s, morning run {lb:.1f}s")

    # Desktop player file: slow gradient, spectrum bars, title.
    ffmpeg("-i", a, "-filter_complex",
           f"gradients=s=1280x720:c0=0x1a1030:c1=0x43204f:c2=0x102a43:c3=0x1a1030:n=4:speed=0.012:r=30:d={la}[bg];"
           "[0:a]showcqt=s=1280x300:r=30:axis=0:sono_h=0:bar_g=3:bar_v=14:count=3,format=rgba,colorkey=black:0.12:0.2[bars];"
           "[bg][bars]overlay=0:420,"
           f"drawtext=fontfile='{FONT}':text='Night Drive':fontcolor=white:fontsize=64:x=72:y=96,"
           f"drawtext=fontfile='{FONT_REG}':text='Demo track · made for the AudioSeam demo':fontcolor=white@0.6:fontsize=28:x=74:y=186[v]",
           "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-c:a", "aac", "-b:a", "192k", "-shortest", os.path.join(OUT, "Night Drive.mp4"))

    # Browser video: different colours, a voice waveform.
    ffmpeg("-i", v, "-filter_complex",
           f"gradients=s=1280x720:c0=0x0b3a4a:c1=0x0e6b6b:c2=0x14324f:c3=0x0b3a4a:n=4:speed=0.02:r=30:d={VIDEO_LEN}[bg];"
           "[0:a]showwaves=s=1280x260:mode=cline:rate=30:colors=white@0.9:scale=sqrt,format=rgba,colorkey=black:0.1:0.2[w];"
           "[bg][w]overlay=0:230[v]",
           "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", os.path.join(OUT, "talk.mp4"))

    ffmpeg("-i", b, "-c:a", "libmp3lame", "-b:a", "192k", os.path.join(OUT, "morning-run.mp3"))
    for p in (a, b, v):
        os.remove(p)
    print("media ready in", OUT)


if __name__ == "__main__":
    main()
