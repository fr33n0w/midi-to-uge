# midi-to-uge

Convert a **Standard MIDI File** into a **hUGETracker `.uge`** song for
[GB Studio](https://www.gbstudio.dev/) (the hUGEDriver music engine).

- **Pure Python, zero dependencies** - runs anywhere Python 3 runs (Windows, Linux, macOS).
- Emits hUGETracker **format version 6** - byte layout ported from GB Studio's own
  `.uge` serializer, so the output loads in GB Studio and hUGETracker.
- Built-in **round-trip self-check**: after writing, the file is re-parsed exactly
  like GB Studio's v6 loader to catch structural errors.

## Quick start

```bash
# 1. get the tool
git clone https://github.com/fr33n0w/midi-to-uge
cd midi-to-uge

# 2. convert a MIDI (try the example)
python midi_to_uge.py examples/stage1.mid
#   -> writes examples/stage1.uge

# 3. open the .uge in hUGETracker, or drop it in GB Studio's assets/music/
```

That's it - no install, no pip.

## Installation

Just **Python 3.7+**. There are **no dependencies** (only the standard library),
so there is **no `requirements.txt` to install**.

- **Windows:** install Python from [python.org](https://python.org) (tick "Add Python to PATH"),
  then run `python midi_to_uge.py song.mid`.
- **Linux / macOS:** Python 3 is usually already there. Run `python3 midi_to_uge.py song.mid`.

You can also just download the single file `midi_to_uge.py` and run it - nothing else is needed.

## Why

GB Studio uses `.uge` for music, and hUGETracker doesn't import MIDI. This tool
bridges the gap: compose (or generate) a MIDI, convert it, then open the `.uge` in
hUGETracker / GB Studio to pick instruments and refine.

## The Game Boy has 4 mono channels

```
Pulse1   Pulse2   Wave   Noise
```

So each MIDI channel is mapped to one GB channel and made **monophonic** (when
notes overlap on the same row, the highest pitch wins). Drums (MIDI channel 10)
go to the **Noise** channel using a small General-MIDI drum map (kick / snare / hats).

## Usage

```bash
python midi_to_uge.py song.mid
python midi_to_uge.py song.mid -o out.uge
python midi_to_uge.py song.mid --rows-per-beat 4 --transpose -12
python midi_to_uge.py song.mid --map 0,1,2,9        # pulse1,pulse2,wave,noise = MIDI channels
```
(on Linux/macOS use `python3` if `python` points to Python 2)

### Options

| Option | Default | Meaning |
|---|---|---|
| `-o, --out` | `<song>.uge` | output file |
| `--rows-per-beat` | `4` | tracker rows per quarter note (4 = sixteenth resolution) |
| `--transpose` | `0` | shift all melodic notes by N semitones |
| `--anchor` | auto | MIDI note that maps to uge note 0 (auto = lowest note in the song) |
| `--map` | auto | MIDI channels for `pulse1,pulse2,wave,noise` (e.g. `0,1,2,9`; `-1` = none) |
| `--name` | filename | song name stored in the `.uge` |

### Default channel mapping (auto)

- MIDI channel **10** (index 9) → **Noise** (drums)
- the other channels with notes, in order → **Pulse1, Pulse2, Wave**

Tip for best results: arrange your MIDI as **4 monophonic tracks** - lead, harmony,
bass, drums (drums on channel 10). That's a clean 1:1 with the Game Boy channels.

## Example

[`examples/stage1.mid`](examples/stage1.mid) and its converted
[`examples/stage1.uge`](examples/stage1.uge). Regenerate it with:

```bash
python midi_to_uge.py examples/stage1.mid -o examples/stage1.uge
```

## After converting

Open the `.uge` in **hUGETracker** (or import into GB Studio, `assets/music/`) to:
- choose/tune the instruments (the converter writes generic duty/wave/noise instruments),
- fix octaves (`--transpose` or `--anchor` if it's too high/low),
- add effects, refine drums.

## Limitations

- GB channels are monophonic - chords are reduced to the highest note per row.
- Tempo is taken from the first `set_tempo` event; per-song tempo changes aren't followed.
- Note length isn't tracked: a note plays until the next note on that channel
  (classic tracker behaviour). Rests keep the previous note sustaining.
- Instruments are basic placeholders - tune them in hUGETracker.

## License

**CC BY-NC 4.0** - free to use, share and modify, **non-commercial**, and you must
**credit the author**. No selling. See [LICENSE](LICENSE). For commercial use, ask the author.

---

*Format reference: GB Studio's `src/shared/lib/uge/ugeHelper.ts` (`saveUGESong`).*
