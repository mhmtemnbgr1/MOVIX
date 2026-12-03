"""İskeletli karakteri dışa aktarır: 4 yönlü kareler, sprite sheet, GIF önizlemeler ve oyun motorları için rig.

Animasyonlar: idle, walk, run, jump, attack, hurt; her biri 4 yönde: _down (kameraya doğru), _up (kameradan
uzağa), _right ve _left (sağın aynası).
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from .animations import animations_for
from .canvas import on_bg
from .character import VIEWS, build

FRAME = 48          # kare boyutu (silah ve zıplama için 32'den geniş)
ORIGIN = (8, 12)    # 32x32 dinlenme pozunun kare içindeki konumu


def frames(spec: dict) -> tuple[dict[str, list[Image.Image]], dict[str, int]]:
    """{animasyon adı: [kareler]}, {animasyon adı: kare süresi ms}"""
    rigs = {v: build(spec, v) for v in VIEWS}
    out, ms = {}, {}
    for name, (fn, dur, view) in animations_for(spec).items():
        poses = fn()
        rig = rigs[view]
        imgs = [rig.render(rig.with_motion(p, i, len(poses)), FRAME, FRAME, *ORIGIN) for i, p in enumerate(poses)]
        if view == "side":
            out[name + "_right"] = imgs
            out[name + "_left"] = [im.transpose(Image.FLIP_LEFT_RIGHT) for im in imgs]
            ms[name + "_right"] = ms[name + "_left"] = dur
        else:
            out[name] = imgs
            ms[name] = dur
    return out, ms


ORDER = ["%s_%s" % (a, d) for a in ("idle", "walk", "run", "jump", "attack", "hurt")
         for d in ("down", "up", "right", "left")]


def export(spec: dict, folder: Path, scale: int = 6) -> dict:
    folder = Path(folder)
    (folder / "frames").mkdir(parents=True, exist_ok=True)
    (folder / "gif").mkdir(exist_ok=True)
    anims, ms = frames(spec)
    order = [k for k in ORDER if k in anims] + [k for k in anims if k not in ORDER]

    cols = max(len(v) for v in anims.values())
    sheet = Image.new("RGBA", (cols * FRAME, len(order) * FRAME), (0, 0, 0, 0))
    rows = {}
    for row, key in enumerate(order):
        rows[key] = {"row": row, "frames": len(anims[key]), "frame_ms": ms[key]}
        for i, im in enumerate(anims[key]):
            im.save(folder / "frames" / ("%s_%02d.png" % (key, i)))
            sheet.paste(im, (i * FRAME, row * FRAME))
        big = [on_bg(im).resize((FRAME * scale, FRAME * scale), Image.NEAREST) for im in anims[key]]
        big[0].save(folder / "gif" / ("%s.gif" % key), save_all=True, append_images=big[1:], duration=ms[key], loop=0)
    sheet.save(folder / "sprite_sheet.png")
    on_bg(sheet).resize((sheet.width * 3, sheet.height * 3), Image.NEAREST).save(folder / "sprite_sheet_x3.png")
    (folder / "sprite_sheet.json").write_text(json.dumps(
        {"frame_size": [FRAME, FRAME], "animations": rows}, indent=1), encoding="utf-8")

    # 4 yönü tek GIF'te: aşağı, yukarı, sola, sağa yürüme yan yana
    _four_way(anims, folder / "gif" / "walk_4yon.gif", scale)

    # Oyun motoru için: her görünümün parça resimleri + kemikler + animasyon anahtarları
    for view in VIEWS:
        rig = build(spec, view)
        d = folder / "rig" / view
        d.mkdir(parents=True, exist_ok=True)
        layers = []
        for lay in sorted(rig.layers, key=lambda l: l.z):
            if not lay.px:
                continue
            img, (x0, y0) = rig.layer_image(lay)
            img.save(d / ("%s.png" % lay.name))
            entry = {"name": lay.name, "bone": lay.bone, "z": lay.z, "image": "%s.png" % lay.name, "offset": [x0, y0]}
            if lay.group is not None:
                entry.update({"frame_group": lay.group, "frame": lay.key})
            layers.append(entry)
        data = {
            "format": "movix-pixel-rig/1", "view": view,
            "name": spec.get("name", folder.name),
            "rest_size": [32, 32], "frame_size": [FRAME, FRAME], "origin": list(ORIGIN),
            "angle_note": "degrees, positive = counter-clockwise on screen (y down)",
            "bones": [{"name": b.name, "parent": b.parent, "pivot": list(b.pivot)} for b in rig.bones.values()],
            "motions": [{"bone": m[0], "kind": m[1], "amount": m[2], "sign": m[3], "cycles_per_animation": m[4],
                         "note": "added on top of every animation: value * cos(2*pi*cycles*frame/frames); rotation in degrees, bob in px"}
                        for m in rig.motions],
            "frame_groups": [{"group": g, "frames": c, "cycles_per_animation": cy,
                              "note": "show only the layer whose frame == int(frames*cycles*frame_index/frame_count) % frames"}
                             for g, c, cy in rig.switches],
            "layers": layers,
            "animations": {k: {"frame_ms": dur, "frames": [{b: list(v) for b, v in f.items()} for f in fn()]}
                           for k, (fn, dur, v) in animations_for(spec).items() if v == view},
            "spec": spec,
        }
        (d / "rig.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return {k: len(v) for k, v in anims.items()}


def _four_way(anims: dict, path: Path, scale: int) -> None:
    keys = ["walk_down", "walk_up", "walk_left", "walk_right"]
    n = 8  # 4 ve 8 karelik döngülerin ortak katı
    pics = []
    for i in range(n):
        strip = Image.new("RGBA", (len(keys) * FRAME, FRAME), (0, 0, 0, 0))
        for j, k in enumerate(keys):
            fr = anims[k]
            strip.alpha_composite(fr[(i * len(fr) // n) % len(fr)], (j * FRAME, 0))
        pics.append(on_bg(strip).resize((strip.width * scale, FRAME * scale), Image.NEAREST))
    pics[0].save(path, save_all=True, append_images=pics[1:], duration=130, loop=0)
