"""Oyun sesleri: efektler (synth) ve müzik (music), kalite kontrolü (qa). Hiçbir yapay zekâ modeli, internet ya da harici
kütüphane kullanılmaz; her şey bu bilgisayarda saf Python ile sentezlenir (dsp.py: kendi FFT'miz, filtreler, karıştırma). Çıktı: 16 bit 44.1 kHz WAV + tarif JSON + inceleme görüntüsü.

Klasörler: Belgeler/Movix/Sounds/sfx/<kategori>/<ad>.wav  ve  Belgeler/Movix/Sounds/music/<ad>.wav
"""
from __future__ import annotations

import json
import sys
import time
import wave
from array import array
from pathlib import Path

from .. import config
from . import dsp, music, qa, solfege, synth

SR = synth.SR


def root() -> Path:
    p = config.documents_dir() / "Movix" / "Sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _pcm(x) -> array:
    return array("h", [32767 if v >= 1 else -32767 if v <= -1 else int(v * 32767) for v in x])


def write_wav(path: Path, x, sr: int = SR) -> None:
    """Mono liste ya da (sol, sağ) stereo -> 16 bit PCM WAV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if dsp.is_stereo(x):
        L, R = _pcm(x[0]), _pcm(x[1])
        pcm = array("h", bytes(4 * len(L)))
        pcm[0::2], pcm[1::2] = L, R          # kanalları sırayla diz (L R L R ...)
        ch = 2
    else:
        pcm, ch = _pcm(x), 1
    if sys.byteorder == "big":
        pcm.byteswap()                       # WAV küçük-endian ister
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[list[float] | tuple[list[float], list[float]], int]:
    with wave.open(str(path), "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        raw = array("h")
        raw.frombytes(w.readframes(n))
    if sys.byteorder == "big":
        raw.byteswap()
    k = 1 / 32767
    if ch > 1:
        return ([v * k for v in raw[0::ch]], [v * k for v in raw[1::ch]]), sr
    return [v * k for v in raw], sr


def _paths(kind: str, name: str, category: str = "") -> tuple[Path, Path, Path]:
    slug = config.slug(name) or "sound"
    folder = root() / ("music" if kind == "music" else "sfx/%s" % (config.slug(category) or "other"))
    return folder / (slug + ".wav"), folder / (slug + ".json"), folder / (slug + "_review.png")


def make_sfx(recipe: dict | None = None, category: str | None = None, seed: int = 0, name: str | None = None) -> dict:
    """Tarif (ya da kategori + tohum) -> WAV + JSON + inceleme görüntüsü + kalite raporu."""
    if recipe is None:
        recipe = synth.generate(category or "blip", seed, name)
    if name:
        recipe = dict(recipe, name=name)
    if category and not recipe.get("category"):
        recipe = dict(recipe, category=category)
    rec, warn = synth.validate(recipe)
    x = synth.render(rec, SR, seed)
    issues, a = qa.check_sfx(x, rec["category"])
    issues = [(qa.WARN, "tarif", w) for w in warn] + issues
    wav, js, png = _paths("sfx", rec["name"], rec["category"])
    write_wav(wav, x)
    img = qa.review_image(x, SR, "%s  (%s)" % (rec["name"], rec["category"]))
    img.save(png)
    js.write_text(json.dumps({"format": "movix.sfx/1", "recipe": rec, "seed": seed, "metrics": a, "issues": issues,
                              "updated": time.strftime("%Y-%m-%d %H:%M")},
                             ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    return {"kind": "sfx", "name": rec["name"], "category": rec["category"], "recipe": rec, "seed": seed, "wav": wav, "json": js,
            "png": png, "image": img, "issues": issues, "metrics": a, "report": qa.report_text(issues, a, rec["name"]), "samples": x}


def make_music(song: dict | None = None, mood: str | None = None, seed: int = 0, name: str | None = None, bpm=None, key=None,
               bars=None) -> dict:
    if song is None:
        song = music.compose(mood or "menu_calm", seed, bpm, key, bars, name)
    if name:
        song = dict(song, name=name)
    x, info = music.render(song, SR, seed)
    issues, a = qa.check_music(x, info)
    s = info["song"]
    wav, js, png = _paths("music", s["name"])
    write_wav(wav, x)
    img = qa.review_image(x, SR, "%s  (%s, %g bpm, %s %s)" % (s["name"], s.get("mood") or "song", s["bpm"], s["key"], s["scale"]),
                          info["sections"])
    img.save(png)
    mel, _tr = solfege.melody_of(s)
    sol = solfege.to_solfege(mel, s["key"], s["scale"], s["time"]) if mel else ""
    js.write_text(json.dumps({"format": "movix.music/1", "song": s, "seed": seed, "metrics": a, "issues": issues, "duration": info["duration"],
                              "solfege": sol,
                              "loop": {"enabled": info["loop"], "start_sample": 0, "end_sample": dsp.frames(x)},
                              "sections": info["sections"], "updated": time.strftime("%Y-%m-%d %H:%M")},
                             ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    return {"kind": "music", "name": s["name"], "category": "music", "song": s, "seed": seed, "wav": wav, "json": js, "png": png,
            "image": img, "issues": issues, "metrics": a, "info": info, "samples": x, "solfege": sol,
            "report": qa.report_text(issues, a, s["name"], music=True)}


def list_sounds() -> list[dict]:
    out = []
    for js in root().rglob("*.json"):
        try:
            data = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        wav = js.with_suffix(".wav")
        if not wav.exists():
            continue
        if data.get("format", "").startswith("movix.music"):
            s = data.get("song", {})
            out.append({"kind": "music", "name": s.get("name", js.stem), "category": s.get("mood") or "music", "wav": wav, "json": js,
                        "duration": data.get("duration", 0), "mtime": wav.stat().st_mtime})
        elif data.get("format", "").startswith("movix.sfx"):
            r = data.get("recipe", {})
            out.append({"kind": "sfx", "name": r.get("name", js.stem), "category": r.get("category", "other"), "wav": wav, "json": js,
                        "duration": (data.get("metrics") or {}).get("duration", 0), "mtime": wav.stat().st_mtime})
    return sorted(out, key=lambda e: e["mtime"], reverse=True)


def find(name: str) -> dict | None:
    want = config.slug(name)
    for e in list_sounds():
        if config.slug(e["name"]) == want or e["wav"].stem == want:
            return e
    return None


def load(entry: dict) -> dict:
    """Kayıtlı sesin tarifi ve (yeniden çizmeden) görüntüsü için bilgiler."""
    data = json.loads(entry["json"].read_text(encoding="utf-8"))
    png = entry["json"].with_name(entry["json"].stem + "_review.png")
    return {**entry, "data": data, "png": png if png.exists() else None}


def summary(entry: dict) -> dict | None:
    """Pencerede göstermek için hızlı yol: kayıtlı rapor + kayıtlı inceleme görüntüsü (WAV okunmaz, yeniden ölçülmez).
    Eski kayıtlarda rapor yoksa None döner; o zaman analyze_saved() arka planda çağrılmalı."""
    from PIL import Image
    try:
        data = json.loads(entry["json"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    png = entry["json"].with_name(entry["json"].stem + "_review.png")
    if "issues" not in data or "metrics" not in data or not png.exists():
        return None
    try:
        with Image.open(png) as im:
            img = im.convert("RGBA")
    except OSError:
        return None
    return {"data": data, "issues": [tuple(i) for i in data["issues"]], "metrics": data["metrics"], "image": img}


def analyze_saved(entry: dict) -> dict:
    """Yavaş yol (eski kayıtlar): WAV'ı okur, kalite kontrolünü ve görüntüyü yeniden yapar, raporu JSON'a yazar (bir dahakine hızlı)."""
    x, sr = read_wav(entry["wav"])
    data = json.loads(entry["json"].read_text(encoding="utf-8"))
    if entry["kind"] == "music":
        issues, m = qa.check_music(x, {"loop": (data.get("loop") or {}).get("enabled"), "song": data.get("song"), "warnings": []}, sr)
        img = qa.review_image(x, sr, entry["name"], [tuple(s) for s in data.get("sections", [])])
    else:
        issues, m = qa.check_sfx(x, entry["category"], sr)
        img = qa.review_image(x, sr, "%s  (%s)" % (entry["name"], entry["category"]))
    data["issues"], data["metrics"] = issues, m
    try:
        entry["json"].write_text(json.dumps(data, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
        img.save(entry["json"].with_name(entry["json"].stem + "_review.png"))
    except OSError:
        pass
    return {"data": data, "issues": [tuple(i) for i in issues], "metrics": m, "image": img}


def make_solfege(notes: list, name: str, key: str = "C", scale: str = "major", time_sig: int = 4, bpm: float = 100,
                 instrument: str = "piano", play: bool = True, title: str = "") -> dict:
    """Melodi -> solfej yazısı + nota kâğıdı (PNG) + (play) dinlenebilir şarkı. Dosyalar müzik klasöründe <ad>_sheet.png, <ad>_solfej.txt."""
    wav, js, _png = _paths("music", name)
    wav.parent.mkdir(parents=True, exist_ok=True)
    plain = solfege.to_solfege(notes, key, scale, time_sig)
    timed = solfege.to_solfege(notes, key, scale, time_sig, durations=True)
    sheet = solfege.sheet_image(notes, title or name, key, scale, time_sig)
    sheet_png = wav.with_name(wav.stem + "_sheet.png")
    sheet.save(sheet_png)
    txt = wav.with_name(wav.stem + "_solfej.txt")
    txt.write_text("%s\n%s %s, %g bpm, %d/4\n\n%s\n\nSüreli (vuruş):\n%s\n\nNotalar:\n%s\n" % (
        title or name, key, scale, bpm, time_sig, plain, timed, solfege.to_notes(notes)), encoding="utf-8")
    out = {"name": name, "solfege": plain, "timed": timed, "notes": solfege.to_notes(notes), "sheet": sheet, "sheet_png": sheet_png,
           "txt": txt, "music": None}
    if play:
        song = solfege.melody_song(notes, name, bpm, key, scale, time_sig, instrument)
        out["music"] = make_music(song, name=name)
    return out
