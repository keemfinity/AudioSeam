"""Cuts the recorded take into the finished demo: title card, captions, narration
(demo\voice\narration, with the apps dipped under it), end card, plus a short
silent GIF for the README.

    .venv\\Scripts\\python.exe demo\\edit.py
"""
import json
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
TMP = os.path.join(OUT, "edit")
W, H, FPS = 1920, 1080, 30
BG = (14, 14, 16)
ACCENT = (242, 107, 58)
FONTS = "C:/Windows/Fonts/"

START, END = 1.0, 49.5            # part of the take that is used
TITLE, OUTRO, XF = 3.6, 4.4, 0.5       # minimum card lengths
VOICE = os.path.join(HERE, "voice", "narration")     # n0.mp3 ... n8.mp3, one per line below

TITLE_LINE = "One sound at a time."                   # n0 is spoken over the title card
END_LINE = "Free and open source, for Windows."       # n8 is spoken over the end card
# (event in take.json that the line follows, caption). Narration files n1..n7 go with them;
# what they say is in voice\narration\script.txt.
LINES = [
    (None, "Music is playing in VLC."),
    ("video_play", "Start a YouTube video, and the music pauses by itself."),
    ("video_stop", "Pause the video, and the music picks up right where it left off."),
    ("music_play", "Now play a song in Spotify. It takes over."),
    ("video_play_2", "And it stacks. Each new sound pauses the one before it."),
    ("video_stop_2", "Stop the newest one, and the one before it comes back."),
    ("music_stop", "And you're back where you started, without touching VLC once."),
]


def font(name, size):
    return ImageFont.truetype(FONTS + name, size)


def logo(d, x, y, s):
    """The two blocks from the app icon."""
    d.rounded_rectangle([x, y, x + s * 0.42, y + s], radius=s * 0.12, fill=(*ACCENT, 120))
    d.rounded_rectangle([x + s * 0.58, y, x + s, y + s], radius=s * 0.12, fill=(*ACCENT, 255))


def card(path, title, line, small=None):
    im = Image.new("RGBA", (W, H), (*BG, 255))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f1, f2, f3 = font("seguisb.ttf", 112), font("segoeui.ttf", 46), font("segoeui.ttf", 30)
    tw = d.textlength(title, font=f1)
    s = 92
    x = (W - (s + 36 + tw)) / 2
    logo(d, x, 400, s)
    d.text((x + s + 36, 446), title, font=f1, fill=(255, 255, 255, 255), anchor="lm")
    d.text((W / 2, 580), line, font=f2, fill=(255, 255, 255, 190), anchor="mm")
    if small:
        d.text((W / 2, 660), small, font=f3, fill=(255, 255, 255, 120), anchor="mm")
    Image.alpha_composite(im, layer).convert("RGB").save(path)


def caption(path, text):
    im = Image.new("RGBA", (W, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((W / 2, 80), text, font=font("seguisb.ttf", 44), fill=(255, 255, 255, 255), anchor="mm")
    im.save(path)


def length(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                capture_output=True, text=True, check=True).stdout)


def run(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def main():
    os.makedirs(TMP, exist_ok=True)
    take = json.load(open(os.path.join(OUT, "take.json"), encoding="utf-8"))
    ev = dict(take["events"])
    # the cards last as long as the lines spoken over them
    global TITLE, OUTRO
    first, closing = os.path.join(VOICE, "n0.mp3"), os.path.join(VOICE, f"n{len(LINES) + 1}.mp3")
    if os.path.exists(first):
        TITLE = max(TITLE, 0.3 + length(first) + 0.9)
    if os.path.exists(closing):
        OUTRO = max(OUTRO, 1.8 + length(closing) + 1.4)
    body = END - START
    total = TITLE + body + OUTRO - 2 * XF
    shift = TITLE - XF - START                      # take time -> time in the finished video

    # caption i runs from just after its event to just before the next one
    starts = [START + 0.2 if e is None else ev[e] + 0.3 for e, _ in LINES]
    CAPTIONS = [(a, (starts[i + 1] - 0.7) if i + 1 < len(starts) else END - 0.2, text)
                for i, (a, (_, text)) in enumerate(zip(starts, LINES))]
    # narration: (file, time in the finished video)
    voice = [(0, 0.3)] + [(i + 1, a + shift + 0.35) for i, (a, _, _) in enumerate(CAPTIONS)]
    voice = [(os.path.join(VOICE, f"n{i}.mp3"), t) for i, t in voice]
    voice = [v for v in voice if os.path.exists(v[0])]
    # the closing line waits for the end card and for the line before it to finish
    if voice and os.path.exists(closing):
        voice.append((closing, max(TITLE + body - 2 * XF + 1.0, voice[-1][1] + length(voice[-1][0]) + 0.9)))

    card(os.path.join(TMP, "title.png"), "AudioSeam", TITLE_LINE,
         "Pauses your music when something else plays, and brings it back.")
    card(os.path.join(TMP, "end.png"), "AudioSeam", END_LINE,
         "Spotify, VLC, browser tabs and other media players.")
    for i, (_, _, text) in enumerate(CAPTIONS):
        caption(os.path.join(TMP, f"cap{i}.png"), text)

    inputs = ["-loop", "1", "-t", str(TITLE), "-i", os.path.join(TMP, "title.png"),
              "-ss", str(START), "-t", str(body), "-i", os.path.join(OUT, "take.mp4"),
              "-loop", "1", "-t", str(OUTRO), "-i", os.path.join(TMP, "end.png"),
              # the wav starts slightly before the first video frame
              "-ss", f"{START - take['audio_offset']:.3f}", "-t", str(body), "-i", os.path.join(OUT, "take.wav")]
    norm = f"fps={FPS},format=yuv420p,setsar=1,settb=AVTB"
    fc = [f"[0:v]{norm}[t]", f"[2:v]{norm}[e]",
          f"[1:v]scale={W}:{H}:flags=lanczos,fps={FPS},setsar=1[b0]"]
    last = "b0"
    for i, (a, b, _) in enumerate(CAPTIONS):
        inputs += ["-loop", "1", "-t", str(body), "-i", os.path.join(TMP, f"cap{i}.png")]
        a, b = a - START, b - START
        fc.append(f"[{4 + i}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.25:alpha=1,"
                  f"fade=t=out:st={b - 0.25:.2f}:d=0.25:alpha=1[c{i}]")
        fc.append(f"[{last}][c{i}]overlay=0:{H - 160 - 8}:enable='between(t,{a:.2f},{b:.2f})'[b{i + 1}]")
        last = f"b{i + 1}"
    fc += [f"[{last}]format=yuv420p,settb=AVTB[b]",
           f"[t][b]xfade=transition=fade:duration={XF}:offset={TITLE - XF}[tb]",
           f"[tb][e]xfade=transition=fade:duration={XF}:offset={TITLE + body - 2 * XF}[v]",
           f"[3:a]aformat=channel_layouts=stereo,loudnorm=I=-18:TP=-2:LRA=11,afade=t=in:d=0.4,"
           f"afade=t=out:st={body - 1.0}:d=1.0,adelay={int((TITLE - XF) * 1000)}:all=1,apad=whole_dur={total:.2f}[apps]"]
    if voice:
        n0 = 4 + len(CAPTIONS)
        for i, (path, t) in enumerate(voice):
            inputs += ["-i", path]
            fc.append(f"[{n0 + i}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={int(t * 1000)}:all=1[n{i}]")
        fc += ["".join(f"[n{i}]" for i in range(len(voice)))
               + f"amix=inputs={len(voice)}:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=7:linear=false,"
                 f"apad=whole_dur={total:.2f},asplit[say][key]",
               # the apps dip under the voice and come back between lines
               "[apps][key]sidechaincompress=threshold=0.015:ratio=10:attack=60:release=450[under]",
               "[under][say]amix=inputs=2:normalize=0,alimiter=limit=0.89[a]"]
    else:
        fc.append("[apps]anull[a]")
    final = os.path.join(OUT, "AudioSeam-demo.mp4")
    run(*inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", final)

    # README GIF: the first pause and resume, silent, with its captions.
    g0, g1 = ev["video_play"] + shift - 1.4, ev["video_stop"] + shift + 3.6
    gif = os.path.join(OUT, "AudioSeam-demo.gif")
    run("-ss", f"{g0:.2f}", "-t", f"{g1 - g0:.2f}", "-i", final, "-filter_complex",
        "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
        "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", gif)
    for p in (final, gif):
        print(os.path.basename(p), f"{os.path.getsize(p) / 1e6:.1f} MB")
    print(f"length {total:.1f}s")
    for path, t in voice:
        print(f"  voice {os.path.basename(path)} {t:5.1f}-{t + length(path):5.1f}")
    for (path, t), (a, b, text) in zip(voice[1:], CAPTIONS):
        print(f"  {a + shift:5.1f}-{b + shift:5.1f}  voice at {t:5.1f}  {text}")


if __name__ == "__main__":
    main()
