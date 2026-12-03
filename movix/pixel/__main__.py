"""Kullanım:
    python -m movix.pixel tarif.json [çıktı_klasörü]       -> tek iskeletli karakter
    python -m movix.pixel --demo [çıktı_klasörü]           -> örnek karakterler + eşyalar + galeriler
    python -m movix.pixel --asset TÜR [TOHUM] [çıktı.png]  -> tek eşya (türler: --asset list)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

from . import assets
from .canvas import on_bg
from .export import FRAME, export, frames
from .presets import PRESETS


def _grid_gif(allf: list, keys: list, path: Path, ticks: int, ms: int, scale: int) -> None:
    """Satırlar = animasyonlar, sütunlar = karakterler."""
    pics = []
    for i in range(ticks):
        grid = Image.new("RGBA", (len(allf) * FRAME, len(keys) * FRAME), (0, 0, 0, 0))
        for row, k in enumerate(keys):
            for col, f in enumerate(allf):
                fr = f[k]
                grid.alpha_composite(fr[(i * len(fr) // ticks) % len(fr)], (col * FRAME, row * FRAME))
        pics.append(on_bg(grid).resize((grid.width * scale, grid.height * scale), Image.NEAREST))
    pics[0].save(path, save_all=True, append_images=pics[1:], duration=ms, loop=0)
    pics[0].save(path.with_suffix(".png"))


def gallery(specs: dict, out: Path, scale: int = 4) -> None:
    allf = [frames(s)[0] for s in specs.values()]
    _grid_gif(allf, ["walk_down", "walk_up", "walk_left", "walk_right"], out / "galeri_4yon.gif", 8, 130, scale)
    for anim, label, ticks, ms in (("run", "kosma", 12, 90), ("jump", "ziplama", 6, 110),
                                   ("attack", "saldiri", 6, 90), ("hurt", "hasar", 6, 120)):
        keys = ["%s_%s" % (anim, d) for d in ("down", "up", "left", "right")]
        _grid_gif(allf, keys, out / ("galeri_%s.gif" % label), ticks, ms, scale)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    if argv[0] == "--demo":
        out = Path(argv[1] if len(argv) > 1 else "pixel_out")
        for name, spec in PRESETS.items():
            export(spec, out / "karakterler" / name)
        gallery(PRESETS, out)
        assets.export_set(out / "esyalar")
        print("Hazır:", out.resolve())
        return 0
    if argv[0] == "--asset":
        if len(argv) < 2 or argv[1] == "list":
            print(", ".join(assets.KINDS))
            return 0
        seed = int(argv[2]) if len(argv) > 2 else 0
        path = Path(argv[3] if len(argv) > 3 else "%s_%02d.png" % (argv[1], seed))
        assets.make(argv[1], seed).save(path)
        print(path.resolve())
        return 0
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out = Path(argv[1] if len(argv) > 1 else Path("pixel_out") / Path(argv[0]).stem)
    print(export(spec, out), "->", out.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
