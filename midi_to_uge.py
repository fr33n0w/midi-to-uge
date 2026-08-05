#!/usr/bin/env python3
"""
midi-to-uge - convert a Standard MIDI File to a hUGETracker .uge song (GB Studio).

Pure Python, zero dependencies. Emits hUGETracker format version 6 (the format
used by GB Studio's hUGEDriver music engine). Byte layout ported from GB Studio's
own uge serializer, so the output loads in GB Studio / hUGETracker.

The Game Boy has 4 mono channels:  Pulse1  Pulse2  Wave  Noise.
So each MIDI channel is mapped to one GB channel and made monophonic
(when several notes overlap on a row, the highest pitch wins).

Usage:
    python midi_to_uge.py song.mid
    python midi_to_uge.py song.mid -o out.uge --rows-per-beat 4 --transpose 0
    python midi_to_uge.py song.mid --map 0,1,2,9      # duty1,duty2,wave,noise = MIDI channels

Default mapping (auto): MIDI channel 10 (index 9) -> Noise (drums);
the other channels with notes, in order -> Pulse1, Pulse2, Wave.

License: CC BY-NC 4.0 - free, non-commercial, credit the author (see LICENSE).
         https://github.com/<you>/midi-to-uge
"""

import struct, math, os, sys, argparse

# --------------------------------------------------------------------------- #
#  MIDI reader (SMF format 0/1, metrical division)                            #
# --------------------------------------------------------------------------- #
def _varlen(data, pos):
    v = 0
    while True:
        b = data[pos]; pos += 1
        v = (v << 7) | (b & 0x7F)
        if not (b & 0x80):
            return v, pos

def read_midi(path):
    data = open(path, "rb").read()
    if data[:4] != b"MThd":
        raise ValueError("not a Standard MIDI File (missing MThd)")
    hlen = int.from_bytes(data[4:8], "big")
    fmt, ntrk, div = struct.unpack(">HHH", data[8:14])
    if div & 0x8000:
        raise ValueError("SMPTE time division not supported (need ticks-per-quarter)")
    pos = 8 + hlen
    tempo = 500000                      # default 120 BPM
    notes = []                          # (abs_tick, channel, note) for note-ons
    for _ in range(ntrk):
        if data[pos:pos + 4] != b"MTrk":
            break
        tlen = int.from_bytes(data[pos + 4:pos + 8], "big")
        pos += 8; end = pos + tlen
        abst = 0; status = 0
        while pos < end:
            dt, pos = _varlen(data, pos); abst += dt
            b = data[pos]
            if b & 0x80:
                status = b; pos += 1
            ev = status & 0xF0; ch = status & 0x0F
            if ev in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                d1 = data[pos]; d2 = data[pos + 1]; pos += 2
                if ev == 0x90 and d2 > 0:
                    notes.append((abst, ch, d1))
            elif ev in (0xC0, 0xD0):
                pos += 1
            elif status == 0xFF:
                meta = data[pos]; pos += 1
                ml, pos = _varlen(data, pos)
                if meta == 0x51 and ml == 3:
                    tempo = int.from_bytes(data[pos:pos + 3], "big")
                pos += ml
            elif status in (0xF0, 0xF7):
                sl, pos = _varlen(data, pos); pos += sl
            else:
                pos += 1
        pos = end
    bpm = round(60000000 / tempo)
    return div, bpm, notes

# --------------------------------------------------------------------------- #
#  .uge writer (hUGETracker v6) - byte layout from GB Studio's saveUGESong     #
# --------------------------------------------------------------------------- #
def _u8(v):  return struct.pack("<B", int(v) & 0xFF)
def _i8(v):  return struct.pack("<b", max(-128, min(127, int(v))))
def _u32(v): return struct.pack("<I", int(v) & 0xFFFFFFFF)
def _sstr(s):
    b = s.encode("ascii", "ignore")[:255]
    return bytes([len(b)]) + b + b"\x00" * (255 - len(b))      # 1 + 255 bytes

def _subpattern():
    out = _i8(0)                                               # subpatternEnabled = false
    for _ in range(64):
        out += _u32(90) + _u32(0) + _u32(0) + _u32(0) + _u8(0)
    return out
def _duty(name="", vol=15, sweep=0, duty=2, length=None):
    return (_u32(0) + _sstr(name)
            + _u32(64 - length if length is not None else 0) + _u8(0 if length is None else 1)
            + _u8(vol) + _u32(1 if sweep < 0 else 0) + _u8((8 - abs(sweep)) if sweep else 0)
            + _u32(0) + _u32(0) + _u32(0)
            + _u8(duty) + _u32(0) + _u32(0) + _u32(0) + _subpattern())
def _wave(name="", volume=1, waveIndex=0, length=None):
    return (_u32(1) + _sstr(name)
            + _u32(256 - length if length is not None else 0) + _u8(0 if length is None else 1)
            + _u8(0) + _u32(0) + _u8(0) + _u32(0) + _u32(0) + _u32(0) + _u8(0)
            + _u32(volume) + _u32(waveIndex) + _u32(0) + _subpattern())
def _noise(name="", vol=15, sweep=0, bit7=False, length=None):
    return (_u32(2) + _sstr(name)
            + _u32(64 - length if length is not None else 0) + _u8(0 if length is None else 1)
            + _u8(vol) + _u32(1 if sweep < 0 else 0) + _u8((8 - abs(sweep)) if sweep else 0)
            + _u32(0) + _u32(0) + _u32(0) + _u8(0) + _u32(0) + _u32(0)
            + _u32(1 if bit7 else 0) + _subpattern())

_SINE = [max(0, min(15, round(7.5 + 7.4 * math.sin(2 * math.pi * i / 32)))) for i in range(32)]

def write_uge(path, name, ticks_per_row, patterns, sequence):
    duty  = [_duty("ch1", 15, 0, 2), _duty("ch2", 12, -1, 1)] + [_duty() for _ in range(13)]
    wave  = [_wave("bass", 1, 0)] + [_wave() for _ in range(14)]
    noise = [_noise("kick", 15, -4, False), _noise("snare", 15, -2, False),
             _noise("hat", 9, -5, True)] + [_noise() for _ in range(12)]
    d = bytearray()
    d += _u32(6)
    d += _sstr(name[:31]) + _sstr("midi-to-uge") + _sstr("")
    for x in duty:  d += x
    for x in wave:  d += x
    for x in noise: d += x
    for n in range(16):
        w = _SINE if n == 0 else [0] * 32
        d += bytes((w[m] & 0x0F) for m in range(32))
    d += _u32(ticks_per_row)
    d += _i8(0) + _u32(0)                                       # timerEnabled, timerDivider
    d += _u32(len(patterns))
    for pk, pat in enumerate(patterns):
        d += _u32(pk)
        for m in range(64):
            note, ins = pat[m]
            d += _u32(90 if note is None else note)
            d += _u32(0 if ins is None else ins + 1)
            d += _u32(0) + _u32(0) + _u8(0)
    for track in range(4):
        d += _u32(len(sequence) + 1)
        for seq in sequence:
            d += _u32(seq[track])
        d += _u32(0)
    for _ in range(16):
        d += _u32(0)
    open(path, "wb").write(d)
    return len(d)

# --------------------------------------------------------------------------- #
#  round-trip self-check (parses like GB Studio's v6 loader)                    #
# --------------------------------------------------------------------------- #
def verify(path):
    b = open(path, "rb").read(); off = [0]
    def _r32():
        v = struct.unpack_from("<I", b, off[0])[0]; off[0] += 4; return v
    def _r8():
        v = b[off[0]]; off[0] += 1; return v
    def _txt():
        off[0] += 256
    assert _r32() == 6, "version != 6"
    _txt(); _txt(); _txt()
    for _ in range(45):
        _r32(); _txt(); _r32(); _r8(); _r8(); _r32(); _r8(); _r32(); _r32(); _r32(); _r8()
        _r32(); _r32(); _r32(); _r8()
        for _ in range(64):
            _r32(); _r32(); _r32(); _r32(); _r8()
    off[0] += 16 * 32
    _r32(); _r8(); _r32()
    pc = _r32()
    for _ in range(pc):
        _r32()
        for _ in range(64):
            _r32(); _r32(); _r32(); _r32(); _r8()
    sl = 0
    for _ in range(4):
        cnt = _r32()
        for _ in range(cnt - 1):
            _r32()
        _r32(); sl = cnt - 1
    for _ in range(16):
        _r32()
    assert off[0] == len(b), f"trailing/short bytes: {off[0]} != {len(b)}"
    return pc, sl

# --------------------------------------------------------------------------- #
#  conversion                                                                 #
# --------------------------------------------------------------------------- #
def gm_drum(note):
    """General-MIDI drum note -> (noise pitch, noise instrument index)."""
    if note in (35, 36):                                  return (24, 0)   # kick
    if note in (37, 38, 40):                              return (30, 1)   # snare/rim
    if note in (42, 44, 46, 54, 69, 70, 82):              return (48, 2)   # hats/shaker
    if note in (49, 51, 52, 55, 57, 59):                  return (52, 2)   # cymbals
    if note in (41, 43, 45, 47, 48, 50):                  return (36, 1)   # toms
    return (30, 1)

def convert(midi_path, out_path, rows_per_beat=4, transpose=0, anchor=None, mapping=None, name=None):
    div, bpm, notes = read_midi(midi_path)
    if not notes:
        raise ValueError("no note-on events found in the MIDI")

    # rows: 1 beat (quarter) = rows_per_beat rows
    def to_row(tick): return int(round(tick / div * rows_per_beat))

    channels = {}                                         # midi ch -> list[(row, note)]
    for tick, ch, note in notes:
        channels.setdefault(ch, []).append((to_row(tick), note))

    # channel -> GB voice mapping [pulse1, pulse2, wave, noise]
    if mapping:
        gb = mapping
    else:
        gb = [None, None, None, 9 if 9 in channels else None]
        melodic = [c for c in sorted(channels) if c != 9]
        for i, c in enumerate(melodic[:3]):
            gb[i] = c

    # auto anchor so the lowest melodic note maps to uge note 0
    if anchor is None:
        mel_notes = [n for c in (gb[0], gb[1], gb[2]) if c is not None
                     for _, n in channels.get(c, [])]
        anchor = min(mel_notes) if mel_notes else 36
    def uge_note(n): return max(0, min(71, n - anchor + transpose))

    # build per-GB-channel row -> (uge_note, instrument)
    ch_cells = [dict(), dict(), dict(), dict()]
    max_row = 0
    for voice in range(4):
        c = gb[voice]
        if c is None:
            continue
        for row, note in channels[c]:
            max_row = max(max_row, row)
            if voice == 3:                                # noise / drums
                pitch, ins = gm_drum(note)
                prev = ch_cells[3].get(row)
                if prev is None or ins < prev[1]:         # priority: kick < snare < hat
                    ch_cells[3][row] = (pitch, ins)
            else:
                cur = ch_cells[voice].get(row)
                if cur is None or note > cur[2]:          # keep highest pitch (mono)
                    inst = voice if voice < 2 else 0      # duty1->0, duty2->1, wave->0
                    ch_cells[voice][row] = (uge_note(note), inst, note)

    # strip the helper "orig note" from melodic cells
    for voice in range(3):
        ch_cells[voice] = {r: (v[0], v[1]) for r, v in ch_cells[voice].items()}

    # assemble 64-row patterns + sequence
    blocks = max(1, math.ceil((max_row + 1) / 64))
    patterns, sequence = [], []
    for b in range(blocks):
        seq = []
        for voice in range(4):
            pat = [(ch_cells[voice].get(b * 64 + r) or (None, None)) for r in range(64)]
            seq.append(len(patterns)); patterns.append(pat)
        sequence.append(seq)

    ticks_per_row = max(1, min(31, round(3582 / (bpm * rows_per_beat))))
    if name is None:
        name = os.path.splitext(os.path.basename(midi_path))[0]
    size = write_uge(out_path, name, ticks_per_row, patterns, sequence)
    return dict(bpm=bpm, div=div, anchor=anchor, ticks_per_row=ticks_per_row,
                blocks=blocks, patterns=len(patterns), size=size,
                mapping={"pulse1": gb[0], "pulse2": gb[1], "wave": gb[2], "noise": gb[3]})

# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Convert a MIDI file to a hUGETracker .uge (GB Studio).")
    ap.add_argument("midi", help="input .mid file")
    ap.add_argument("-o", "--out", help="output .uge (default: same name)")
    ap.add_argument("--rows-per-beat", type=int, default=4, help="tracker rows per quarter note (default 4 = 16th)")
    ap.add_argument("--transpose", type=int, default=0, help="semitones to shift all melodic notes")
    ap.add_argument("--anchor", type=int, default=None, help="MIDI note mapped to uge note 0 (default: auto = lowest note)")
    ap.add_argument("--map", default=None, help="MIDI channels for pulse1,pulse2,wave,noise e.g. 0,1,2,9 (-1 = none)")
    ap.add_argument("--name", default=None, help="song name stored in the .uge")
    args = ap.parse_args()

    out = args.out or (os.path.splitext(args.midi)[0] + ".uge")
    mapping = None
    if args.map:
        mapping = [None if x.strip() in ("", "-1") else int(x) for x in args.map.split(",")]
        if len(mapping) != 4:
            ap.error("--map needs exactly 4 comma-separated values (pulse1,pulse2,wave,noise)")

    info = convert(args.midi, out, args.rows_per_beat, args.transpose, args.anchor, mapping, args.name)
    verify(out)
    print(f"OK  {args.midi} -> {out}")
    print(f"    {info['bpm']} BPM, ticks/row {info['ticks_per_row']}, {info['patterns']} patterns, {info['size']} bytes")
    print(f"    channel map (pulse1,pulse2,wave,noise): {info['mapping']}")
    print(f"    note anchor (MIDI {info['anchor']} = uge note 0). Verified round-trip OK.")

if __name__ == "__main__":
    main()
