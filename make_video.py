#!/usr/bin/env python3
"""Build Astral Age Sprint: One Minute of Star Magic.

Makes the pilot video end to end from original material only:
  - 8 stills (shots/shot-1.webp .. shot-8.webp), AI-generated from text
    prompts written for this entry (original hooded-traveller character,
    no borrowed art, music, logos or characters). Each still becomes one
    7.5 s shot with a slow Ken Burns zoom; shots crossfade 0.6 s.
  - Original synth-pad audio, synthesised here with numpy (no samples,
    no borrowed music): detuned chord pads + a seeded pentatonic sparkle.
  - The 8-still sheet keyframes.jpg, made with the exact ffmpeg/ffprobe/
    awk commands the competition rules prescribe.

Outputs (in this directory):
  video.mp4    1080x1920 vertical, H.264 + AAC, 55.8 s
  keyframes.jpg  1004x886 sheet of the 8 stills, time order, 4x2

Requires: ffmpeg, ffprobe, awk, python3 + numpy. Deterministic: the
audio uses a fixed seed; the video encode uses fixed parameters.
Run:  python3 make_video.py
"""

import math
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = [os.path.join(HERE, "shots", "shot-%d.webp" % i) for i in range(1, 9)]
SHOT_LEN = 7.5          # seconds per shot
FADE = 0.6              # crossfade seconds between shots
FPS = 30
WIDTH, HEIGHT = 1080, 1920
DURATION = len(SHOTS) * SHOT_LEN - (len(SHOTS) - 1) * FADE  # 55.8 s
SR = 48000
SEED = 7

# Chord pads, one per ~14 s: Cmaj7, Am7, Fmaj7, Gadd9 (Hz).
CHORDS = [
    [130.81, 164.81, 196.00, 246.94],
    [110.00, 130.81, 164.81, 196.00],
    [87.31, 110.00, 130.81, 164.81],
    [98.00, 123.47, 146.83, 220.00],
]
# Pentatonic sparkle notes (Hz).
SPARKLE = [523.25, 587.33, 659.25, 783.99, 880.00, 1046.50]


def run(cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def build_shot_clips(tmpdir):
    """One 7.5 s zoompan clip per still, alternating zoom in / out."""
    clips = []
    frames = int(SHOT_LEN * FPS)
    for i, shot in enumerate(SHOTS):
        clip = os.path.join(tmpdir, "shot-%d.mp4" % (i + 1))
        # Zoom in on odd shots, out on even ones; centred on the frame.
        if i % 2 == 0:
            zoom = "1+0.12*on/%d" % (frames - 1)
        else:
            zoom = "1.12-0.12*on/%d" % (frames - 1)
        vf = (
            "scale=1296:2304,"
            "zoompan=z='%s':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            ":d=%d:s=%dx%d:fps=%d" % (zoom, frames, WIDTH, HEIGHT, FPS)
        )
        run([
            "ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", shot,
            "-vf", vf, "-t", str(SHOT_LEN),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            "-preset", "medium", clip,
        ])
        clips.append(clip)
    return clips


def build_video(tmpdir, clips):
    """Crossfade the shot clips into one silent video, then add audio."""
    inputs = []
    for c in clips:
        inputs += ["-i", c]
    # xfade chain: offset_k = k * (SHOT_LEN - FADE)
    filt = ""
    prev = "0:v"
    for k in range(1, len(clips)):
        out = "x%d" % k
        off = k * (SHOT_LEN - FADE)
        filt += "[%s][%d:v]xfade=transition=fade:duration=%.1f:offset=%.1f[%s];" % (
            prev, k, FADE, off, out)
        prev = out
    filt = filt.rstrip(";")
    silent = os.path.join(tmpdir, "silent.mp4")
    run(["ffmpeg", "-v", "error", "-y"] + inputs +
        ["-filter_complex", filt, "-map", "[%s]" % prev,
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-preset", "medium", "-movflags", "+faststart", silent])
    audio = os.path.join(tmpdir, "pad.wav")
    synth_audio(audio)
    out = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-i", audio,
         "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
         "-metadata", "creation_time=2026-12-07T00:00:00Z",
         "-shortest", out])
    return out


def synth_audio(path):
    """Original synth-pad score: detuned chord pads + seeded sparkle."""
    rng = np.random.default_rng(SEED)
    n = int(DURATION * SR)
    t = np.arange(n) / SR
    # Chord envelope: raised-cosine crossfades of 2 s at each boundary.
    bounds = [i * DURATION / len(CHORDS) for i in range(len(CHORDS) + 1)]
    mix = np.zeros((len(CHORDS), n))
    for ci in range(len(CHORDS)):
        lo, hi = bounds[ci], bounds[ci + 1]
        w = np.ones(n)
        if ci > 0:
            m = (t >= lo - 1.0) & (t < lo + 1.0)
            w[m] = 0.5 - 0.5 * np.cos(np.pi * (t[m] - (lo - 1.0)) / 2.0)
            w[t < lo - 1.0] = 0.0
        if ci < len(CHORDS) - 1:
            m = (t >= hi - 1.0) & (t < hi + 1.0)
            w[m] = 0.5 + 0.5 * np.cos(np.pi * (t[m] - (hi - 1.0)) / 2.0)
            w[t >= hi + 1.0] = 0.0
        mix[ci] = w
    pad = np.zeros(n)
    for ci, chord in enumerate(CHORDS):
        for note in chord:
            # Two detuned sines + a quiet octave-up shimmer.
            for det in (0.9988, 1.0012):
                pad += mix[ci] * np.sin(2 * np.pi * note * det * t)
            pad += 0.25 * mix[ci] * np.sin(2 * np.pi * note * 2.0 * t)
        # Soft sub bass on the chord root.
        pad += 0.6 * mix[ci] * np.sin(2 * np.pi * chord[0] * 0.5 * t)
    pad *= 0.10
    # Slow tremolo breathing, 0.07 Hz.
    pad *= 1.0 + 0.15 * np.sin(2 * np.pi * 0.07 * t + 0.8)
    # Seeded pentatonic sparkle: one soft note every 0.9 s.
    spark = np.zeros(n)
    step = int(0.9 * SR)
    for start in range(0, n - step, step):
        note = SPARKLE[rng.integers(0, len(SPARKLE))]
        seg = np.arange(step) / SR
        env = np.exp(-seg / 0.6)
        spark[start:start + step] += 0.05 * env * np.sin(2 * np.pi * note * seg)
    # Stereo: pad slightly wider, sparkle alternating sides.
    left = pad * 0.98 + spark
    right = pad * 1.02 + spark * 0.9
    # Fades: 1.5 s in, 3 s out; normalise to peak 0.7.
    fi = int(1.5 * SR)
    fo = int(3.0 * SR)
    ramp_in = np.linspace(0, 1, fi)
    ramp_out = np.linspace(1, 0, fo)
    for ch in (left, right):
        ch[:fi] *= ramp_in
        ch[-fo:] *= ramp_out
    stereo = np.stack([left, right], axis=1)
    stereo *= 0.7 / np.max(np.abs(stereo))
    pcm = (stereo * 32767).astype(np.int16)
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("wrote %s (%.1f s)" % (path, DURATION))


def build_sheet():
    """The sheet, with exactly the commands the competition rules give."""
    video = os.path.join(HERE, "video.mp4")
    out = os.path.join(HERE, "keyframes.jpg")
    script = (
        'D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)\n'
        'for i in 0 1 2 3 4 5 6 7; do\n'
        '  T=$(awk -v i=$i -v d="$D" \'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }\')\n'
        '  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \\\n'
        '    -vf "scale=248:441:force_original_aspect_ratio=decrease,pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png\n'
        'done\n'
        'ffmpeg -v error -y -i still-%d.png -vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 keyframes.jpg\n'
    )
    print("+ sheet commands (exactly as the rules prescribe)")
    subprocess.run(["bash", "-c", script], cwd=HERE, check=True)
    for i in range(8):
        os.remove(os.path.join(HERE, "still-%d.png" % i))
    return out


def verify(video, sheet):
    """Check the built artefacts against the competition's own gates.

    Fails loudly (non-zero exit) instead of silently handing in a video
    the site would refuse: vertical 1080x1920 H.264 + AAC, 30-90 s,
    under 100 MiB; sheet exactly 1004x886 and under 1 MiB.
    """
    import json

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,codec_name,width,height",
         "-of", "json", video],
        check=True, capture_output=True, text=True).stdout)
    dur = float(probe["format"]["duration"])
    size = int(probe["format"]["size"])
    streams = {s["codec_type"]: s for s in probe["streams"]}
    assert streams["video"]["codec_name"] == "h264", "video codec is not h264"
    assert streams["video"]["width"] == WIDTH, "video is not 1080 wide"
    assert streams["video"]["height"] == HEIGHT, "video is not 1920 tall"
    assert "audio" in streams, "video has no audio track"
    assert 30.0 <= dur <= 90.0, "duration %.1f s outside 30-90 s" % dur
    assert size < 100 * 1024 * 1024, "video over 100 MiB"
    sp = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", sheet],
        check=True, capture_output=True, text=True).stdout)
    w, h = sp["streams"][0]["width"], sp["streams"][0]["height"]
    assert (w, h) == (1004, 886), "sheet is %dx%d, want 1004x886" % (w, h)
    assert os.path.getsize(sheet) < 1048576, "sheet over 1 MiB"
    print("verify: video %.1f s, %d bytes; sheet %dx%d, %d bytes — OK"
          % (dur, size, w, h, os.path.getsize(sheet)))


def main():
    for s in SHOTS:
        if not os.path.exists(s):
            sys.exit("missing still: %s" % s)
    tmpdir = os.path.join(HERE, ".build-tmp")
    os.makedirs(tmpdir, exist_ok=True)
    clips = build_shot_clips(tmpdir)
    video = build_video(tmpdir, clips)
    sheet = build_sheet()
    verify(video, sheet)
    print("video: %s" % video)
    print("sheet: %s" % sheet)


if __name__ == "__main__":
    main()
