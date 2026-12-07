"""Serbest iskelet (body_type "custom"): Claude'un veri olarak yazdığı eklem, zincir ve hareketleri denetler ve Blender
tarafının doğrudan oynatacağı düz bir "rig"e açar. Kod çalıştırılmaz; her alan sayı/ad olarak doğrulanır.

Kurallar: -Y ön, +X yaratığın solu, +Z yukarı (metre). Adı ".L" ile biten eklem, zincir ve parçaların ".R" eşi
kendiliğinden doğar. "foot": true olan zincirler bacaktır: uçları yere kilitlidir (ters kinematik), gövde hareket edince
bacaklar uyar.
"""
from __future__ import annotations

import math
import re

MAX_JOINTS, MAX_PARTS, MAX_FRAMES, MAX_ANIMS = 160, 300, 16, 16
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,23}(\.[LR])?$")
ANIM_NAME = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
AXES = {"x": 0, "y": 1, "z": 2}
MOTIONS = ("wave", "walk", "bob", "shake")
SHAPES = ("box", "sphere", "cylinder", "cone", "skin")

# Hazır gövdelerin eklemleri (olmayan ekleme takılan parça uyarısı için)
_LIMBS = [n + s for n in ("shoulder", "elbow", "thigh", "knee") for s in (".L", ".R")]
_CORE = ["root", "hips", "spine", "chest", "neck", "head"]
_HUMAN = set(_CORE + _LIMBS + ["ankle.L", "ankle.R"])
PRESET_JOINTS = {"humanoid": _HUMAN, "big": _HUMAN, "quadruped": set(_CORE + _LIMBS + ["tail"]),
                 "flyer": set(_CORE + _LIMBS + ["wing.L", "wing.R", "wing_tip.L", "wing_tip.R"])}


class SkeletonError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Skeleton errors (fix and call again):\n- " + "\n- ".join(errors[:20]))


def mirror_name(n: str) -> str:
    return n[:-2] + ".R" if n.endswith(".L") else n


def _mv(v):          # konum: x aynalanır
    return [-v[0], v[1], v[2]]


def _mr(v):          # dönüş: y ve z aynalanır
    return [v[0], -v[1], -v[2]]


def _add(a, b):
    return [x + y for x, y in zip(a, b)]


def aim(v) -> list[float]:
    """Z ekseni boyunca duran bir parçayı v yönüne çeviren XYZ Euler açıları (derece)."""
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    x, y, z = (c / n for c in v)
    return [-math.degrees(math.asin(max(-1.0, min(1.0, y)))), math.degrees(math.atan2(x, z)), 0.0]


class _Compiler:
    def __init__(self, spec: dict):
        self.spec = spec
        self.err: list[str] = []
        self.joints: dict[str, dict] = {}      # ad -> {parent, at}
        self.chains: dict[str, dict] = {}      # ad -> {joints, points, foot, parent, phase}
        self.parts: list[dict] = []
        self.twins: set[str] = set()           # eşi kendiliğinden doğan ".L" eklem ve zincirler

    # --- değer okuma ---
    def vec(self, v, where, default=None, lim=20.0):
        if v is None and default is not None:
            return list(default)
        try:
            out = [float(x) for x in v]
            if len(out) == 3 and all(math.isfinite(x) and abs(x) <= lim for x in out):
                return out
        except (TypeError, ValueError):
            pass
        self.err.append("%s: needs 3 numbers (max %g), got %r" % (where, lim, v))
        return [0.0, 0.0, 0.0]

    def num(self, v, where, default=0.0, lo=-1000.0, hi=1000.0):
        if v is None:
            return default
        try:
            f = float(v)
            if math.isfinite(f) and lo <= f <= hi:
                return f
        except (TypeError, ValueError):
            pass
        self.err.append("%s: needs a number from %g to %g, got %r" % (where, lo, hi, v))
        return default

    def dicts(self, v, where) -> list[dict]:
        if v is None:
            return []
        if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
            self.err.append("%s must be a list of objects" % where)
            return []
        return v

    # --- eklemler ve zincirler ---
    def joint(self, name, parent, at, where):
        if not NAME.match(name) or name == "root":
            self.err.append("%s: bad name %r (letters, digits, _; optional .L/.R)" % (where, name))
        elif name in self.joints:
            self.err.append("%s: duplicate joint %r" % (where, name))
        else:
            self.joints[name] = {"parent": parent, "at": at}

    def chain(self, c: dict, name: str, mirrored: bool):
        where = "chain %s" % name
        if not NAME.match(name) or name in self.chains or name in self.joints:
            self.err.append("%s: bad or duplicate name" % where)
            return
        if c.get("points") is not None:
            if not isinstance(c["points"], list) or not 1 <= len(c["points"]) <= 24:
                self.err.append("%s: points needs 1-24 segment vectors" % where)
                return
            pts = [self.vec(p, where + " points") for p in c["points"]]
        else:
            step = self.vec(c.get("step"), where + " step (or give points)")
            pts = [list(step) for _ in range(int(self.num(c.get("count"), where + " count", 4, 1, 24)))]
        if any(sum(x * x for x in p) < 1e-6 for p in pts):
            self.err.append("%s: a segment has zero length" % where)
            return
        at = self.vec(c.get("at"), where + " at", (0, 0, 0))
        parent = str(c.get("parent") or "root")
        if mirrored:
            at, pts = _mv(at), [_mv(p) for p in pts]
            parent = mirror_name(parent)
        base, side = (name[:-2], name[-2:]) if name[-2:] in (".L", ".R") else (name, "")
        names = ["%s_%d%s" % (base, i + 1, side) for i in range(len(pts))]
        for i, n in enumerate(names):
            self.joint(n, parent if i == 0 else names[i - 1], at if i == 0 else pts[i - 1], where)
        phase = c.get("phase")
        if phase is not None:
            phase = (self.num(phase, where + " phase", 0, 0, 1) + (0.5 if mirrored else 0)) % 1.0
        self.chains[name] = {"joints": names, "points": pts, "foot": bool(c.get("foot")), "parent": parent, "phase": phase}
        thick = c.get("thick", 0.12)
        t0, t1 = thick if isinstance(thick, (list, tuple)) and len(thick) == 2 else (thick, thick)
        t0, t1 = self.num(t0, where + " thick", 0.12, 0, 5), self.num(t1, where + " thick", 0.12, 0, 5)
        if max(t0, t1) <= 0:
            return                              # görünmez zincir: parçaları kullanıcı takar
        cols = c.get("colors") if isinstance(c.get("colors"), list) and c.get("colors") else [c.get("color", "#8595a1")]
        shape = str(c.get("shape") or "cylinder")
        for i, (n, p) in enumerate(zip(names, pts)):
            u = i / max(1, len(pts) - 1)
            w = t0 + (t1 - t0) * u
            ln = math.sqrt(sum(x * x for x in p))
            last_cone = bool(c.get("pointed")) and i == len(pts) - 1
            self.part({"name": "%s%d" % (base, i + 1), "joint": n, "shape": "cone" if last_cone else shape,
                       "size": [w, w, ln + (0 if last_cone else w * 0.5)], "offset": [x / 2 for x in p], "rot": aim(p),
                       "color": cols[i % len(cols)]}, where)

    def part(self, a: dict, where, mirrored=False):
        a = dict(a)
        a["joint"] = str(a.get("joint") or "root")
        if str(a.get("shape") or "box") not in SHAPES:
            self.err.append("%s: unknown shape %r (%s)" % (where, a.get("shape"), ", ".join(SHAPES)))
        if a.get("shape") == "skin":            # zar: köşe noktaları (ekleme göre)
            pts = a.get("points")
            if not isinstance(pts, list) or not 3 <= len(pts) <= 12:
                self.err.append("%s: skin needs 3-12 corner points" % where)
                pts = []
            a["points"] = [_mv(p) if mirrored else p for p in (self.vec(p, where + " points") for p in pts)]
            a["thick"] = self.num(a.get("thick"), where + " thick", 0.04, 0.005, 1)
        if a.get("from") is not None or a.get("to") is not None:      # iki nokta arasına uzuv
            p0, p1 = self.vec(a.pop("from", None), where + " from", (0, 0, 0)), self.vec(a.pop("to", None), where + " to")
            d = [y - x for x, y in zip(p0, p1)]
            w = self.num(a.pop("thick", None), where + " thick", 0.1, 0.005, 5)
            size = a.get("size") if isinstance(a.get("size"), (list, tuple)) and len(a["size"]) >= 2 else (w, w)
            a.update(size=[size[0], size[1], max(0.01, math.sqrt(sum(x * x for x in d)))],
                     offset=[(x + y) / 2 for x, y in zip(p0, p1)], rot=aim(d))
        a["size"] = self.vec(a.get("size"), where + " size", (0.1, 0.1, 0.1))
        if min(a["size"]) <= 0:
            self.err.append("%s: size must be above 0" % where)
        a["offset"] = self.vec(a.get("offset"), where + " offset", (0, 0, 0))
        a["rot"] = self.vec(a.get("rot"), where + " rot", (0, 0, 0), 720)
        a["segments"] = int(self.num(a.get("segments"), where + " segments", 10, 3, 32))
        a["taper"] = self.num(a.get("taper"), where + " taper", 1.0, 0, 5)
        a["sway"] = self.num(a.get("sway"), where + " sway", 0, -90, 90)
        a["color"] = str(a.get("color") or "#8595a1")
        if not re.match(r"^#[0-9a-fA-F]{6}$", a["color"]):
            self.err.append("%s: colour must be #rrggbb, got %r" % (where, a["color"]))
        if mirrored:
            a.update(joint=mirror_name(a["joint"]), offset=_mv(a["offset"]), rot=_mr(a["rot"]))
        self.parts.append(a)

    def build(self) -> dict:
        sk = self.spec.get("skeleton")
        if not isinstance(sk, dict):
            raise SkeletonError(["body_type custom needs 'skeleton': {\"joints\": [...], \"chains\": [...]}"])
        js = self.dicts(sk.get("joints"), "skeleton.joints")
        cs = self.dicts(sk.get("chains"), "skeleton.chains")
        given = {str(x.get("name")) for x in js + cs}
        for j in js:
            n = str(j.get("name"))
            at = self.vec(j.get("at"), "joint %s at" % n, (0, 0, 0))
            par = str(j.get("parent") or "root")
            self.joint(n, par, at, "joint %s" % n)
            if n.endswith(".L") and mirror_name(n) not in given:
                self.twins.add(n)
                self.joint(mirror_name(n), mirror_name(par), _mv(at), "joint %s" % mirror_name(n))
        for c in cs:
            n = str(c.get("name"))
            self.chain(c, n, False)
            if n.endswith(".L") and mirror_name(n) not in given:
                self.chain(c, mirror_name(n), True)
                if n in self.chains:
                    self.twins.update([n] + self.chains[n]["joints"])
        # sıralama: önce ebeveyn; bilinmeyen ebeveyn ve döngü yakalanır
        order, left = [], dict(self.joints)
        done = {"root"}
        while left:
            ready = [n for n, j in left.items() if j["parent"] in done]
            if not ready:
                for n, j in left.items():
                    self.err.append("joint %s: parent %r %s" % (n, j["parent"], "is in a loop" if j["parent"] in self.joints
                                                                else "does not exist"))
                break
            for n in ready:
                order.append(n)
                done.add(n)
                del left[n]
        if not order:
            raise SkeletonError(self.err or ["skeleton has no joints"])
        main = str(sk.get("body") or next(n for n in order if self.joints[n]["parent"] == "root"))
        if main not in self.joints or self.joints[main]["parent"] != "root":
            self.err.append("skeleton.body %r must be a joint whose parent is root" % main)
            main = order[0]
        for i, a in enumerate(self.dicts(self.spec.get("parts"), "parts")):
            where = "part %d (%s)" % (i + 1, a.get("name", "?"))
            self.part(a, where)
            if str(a.get("joint")) in self.twins:
                self.part(a, where, True)
        for a in self.parts:
            if a["joint"] != "root" and a["joint"] not in self.joints:
                self.err.append("part %s: joint %r does not exist (joints: %s)" % (a.get("name", "?"), a["joint"], ", ".join(order[:40])))
        if len(order) > MAX_JOINTS or len(self.parts) > MAX_PARTS:
            self.err.append("too big: %d joints (max %d), %d parts (max %d)" % (len(order), MAX_JOINTS, len(self.parts), MAX_PARTS))
        if not self.parts:
            self.err.append("nothing to draw: give parts or chains with thick")
        if self.err:
            raise SkeletonError(self.err)

        world = {"root": [0.0, 0.0, 0.0]}
        for n in order:
            world[n] = _add(world[self.joints[n]["parent"]], self.joints[n]["at"])
        feet = []
        for n, c in self.chains.items():
            if c["foot"]:
                if len(c["points"]) < 2:
                    self.err.append("chain %s: a leg needs at least 2 segments (points)" % n)
                feet.append({"name": n, "joints": c["joints"], "points": c["points"], "parent": c["parent"],
                             "foot": _add(world[c["joints"][-1]], c["points"][-1]), "phase": c["phase"]})
        # yürüyüş sırası: önden arkaya komşu bacaklar ve sağ/sol eşler zıt adımda
        for side in (1, -1):
            row = sorted((f for f in feet if (f["foot"][0] >= 0) == (side > 0)), key=lambda f: f["foot"][1])
            for i, f in enumerate(row):
                if f["phase"] is None:
                    f["phase"] = 0.5 * ((i + (side < 0)) % 2)
        self.world, self.main, self.feet = world, main, feet
        rig = {"joints": [[n, self.joints[n]["parent"], self.joints[n]["at"]] for n in order], "main": main, "feet": feet,
               "parts": self.parts, "flies": bool(sk.get("flies")), "animations": self.animations()}
        if self.err:
            raise SkeletonError(self.err)
        return rig

    # --- hareketler ---
    def names_of(self, target, where) -> list[str]:
        if target in self.chains:
            return self.chains[target]["joints"]
        if target in self.joints:
            return [target]
        self.err.append("%s: %r is not a joint or chain" % (where, target))
        return []

    def pose(self, pose, where) -> dict:
        """{eklem|zincir: [rx,ry,rz] | {"rot", "move", "foot"}} -> {"rot": {...}, "move": {...}, "foot": {...}}"""
        out = {"rot": {}, "move": {}, "foot": {}}
        if not isinstance(pose, dict):
            self.err.append("%s: pose must be an object" % where)
            return out
        full = dict(pose)
        flipped = set()
        for n in pose:
            if n in self.twins and mirror_name(n) not in pose:
                full[mirror_name(n)] = pose[n]
                flipped.add(mirror_name(n))
        foot_names = {f["name"] for f in self.feet}
        for n, v in full.items():
            w = "%s %s" % (where, n)
            v = v if isinstance(v, dict) else {"rot": v}
            names = self.names_of(n, where)
            fl = n in flipped
            if v.get("rot") is not None:
                r = self.vec(v["rot"], w, lim=720)
                for j in names:
                    out["rot"][j] = _add(out["rot"].get(j, [0, 0, 0]), _mr(r) if fl else r)
            if v.get("move") is not None and names:
                m = self.vec(v["move"], w + " move")
                out["move"][names[0]] = _mv(m) if fl else m
            if v.get("foot") is not None:
                if n not in foot_names:
                    self.err.append("%s: 'foot' works only on chains with foot true" % w)
                m = self.vec(v["foot"], w + " foot")
                out["foot"][n] = _mv(m) if fl else m
        return out

    def motion(self, m: dict, where) -> list[dict]:
        kind = str(m.get("type"))
        if kind not in MOTIONS:
            self.err.append("%s: unknown motion %r (%s)" % (where, kind, ", ".join(MOTIONS)))
            return []
        d = m.get("during") or [0, 1]
        if not isinstance(d, (list, tuple)) or len(d) != 2:
            self.err.append("%s: during must be [start, end] in 0-1" % where)
            d = [0, 1]
        base = {"type": kind, "during": [self.num(x, where + " during", 0, 0, 1) for x in d]}
        cycles = self.num(m.get("cycles"), where + " cycles", 1, 0, 8)
        phase = self.num(m.get("phase"), where + " phase", 0, -8, 8)
        if kind == "walk":
            if not self.feet:
                self.err.append("%s: walk needs chains with foot true" % where)
            return [dict(base, cycles=cycles, stride=self.num(m.get("stride"), where + " stride", self.reach() * 0.45, 0, 10),
                         lift=self.num(m.get("lift"), where + " lift", self.reach() * 0.16, 0, 5))]
        if kind == "bob":
            j = str(m.get("joint") or self.main)
            return [dict(base, joint=n, axis=AXES.get(str(m.get("axis") or "z"), 2), cycles=cycles, phase=phase,
                         amp=self.num(m.get("amp"), where + " amp", 0.02, -5, 5)) for n in self.names_of(j, where)[:1]]
        targets = m.get("joints") or m.get("joint")
        targets = targets if isinstance(targets, list) else [targets]
        ax = AXES.get(str(m.get("axis") or "z"))
        if ax is None:
            self.err.append("%s: axis must be x, y or z" % where)
            ax = 2
        amp = self.num(m.get("amp"), where + " amp", 10, -180, 180)
        lag = self.num(m.get("lag"), where + " lag", 0.12, -2, 2)
        out = []
        for side in (0, 1):
            names = []
            for tg in targets:
                tg = str(tg)
                if side:
                    if tg not in self.twins or mirror_name(tg) in targets:
                        continue
                    tg = mirror_name(tg)
                names += self.names_of(tg, where)
            for i, n in enumerate(names):
                sg = -1 if side and ax != 0 else 1
                out.append(dict(base, joint=n, axis=ax, amp=amp * sg, cycles=cycles,
                                phase=phase - lag * i + (0.5 if side and m.get("alternate") else 0)))
        return out

    def reach(self) -> float:
        if not self.feet:
            return 1.0
        return sum(sum(math.sqrt(sum(x * x for x in p)) for p in f["points"]) for f in self.feet) / len(self.feet)

    def animations(self) -> dict:
        from . import ANIMS
        raw = self.spec.get("animations") or {}
        if not isinstance(raw, dict):
            self.err.append("animations must be an object {name: {...}}")
            raw = {}
        if len(raw) > MAX_ANIMS:
            self.err.append("at most %d animations" % MAX_ANIMS)
        auto = self.defaults()
        out = {}
        for name in list(ANIMS) + [n for n in raw if n not in ANIMS]:
            a, where = raw.get(name) or auto.get(name) or auto["attack"], "animation %s" % name
            if not ANIM_NAME.match(str(name)) or not isinstance(a, dict):
                self.err.append("%s: use a lower_case name and an object" % where)
                continue
            std = ANIMS.get(name)
            frames = int(self.num(a.get("frames"), where + " frames", len(std[1]) if std else 8, 2, MAX_FRAMES))
            durs = a.get("durations")
            if durs is None:
                durs = list(std[1]) if std and len(std[1]) == frames else [0.1] * frames
            elif not isinstance(durs, list) or len(durs) != frames:
                self.err.append("%s: durations needs %d numbers (one per frame)" % (where, frames))
                durs = [0.1] * frames
            keys = []
            for i, k in enumerate(a.get("keys") or []):
                if not isinstance(k, (list, tuple)) or len(k) != 2:
                    self.err.append("%s: key %d must be [time 0-1, {pose}]" % (where, i + 1))
                    continue
                keys.append([self.num(k[0], where + " key time", 0, 0, 1), self.pose(k[1], "%s key %d" % (where, i + 1))])
            keys.sort(key=lambda k: k[0])
            mots = []
            for m in self.dicts(a.get("motions"), where + " motions"):
                mots += self.motion(m, where)
            out[name] = {"frames": frames, "durations": [self.num(d, where + " durations", 0.1, 0.02, 3) for d in durs],
                         "loop": bool(a.get("loop", std[2] if std else False)), "keys": keys, "motions": mots,
                         "free_feet": bool(a.get("free_feet")), "settle": bool(a.get("settle"))}
        return out

    def defaults(self) -> dict:
        """Claude yazmadıysa kullanılan hareketler: gövdeyi oynatır, bacaklar ve zincirler kendiliğinden uyar."""
        M, h = self.main, max(0.2, self.world[self.main][2])
        loose = []
        for n, c in self.chains.items():
            if c["foot"] or (n.endswith(".R") and n[:-2] + ".L" in self.twins):
                continue
            tot = [abs(sum(p[i] for p in c["points"])) for i in range(3)]
            loose.append((n, "z" if tot[1] >= max(tot[0], tot[2]) else "y", tot[0] > max(tot[1], tot[2])))

        def waves(k, cycles=1):
            return [{"type": "wave", "joints": [n], "axis": ax, "amp": (3 if side else 1) * k, "cycles": cycles} for n, ax, side in loose]

        def b(z=0.0, y=0.0, x=0.0):      # gövde: z yükselir, y geri/ileri (- ileri), x öne eğilir (derece)
            return {M: {"move": [0, y * h, z * h], "rot": [x, 0, 0]}}
        fly = bool((self.spec.get("skeleton") or {}).get("flies"))
        walk = [{"type": "bob", "amp": 0.03 * h, "cycles": 2}]
        if self.feet:
            walk += [{"type": "walk"}] + waves(5)
        else:
            walk += waves(14)
        down = -0.35 if not fly else -0.1
        strike = [[0, {}], [0.3, b(0.05, 0.25, -8)], [0.5, b(-0.05, -0.5, 10)], [0.72, b(-0.05, -0.42, 8)], [1, {}]]
        roar = [[0, {}], [0.25, b(down * 0.6, 0.1, 8)], [0.45, b(0.15, 0, -14)], [0.85, b(0.15, 0, -14)], [1, {}]]
        roll = 180 if len(self.feet) >= 6 else 92
        dead = {M: {"rot": [0, roll, 0]}}
        half = {M: {"rot": [0, roll * 0.35, 0], "move": [0, 0, 0.1 * h]}}
        death = {"keys": [[0, {}], [0.25, half], [0.75, dead], [1, dead]], "free_feet": True, "settle": True}
        wings = [n for n, _ax, side in loose if side]
        if wings and self.feet and len(self.feet) < 6:
            # kanatlı: yana devrilince kanadının üstünde durur; bunun yerine karnının üstüne yığılır, bacaklar açılır
            flat = dict({M: {"move": [0, 0, -0.6 * h], "rot": [0, 6, 0]}}, **{n: [0, 12, 0] for n in wings})
            for f in self.feet:
                flat[f["name"]] = {"foot": [math.copysign(0.2 * h, f["foot"][0]), 0, 0]}
            death = {"keys": [[0, {}], [0.25, b(-0.12, 0.1, -8)], [0.7, flat], [1, flat]]}
        return {
            "idle": {"motions": [{"type": "bob", "amp": 0.03 * h}] + waves(5 if not fly else 10)},
            "walk": {"motions": walk},
            "attack": {"keys": strike}, "bite": {"keys": strike}, "heavy": {"keys": strike},
            "cast": {"keys": roar}, "summon": {"keys": roar}, "shoot": {"keys": roar},
            "roar": {"keys": roar, "motions": [{"type": "shake", "joints": [M], "axis": "z", "amp": 2, "during": [0.4, 0.9]}]},
            "enrage": {"keys": [[0, {}], [0.2, b(down, 0, 8)], [0.55, b(down, 0, 8)], [0.7, b(0.25, 0, -14)], [0.88, b(0.2, 0, -12)], [1, {}]],
                       "motions": [{"type": "shake", "joints": [M], "axis": "z", "amp": 4, "during": [0.15, 0.6]}]},
            "slam": {"keys": [[0, {}], [0.15, b(down, 0.1, -4)], [0.3, b(down, 0.1, -4)], [0.45, b(0.5, 0, -22)], [0.56, b(0.55, 0, -24)],
                              [0.7, b(down * 1.2, -0.15, 8)], [0.86, b(down * 1.1, -0.15, 8)], [1, {}]]},
            "hurt": {"keys": [[0, {}], [0.25, b(-0.08, 0.3, -10)], [0.6, b(-0.05, 0.2, -6)], [1, {}]]},
            "death": death,
        }


def compile_rig(spec: dict) -> dict:
    """spec -> rig; hatalıysa bütün sorunları birden içeren SkeletonError."""
    return _Compiler(spec).build()


def walk_speed(rig: dict) -> float:
    """Yerdeki ayağın döngü boyunca geriye aldığı yola göre hız (birim/sn); ayaksızda sabit."""
    a = rig["animations"]["walk"]
    cyc = sum(a["durations"])
    for m in a["motions"]:
        if m["type"] == "walk":
            return 2 * m["stride"] * m["cycles"] / cyc
    return 1.2 / cyc * 0.8


def default_anims(rig_spec: dict) -> list[str]:
    from . import ANIMS
    base = ["idle", "walk", "attack", "hurt", "death"]
    raw = rig_spec.get("animations")
    return base + [n for n in (raw if isinstance(raw, dict) else {}) if n not in base and (n in ANIMS or ANIM_NAME.match(str(n)))]
