"""Ses araçları (MCP): efekt ve müzik tasarımı. Claude sesi duyamaz; her sonuçla ölçüm raporu ve dalga/spektrogram görüntüsü
alır, kullanıcı da Movix penceresinde dinleyip 👍/✏ notu bırakır (get_feedback)."""
from __future__ import annotations

import base64
import io
import json

from PIL import Image

from . import audio
from .audio import music, qa, solfege, synth

SOUND_GUIDE = (
    "MOVIX SOUND: game sound effects and music, synthesised on this computer (no samples, no internet, no AI model). "
    "Output: 16-bit 44.1 kHz WAV + the recipe JSON + a review image, in Documents/Movix/Sounds (sfx/<category>/ and music/).\n\n"
    "YOU CANNOT HEAR THE RESULT. Judge it by the quality report (HATA = error, UYARI = warning, NOT = note; measured duration, "
    "peak, loudness, attack, brightness and pitch direction) and by LOOKING at the review image: top = waveform (loudness over time), "
    "bottom = spectrogram with a log frequency axis (bright lines = pitches; a falling line = falling pitch; noise = a wide cloud). "
    "The user listens in the Movix window (Sounds page) and leaves 👍 / ✏ notes: read them with get_feedback and redo the sound.\n\n"
    "SOUND EFFECTS (create_sound). Easiest: give only 'category' (+ 'seed' for another take) and Movix writes a good base recipe; "
    "then change its numbers and call again with the same name and the edited 'recipe'. Categories: " + ", ".join(synth.CATEGORIES) + ".\n"
    "Recipe: {\"name\", \"category\", \"layers\": [layer, ... up to 6], \"drive\": 1-10 (saturation, punch), \"bitcrush\": 2-16 bits, "
    "\"downsample\": 1-16, \"echo\": {\"delay\", \"feedback\", \"mix\"}, \"reverb\": {\"time\": 0.2-3 s, \"mix\": 0-1} (room: "
    "small 0.3 for shots/hits, 1-1.5 for explosions/magic), \"volume\": 0-1}.\n"
    "Layer: {\"wave\": square|pulse|saw|triangle|sine|noise, \"freq\": Hz, \"freq_end\": Hz (slide), \"slide\": exp|linear, "
    "\"duty\": 0.05-0.5 (pulse, thin = nasal), \"duty_end\", \"env\": {\"attack\", \"hold\", \"decay\", \"sustain\" (level 0-1), "
    "\"sustain_time\", \"release\"} in seconds, \"vibrato\": {\"rate\": Hz, \"depth\": 0.05 = 5%}, \"jumps\": [[time, ratio], ...] "
    "(sudden pitch steps: coin = [[0.07, 1.335]]), \"repeat\": seconds (restart the slide: power-up trill), \"lowpass\": Hz, "
    "\"lowpass_end\", \"highpass\": Hz, \"volume\", \"start\": seconds}.\n"
    "Noise: 'freq' sets its grain: high (4000+) = hiss/crack, low (100-600) = rumble; slide it down for explosions. "
    "Recipes for the feel: impact = attack 0, short hold, drive 2-3; laser = saw/square sliding down + fast vibrato + echo; "
    "explosion = noise 600->50 Hz with lowpass 3000->300 + sine thump 100->40 Hz, drive 2; pickup/coin = rising jumps; "
    "hurt = falling square with fast vibrato; magic/heal = triangle + sine shimmer, slow attack, echo; UI = very short (< 0.1 s), "
    "quiet, no long tails. Sounds played often (shots, steps, UI) must be short and not shrill: keep brightness under ~5000 Hz.\n"
    "make_sound_variants: 2-6 slightly different takes of a saved sound (games play a random one so repeats don't tire the ear).\n\n"
    "MUSIC (create_music). Easiest: give 'mood' and optionally bpm/key/bars/seed; Movix composes a full song with the melody "
    "written out as notes. Two families: REAL INSTRUMENTS (orchestra, piano, guitars; use these by default unless the user wants "
    "retro/chiptune): " + ", ".join(music.STYLES["real"]) + ". RETRO chiptune: " + ", ".join(music.STYLES["retro"]) + ". "
    "Then edit the returned 'song' JSON (notes, chords, instruments, patterns, bpm) and call again with the same name and 'song'. "
    "Everything loops seamlessly except the jingles (victory*, game_over*).\n"
    "Song: {\"name\", \"bpm\" 40-220, \"key\" (C, F#, Bb ...), \"scale\": " + "|".join(music.SCALES) + ", \"time\": 4|3, "
    "\"loop\": true|false, \"sections\": {\"A\": {\"bars\": 1-16, \"chords\": [\"i\", \"VI\", \"III\", \"VII\"]}, ...}, "
    "\"order\": [\"A\", \"A\", \"B\", \"A\"], \"tracks\": [track, ... up to 8], \"reverb_time\": 0.3-4 s (room size: 1 = room, "
    "2-3 = hall/cathedral)}.\n"
    "Chords are Roman numerals in the key: upper case = major, lower case = minor, prefix b/# shifts a semitone (bVII), suffix 7, "
    "dim, sus2, sus4. Give bars x 2 chords to change chord every half bar.\n"
    "Track: {\"name\", \"instrument\", \"volume\" 0-1, \"pan\" -1..1, \"octave\" 1-7, \"echo\": bool, \"reverb\": 0-1 (send to "
    "the room; default per instrument), \"width\": 0-1 (stereo spread), \"only\": [sections] (play only there: build-ups), "
    "and EITHER \"notes\": "
    "{section: \"E5:1 D5:0.5 C5:0.5 R:1 | ...\"} (note+octave:beats, R = rest, '|' between bars only for reading; every section's "
    "notes must add up to bars x time beats) OR \"pattern\"}.\n"
    "Real instruments (physical/spectral models, no samples): " + ", ".join(music.REAL) + ". Retro instruments: "
    + ", ".join(music.INSTRUMENTS) + ". Plus drums. Patterns: bass " + ", ".join(music.BASS_PATTERNS) + "; arpeggio "
    + ", ".join(music.ARP_PATTERNS) + "; chords " + ", ".join(music.CHORD_PATTERNS) + "; guitar " + ", ".join(music.GUITAR_PATTERNS)
    + " (strum_* = strummed chords with down/up strokes, power_* = rock power chords); piano " + ", ".join(music.KEYS_PATTERNS)
    + "; orchestra " + ", ".join(music.ORCH_PATTERNS) + "; drums " + ", ".join(music.DRUM_PATTERNS)
    + " (epic/epic_battle/taiko = taiko + timpani, fanfare = timpani roll).\n"
    "Orchestration tips: melody on horns/violin/trumpet/flute_real/piano; harmony a third below on violins in the B section; "
    "cellos ostinato_8ths or strings_staccato ostinato_16ths drive the rhythm; contrabasses root_whole/root_8ths; choir or choir_oo "
    "sustain for size; low_brass octaves for weight in the climax; leave some parts out of the A section so the song can grow "
    "(\"only\": [\"B\"]). Guitar band: guitar_steel strum_8ths + bass_guitar root_fifth + harp/guitar_nylon fingerpick; rock: "
    "guitar_electric power_8ths + bass_guitar root_8ths + drums battle/rock, lead guitar_electric. Real-instrument songs take "
    "~5-15 s to render.\n"
    "Good game music: a short memorable motif repeated with small changes, melody mostly stepwise inside about 1.5 octaves, "
    "phrases of 4 bars ending on a chord tone (the last on the tonic), bass on chord roots, menu 80-110 bpm, battle 140-170 bpm. "
    "The report checks loudness, the loop seam, notes outside the scale, melody range and note totals per section.\n\n"
    "SOLFEGE (make_solfege): turns a melody into Do Re Mi (Turkish/Latin names: Do Re Mi Fa Sol La Si, # sharp, b flat; "
    "Do' = one octave above middle Do, Do, = one below), a sheet-music image (treble staff, names under the notes) and, with "
    "play=true, a listenable piano (or any instrument) recording on the Sounds page. Give ONE source: 'song' = a built-in "
    "public-domain melody (" + ", ".join(solfege.LIBRARY) + "), 'notes' = Movix note text (E4:1 D4:0.5 R:1), 'solfege' = "
    "Do Re Mi text with optional :beats ('Mi:1 Re:0.5 Sus:1'), 'sound' = a saved Movix song (its melody track, exact) or "
    "'wav' = path to a WAV file with ONE melody line (whistle, voice, flute, a single instrument): pitch tracking + note "
    "segmentation estimate the notes, tempo and key; full band mixes with drums and chords are not reliable. Give bpm if "
    "known for cleaner rhythm. Well-known songs: write them yourself only if they are public domain (folk songs, classical, "
    "traditional, old children's songs); for modern copyrighted songs do not write out the melody: suggest the user give "
    "their own recording (wav) or notes instead. Always check the returned notes for plausibility (a note far outside the "
    "range of its neighbours is usually an octave error) and fix with 'notes'."
)

TOOLS = [
    {"name": "sound_guide", "description": "Read before making sounds or music: recipe formats, categories, moods, instruments "
                                           "and how to judge a sound you cannot hear.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "create_sound",
     "description": "Creates a game sound effect (WAV). Give 'category' alone for a good base recipe, or 'recipe' (see sound_guide) to "
                    "design it. Returns the quality report, the recipe and a review image (waveform + spectrogram). Fix every "
                    "HATA/UYARI and call again with the same name.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "e.g. 'pistol shot', 'player hurt'"},
         "category": {"type": "string", "enum": list(synth.CATEGORIES)},
         "recipe": {"type": "object", "description": "full recipe (see sound_guide); omit to generate from category"},
         "seed": {"type": "integer", "description": "another take of the generated recipe"}},
         "required": ["name"]}},
    {"name": "make_sound_variants",
     "description": "Saves 2-6 slightly different takes of a saved sound as '<name> v2', '<name> v3' ... (pitch, length and tone "
                    "shift by 'amount'). Games pick one at random so a repeated sound doesn't tire the ear.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string"}, "count": {"type": "integer", "minimum": 1, "maximum": 6},
         "amount": {"type": "number", "description": "0.03-0.4, default 0.12"}}, "required": ["name"]}},
    {"name": "create_music",
     "description": "Composes and renders game music (stereo WAV, seamless loop unless it's a jingle). Give 'mood' for a full "
                    "composition, or 'song' (see sound_guide) to write/edit it. Returns the report, the song JSON (melody as "
                    "notes, editable) and a review image with section marks.",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "e.g. 'main menu', 'forest battle'"},
         "mood": {"type": "string", "enum": list(music.MOODS)},
         "song": {"type": "object"}, "seed": {"type": "integer"}, "bpm": {"type": "number"},
         "key": {"type": "string"}, "bars": {"type": "integer", "minimum": 2, "maximum": 16}},
         "required": ["name"]}},
    {"name": "make_solfege",
     "description": "Melody -> solfege (Do Re Mi) text + sheet-music image, and optionally a playable recording. Sources: a "
                    "built-in public-domain song, note text, Do-Re-Mi text, a saved Movix song or a monophonic WAV file "
                    "(transcribed). Call with no source to list the built-in songs. See sound_guide (SOLFEGE).",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "save name, e.g. 'ode to joy'"},
         "song": {"type": "string", "enum": list(solfege.LIBRARY)}, "notes": {"type": "string"},
         "solfege": {"type": "string"}, "sound": {"type": "string", "description": "saved Movix song name"},
         "wav": {"type": "string", "description": "path to a WAV file (one melody line)"},
         "key": {"type": "string"}, "scale": {"type": "string", "enum": ["major", "minor"]}, "bpm": {"type": "number"},
         "time": {"type": "integer", "enum": [3, 4]}, "instrument": {"type": "string", "description": "default piano"},
         "play": {"type": "boolean", "description": "also render a listenable recording (default true)"}}}},
    {"name": "check_sound", "description": "Re-runs the quality check on a saved sound or song and returns its report and review image.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "list_sounds", "description": "Lists saved sound effects and songs (name, category/mood, length, file).",
     "inputSchema": {"type": "object", "properties": {}}},
]
NAMES = {t["name"] for t in TOOLS}


def _text(s: str, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": error}


def _png(img: Image.Image) -> dict:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return {"type": "image", "data": base64.b64encode(buf.getvalue()).decode("ascii"), "mimeType": "image/png"}


def _out(res: dict, extra: str = "") -> dict:
    body = res["report"] + "\nFile: %s" % res["wav"]
    if res["kind"] == "music":
        info = res["info"]
        body += "\nLength %.1f s, %d bars, %d notes, loop: %s. Sections: %s" % (
            info["duration"], info["bars"], info["notes"], "yes" if info["loop"] else "no (jingle)",
            ", ".join("%s@%.1fs" % s for s in info["sections"]))
        body += "\nSong: " + json.dumps(res["song"], ensure_ascii=False)
    else:
        body += "\nRecipe: " + json.dumps(res["recipe"], ensure_ascii=False)
    if extra:
        body += "\n" + extra
    return {"content": [{"type": "text", "text": body}, _png(res["image"])], "isError": False}


def call(app, name: str, a: dict) -> dict:
    if name == "sound_guide":
        return _text(SOUND_GUIDE)
    if name == "list_sounds":
        items = audio.list_sounds()
        if not items:
            return _text("No sounds yet.")
        return _text("\n".join("- %s | %s | %s | %.2f s | %s" % (e["name"], e["kind"], e["category"], e["duration"] or 0, e["wav"].name)
                               for e in items[:120]))
    if name == "create_sound":
        nm = str(a.get("name") or "").strip()
        if not nm:
            return _text("Give 'name'.", True)
        recipe = a.get("recipe") if isinstance(a.get("recipe"), dict) else None
        cat = a.get("category")
        if recipe is None and cat not in synth.CATEGORIES:
            return _text("Give 'category' (%s) or a 'recipe' (see sound_guide)." % ", ".join(synth.CATEGORIES), True)
        if recipe is not None and cat:
            recipe = dict(recipe, category=cat)
        try:
            res = audio.make_sfx(recipe, cat, int(a.get("seed") or 0), nm)
        except ValueError as e:
            return _text("Recipe error: %s" % e, True)
        app._log("MCP: create_sound %s" % res["name"])
        return _out(res)
    if name == "make_sound_variants":
        e = audio.find(str(a.get("name") or ""))
        if e is None or e["kind"] != "sfx":
            return _text("No saved sound effect named %r (see list_sounds)." % a.get("name"), True)
        base = audio.load(e)["data"]
        count = max(1, min(6, int(a.get("count") or 3)))
        amount = max(0.03, min(0.4, float(a.get("amount") or 0.12)))
        lines, imgs = [], []
        for k in range(count):
            rec = synth.mutate(base["recipe"], amount, seed=k + 2)
            res = audio.make_sfx(rec, None, base.get("seed", 0) + k + 1, "%s v%d" % (base["recipe"]["name"], k + 2))
            bad = [i for i in res["issues"] if i[0] != qa.NOTE]
            lines.append("- %s: %s%s" % (res["name"], qa.metrics_text(res["metrics"]),
                                          ("  [" + "; ".join("%s %s" % (i[0], i[2]) for i in bad) + "]") if bad else ""))
            imgs.append(qa.waveform(res["samples"], 720, 70))
        sheet = Image.new("RGB", (720, 74 * len(imgs)), qa.BG)
        for i, im in enumerate(imgs):
            sheet.paste(im, (0, i * 74))
        app._log("MCP: make_sound_variants %s x%d" % (base["recipe"]["name"], count))
        return {"content": [{"type": "text", "text": "Saved %d variant(s) in %s:\n%s" % (count, e["wav"].parent, "\n".join(lines))},
                            _png(sheet)], "isError": False}
    if name == "create_music":
        nm = str(a.get("name") or "").strip()
        if not nm:
            return _text("Give 'name'.", True)
        song = a.get("song") if isinstance(a.get("song"), dict) else None
        mood = a.get("mood")
        if song is None and mood not in music.MOODS:
            return _text("Give 'mood' (%s) or a 'song' (see sound_guide)." % ", ".join(music.MOODS), True)
        try:
            res = audio.make_music(song, mood, int(a.get("seed") or 0), nm, a.get("bpm"), a.get("key"), a.get("bars"))
        except ValueError as e:
            return _text("Song error: %s" % e, True)
        app._log("MCP: create_music %s (%.0f s)" % (res["name"], res["info"]["duration"]))
        return _out(res)
    if name == "make_solfege":
        return _solfege(app, a)
    if name == "check_sound":
        e = audio.find(str(a.get("name") or ""))
        if e is None:
            return _text("No saved sound named %r (see list_sounds)." % a.get("name"), True)
        x, sr = audio.read_wav(e["wav"])
        data = audio.load(e)["data"]
        if e["kind"] == "music":
            info = {"loop": (data.get("loop") or {}).get("enabled"), "song": data.get("song"), "warnings": []}
            issues, m = qa.check_music(x, info, sr)
            rep = qa.report_text(issues, m, e["name"], music=True)
            img = qa.review_image(x, sr, e["name"], [tuple(s) for s in data.get("sections", [])])
        else:
            issues, m = qa.check_sfx(x, e["category"], sr)
            rep = qa.report_text(issues, m, e["name"])
            img = qa.review_image(x, sr, "%s  (%s)" % (e["name"], e["category"]))
        return {"content": [{"type": "text", "text": rep + "\nFile: %s" % e["wav"]}, _png(img)], "isError": False}
    return _text("Unknown sound tool %r" % name, True)


def _solfege(app, a: dict) -> dict:
    src = [k for k in ("song", "notes", "solfege", "sound", "wav") if a.get(k)]
    if not src:
        return _text("Built-in public-domain songs (song=...):\n" + "\n".join(
            "- %s: %s (%s %s, %d/4)" % (k, v["title"], v["key"], v.get("scale", "major"), v["time"]) for k, v in solfege.LIBRARY.items())
            + "\nOr give notes / solfege / sound / wav.")
    if len(src) > 1:
        return _text("Give only one source (got %s)." % ", ".join(src), True)
    src = src[0]
    key, scale, tsig, bpm = a.get("key"), a.get("scale"), a.get("time"), a.get("bpm")
    title, extra, warn = "", "", []
    if src == "song":
        e = solfege.library_entry(a["song"])
        if e is None:
            return _text("Unknown song %r; built-in: %s" % (a["song"], ", ".join(solfege.LIBRARY)), True)
        notes, warn = music.parse_notes(e["notes"])
        title = e["title"]
        key, scale, tsig, bpm = key or e["key"], scale or e.get("scale", "major"), tsig or e["time"], bpm or e["bpm"]
    elif src == "notes":
        notes, warn = music.parse_notes(a["notes"])
    elif src == "solfege":
        notes, warn = solfege.parse_solfege(a["solfege"])
    elif src == "sound":
        ent = audio.find(str(a["sound"]))
        if ent is None or ent["kind"] != "music":
            return _text("No saved song named %r (see list_sounds)." % a["sound"], True)
        song = audio.load(ent)["data"].get("song") or {}
        notes, tr = solfege.melody_of(song)
        if not notes:
            return _text("That song has no written melody track (only patterns).", True)
        title = "%s (%s)" % (song.get("name", ent["name"]), tr.get("name", "melody"))
        key, scale, tsig, bpm = key or song.get("key"), scale or song.get("scale"), tsig or song.get("time"), bpm or song.get("bpm")
    else:
        from pathlib import Path
        path = Path(str(a["wav"])).expanduser()
        if not path.is_file():
            return _text("WAV file not found: %s" % path, True)
        try:
            x, sr = audio.read_wav(path)
        except Exception as ex:                       # bozuk / desteklenmeyen WAV
            return _text("Could not read WAV (16-bit PCM WAV only): %s" % ex, True)
        r = solfege.transcribe(x, sr, float(bpm) if bpm else None)
        notes = r["notes"]
        if not notes:
            return _text("No clear melody found (is it a single melody line? too quiet?).", True)
        key, scale, bpm = key or r["key"], scale or r["scale"], bpm or r["bpm"]
        extra = ("Transcribed from %s: estimated %g bpm, %s %s, voiced %.0f%% of the time. Estimates; check octave jumps "
                 "and rhythm." % (path.name, r["bpm"], r["key"], r["scale"], r["confidence"] * 100))
    if not notes:
        return _text("No notes: %s" % "; ".join(warn[:5]), True)
    if not (key or "").upper() in music.PC:
        key, scale = solfege.guess_key(notes) if not key else ("C", scale)
    scale = scale if scale in ("major", "minor") else ("minor" if scale in ("harmonic_minor", "dorian", "phrygian") else "major")
    tsig = 3 if int(tsig or 4) == 3 else 4
    bpm = float(min(220, max(40, float(bpm or 100))))
    nm = str(a.get("name") or title or "solfej").strip()
    instr = str(a.get("instrument") or "piano")
    if instr not in music.ALL_INSTRUMENTS:
        return _text("Unknown instrument %r." % instr, True)
    try:
        res = audio.make_solfege(notes, nm, key, scale, tsig, bpm, instr, a.get("play", True) is not False, title)
    except ValueError as ex:
        return _text("Error: %s" % ex, True)
    app._log("MCP: make_solfege %s" % nm)
    body = "%s — %s %s, %g bpm, %d/4\n\nSolfej:\n%s\n\nWith beats:\n%s\n\nNotes: %s\nSheet: %s\nText: %s" % (
        title or nm, key, scale, bpm, tsig, res["solfege"], res["timed"], res["notes"], res["sheet_png"], res["txt"])
    if res["music"]:
        body += "\nRecording: %s (Sounds page)" % res["music"]["wav"]
    if warn:
        body += "\nWarnings: " + "; ".join(warn[:6])
    if extra:
        body += "\n" + extra
    return {"content": [{"type": "text", "text": body}, _png(res["sheet"].convert("RGB"))], "isError": False}


def event_of(name: str, a: dict) -> dict | None:
    """Pencerede gösterilecek ses olayı."""
    if name in ("create_sound", "create_music", "make_sound_variants") or (name == "make_solfege" and a.get("play", True) is not False
                                                                            and any(a.get(k) for k in ("song", "notes", "solfege", "sound", "wav"))):
        nm = a.get("name") or ""
        if not nm and name == "make_solfege":
            e = solfege.library_entry(a.get("song") or "") if a.get("song") else None
            nm = e["title"] if e else "solfej"
        return {"type": "sound", "name": str(nm)}
    return None
