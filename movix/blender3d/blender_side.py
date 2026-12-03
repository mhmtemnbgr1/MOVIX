"""Blender içinde çalışır: Movix'in kendi gövdesi, iskeleti ve animasyonlarıyla karakteri kurar ve 8 yönden render alır.

Kullanım (Movix çağırır):  blender --background --factory-startup --python blender_side.py -- job.json
job.json: {"spec": {...}, "out": "klasör", "canvas": 64, "ppu": 16.0, "pitch": 30, "anims": {"idle": 4, "walk": 8}}

Dış kaynak yok: gövde basit parçalardan, iskelet boş nesnelerden (eklem) oluşur; her parça bir ekleme sıkıca bağlıdır
(32 px'te deri bükülmesi görünmez, sert parçalar en temiz pikseli verir). Animasyonlar burada kodla üretilir.
"""
import json
import math
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

DIRS = [("right", 90), ("front_right", 45), ("front", 0), ("front_left", -45),
        ("left", -90), ("back_left", -135), ("back", 180), ("back_right", 135)]


def hex_rgba(h):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]  # düz ışıkta birebir renk için
    return (*lin, 1.0)


# --- Sahne --------------------------------------------------------------------------------------------------------

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def joint(name, parent, loc):
    """İskeletin bir eklemi: boş nesne. Konum ebeveyne göre."""
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.empty_display_size = 0.05
    e.rotation_mode = "XYZ"
    if parent is not None:
        e.parent = parent
    e.location = loc
    return e


def part(name, shape, size, color, parent, offset=(0, 0, 0), rot=(0, 0, 0), segments=10, taper=1.0):
    """Gövde parçası: eklemin altında, ekleme göre konumlanır ve onunla döner.
    taper (kutu için): üst yüzün genişlik oranı; pelerin 0.6 = omuzda dar, etekte geniş."""
    sx, sy, sz = size
    if shape == "box":
        bpy.ops.mesh.primitive_cube_add(size=1)
        ob = bpy.context.active_object
        if taper != 1.0:
            for v in ob.data.vertices:
                if v.co.z > 0:
                    v.co.x *= taper
        ob.scale = (sx, sy, sz)
    elif shape == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=max(6, segments // 2), radius=0.5)
        ob = bpy.context.active_object
        ob.scale = (sx, sy, sz)
    elif shape == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=segments, radius=0.5, depth=1)
        ob = bpy.context.active_object
        ob.scale = (sx, sy, sz)
    elif shape == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=segments, radius1=0.5, radius2=0.0, depth=1)
        ob = bpy.context.active_object
        ob.scale = (sx, sy, sz)
    else:
        raise ValueError("unknown shape %r" % shape)
    ob.name = name
    ob.color = hex_rgba(color)
    ob.parent = parent
    ob.location = offset
    ob.rotation_euler = [math.radians(a) for a in rot]
    return ob


# --- Gövde ve iskelet ---------------------------------------------------------------------------------------------

def build_humanoid(spec):
    """Kendi insan gövdemiz. Ölçüler metre; ~1.8 m boy. spec.body oranları ölçekler, spec.colors renkleri verir."""
    b = {"height": 1.0, "head": 1.0, "shoulders": 1.0, "belly": 1.0, "arms": 1.0, "legs": 1.0}
    b.update(spec.get("body") or {})
    c = {"skin": "#d2aa99", "hair": "#442434", "torso": "#d04648", "arms": None, "hands": None, "legs": "#30346d",
         "boots": "#854c30", "belt": "#854c30"}
    c.update(spec.get("colors") or {})
    c["arms"] = c["arms"] or c["torso"]
    c["hands"] = c["hands"] or c["skin"]

    # Oyunun karakterleri gibi "chibi" oranlar: iri baş (~boyun 1/3'ü), geniş gövde, kısa bacak. ~1.65 birim boy.
    k = b["height"]
    leg = 0.27 * b["legs"] * k          # uyluk = baldır boyu
    sw = 0.25 * b["shoulders"] * k      # omuz yarı genişliği
    arm = b["arms"] * k
    hip_h = 2 * leg + 0.04 * k

    J = {}
    J["root"] = joint("root", None, (0, 0, 0))
    J["hips"] = joint("hips", J["root"], (0, 0, hip_h))
    J["spine"] = joint("spine", J["hips"], (0, 0, 0.06 * k))
    J["chest"] = joint("chest", J["spine"], (0, 0, 0.20 * k))
    J["neck"] = joint("neck", J["chest"], (0, 0, 0.15 * k))
    J["head"] = joint("head", J["neck"], (0, 0, 0.02 * k))
    for s, x in (("L", 1), ("R", -1)):
        J["shoulder." + s] = joint("shoulder." + s, J["chest"], (x * sw, 0, 0.10 * k))
        J["elbow." + s] = joint("elbow." + s, J["shoulder." + s], (0, 0, -0.19 * arm))
        J["thigh." + s] = joint("thigh." + s, J["hips"], (x * 0.12 * k, 0, -0.02 * k))
        J["knee." + s] = joint("knee." + s, J["thigh." + s], (0, 0, -leg))
        J["ankle." + s] = joint("ankle." + s, J["knee." + s], (0, 0, -leg + 0.05 * k))

    hs = 0.60 * b["head"] * k
    P = []
    P.append(part("pelvis", "box", (0.40 * k, 0.26 * k, 0.16 * k), c["legs"], J["hips"], (0, 0, 0.0)))
    P.append(part("belt", "box", (0.42 * k, 0.28 * k, 0.06 * k), c["belt"], J["hips"], (0, 0, 0.08 * k)))
    P.append(part("torso", "box", (2 * sw * 0.92, 0.30 * k * b["belly"], 0.34 * k), c["torso"], J["spine"], (0, 0, 0.16 * k)))
    P.append(part("head", "sphere", (hs, hs * 0.92, hs), c["skin"], J["head"], (0, 0, hs * 0.48), segments=14))
    hair = spec.get("hair", "short")
    if hair == "slick":
        # Geriye taranmış saç: alından geriye yatık kapak, ensede dolgu, alında sivri uç (kont, soylu, kötü adam)
        P.append(part("hair", "sphere", (hs * 1.06, hs * 1.08, hs * 0.6), c["hair"], J["head"], (0, 0.14 * hs, hs * 0.9),
                      (-26, 0, 0), segments=14))
        P.append(part("hair_nape", "sphere", (hs * 0.96, hs * 0.6, hs * 0.7), c["hair"], J["head"], (0, 0.26 * hs, hs * 0.56),
                      segments=12))
        P.append(part("hair_peak", "cone", (hs * 0.26, hs * 0.12, hs * 0.22), c["hair"], J["head"], (0, -0.44 * hs, hs * 0.80),
                      (180, 0, 0), segments=4))
    if hair in ("short", "long"):
        P.append(part("hair", "sphere", (hs * 1.08, hs * 1.04, hs * 0.66), c["hair"], J["head"], (0, 0.07 * hs, hs * 0.84),
                      segments=14))
    # Gözler: 32 px'te birer piksel; yüz okunurluğunu bunlar verir
    eye = c.get("eyes", "#140c1c")
    for x in (1, -1):
        P.append(part("eye", "box", (0.10 * hs, 0.06 * hs, 0.16 * hs), eye, J["head"], (x * 0.17 * hs, -0.45 * hs, hs * 0.46)))
    if hair == "long":
        P.append(part("hair_back", "box", (hs * 0.9, hs * 0.3, hs * 0.85), c["hair"], J["head"], (0, 0.2 * hs, hs * 0.25)))
    for s, x in (("L", 1), ("R", -1)):
        P.append(part("upperarm." + s, "box", (0.13 * k, 0.13 * k, 0.21 * arm), c["arms"], J["shoulder." + s], (0, 0, -0.08 * arm)))
        P.append(part("forearm." + s, "box", (0.12 * k, 0.12 * k, 0.17 * arm), c["arms"], J["elbow." + s], (0, 0, -0.07 * arm)))
        P.append(part("hand." + s, "box", (0.12 * k, 0.12 * k, 0.09 * k), c["hands"], J["elbow." + s], (0, 0, -0.19 * arm)))
        P.append(part("thigh_m." + s, "box", (0.17 * k, 0.18 * k, leg), c["legs"], J["thigh." + s], (0, 0, -leg / 2)))
        P.append(part("shin." + s, "box", (0.15 * k, 0.16 * k, leg * 0.8), c["legs"], J["knee." + s], (0, 0, -leg * 0.35)))
        P.append(part("boot." + s, "box", (0.17 * k, 0.26 * k, 0.12 * k), c["boots"], J["ankle." + s], (0, -0.04 * k, -0.02 * k)))
    # Ek parçalar: Claude istediği her şeyi takar (kask, boynuz, pelerin, silah, kalkan...)
    SWAY.clear()
    for i, a in enumerate(spec.get("parts") or []):
        j = J.get(a.get("joint", "chest"))
        if j is None:
            continue
        size = tuple(a.get("size", (0.1, 0.1, 0.1)))
        off = tuple(a.get("offset", (0, 0, 0)))
        if a.get("sway"):
            # Sallanan parça (pelerin, kuyruk, etek): üst kenarındaki bir eklemden asılı, hareketi gecikmeyle izler
            sj = joint("sway%d" % i, j, (off[0], off[1], off[2] + size[2] / 2))
            J["sway%d" % i] = sj
            SWAY.append((sj, float(a["sway"])))
            j, off = sj, (0, 0, -size[2] / 2)
        P.append(part("extra%d_%s" % (i, a.get("name", "")), a.get("shape", "box"), size,
                      a.get("color", "#8595a1"), j, off, tuple(a.get("rot", (0, 0, 0))),
                      int(a.get("segments", 10)), float(a.get("taper", 1.0))))
    return J, P


SWAY = []   # (eklem, genlik derece): sallanan parçalar


def apply_sway(name, t):
    """İkincil hareket: + genlik parçanın altını ARKAYA savurur. Yürürken pelerin geriye açılır, saldırıda vuruşla
    savrulur, hasarda gövde geri giderken öne sallanır, ölümde gövdenin altında kalır."""
    name = SWAY_AS.get(name, name)
    for j, amp in SWAY:
        if name == "walk":
            a = amp * (0.55 + 0.45 * abs(math.sin(2 * math.pi * t)))
        elif name == "idle":
            a = amp * 0.12 * (1 + math.sin(2 * math.pi * t - 1.0))
        elif name == "attack":
            a = amp * keys(t, [(0, 0.1), (0.30, -0.2), (0.45, 0.2), (0.70, 0.9), (1.0, 0.2)])
        elif name == "cast":
            a = amp * keys(t, [(0, 0.1), (0.35, 0.3), (0.55, 0.7), (1.0, 0.1)])
        elif name == "hurt":
            a = amp * keys(t, [(0, 0), (0.25, 0.25), (0.6, 0.45), (1.0, 0)])
        elif name == "death":
            a = amp * keys(t, [(0, 0), (0.3, 0.4), (0.75, 0.15), (1.0, 0.1)])
        else:
            a = 0.0
        j.rotation_euler.x = math.radians(a)


# --- Animasyonlar (bizim kütüphanemiz) ----------------------------------------------------------------------------

def rest(J):
    for name, j in J.items():
        if name != "root":      # kök: bakış yönü, pozla sıfırlanmaz
            j.rotation_euler = (0, 0, 0)
    J["hips"].location.x = 0
    J["hips"].location.y = 0
    J["hips"].location.z = J["hips"]["base_z"]


# Eksen notu: karakter -Y'ye (kameraya) bakar. Bir eklemin X dönüşü +θ: aşağı sarkan uzuv ARKAYA (+Y) gider,
# dik duran gövde ise ÖNE (-Y) eğilir. Y dönüşü +θ: aşağı sarkan uzuv -X'e gider (sol kol için içe).

def R(j, x=None, y=None, z=None):
    e = j.rotation_euler
    if x is not None:
        e.x = math.radians(x)
    if y is not None:
        e.y = math.radians(y)
    if z is not None:
        e.z = math.radians(z)


def ease(a):
    return a * a * (3 - 2 * a)


def keys(t, ks):
    """Anahtar pozlar arasında yumuşak geçiş: ks = [(zaman 0-1, değer), ...]."""
    if t <= ks[0][0]:
        return ks[0][1]
    for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
        if t <= t1:
            u = ease((t - t0) / (t1 - t0)) if t1 > t0 else 1.0
            return v0 + (v1 - v0) * u
    return ks[-1][1]


def arms_out(J, deg):
    R(J["shoulder.L"], y=-deg)
    R(J["shoulder.R"], y=deg)


def pose_idle(J, t, p):
    """Bekleme: nefes (gövde hafif iner kalkar, göğüs genişler), kollar hafif sallanır."""
    rest(J)
    s = math.sin(2 * math.pi * t)
    J["hips"].location.z += -0.012 * (1 - s) * p.get("breath", 1.0)
    R(J["chest"], x=-2 * s)
    R(J["head"], x=2 * s)
    arms_out(J, 6 + 2 * s)
    R(J["elbow.L"], x=-12)
    R(J["elbow.R"], x=-12)


def pose_walk(J, t, p):
    """Yürüme: bacaklar ve kollar karşılıklı sallanır, öne giden dizin bükülür, gövde temas anında iner ve geçişte
    yükselir. p: stride (adım açısı), bounce (sekme), lean (öne eğilme), arm (kol sallama)."""
    rest(J)
    stride = p.get("stride", 32.0)
    arm = p.get("arm", 26.0)
    ph = 2 * math.pi * t
    J["hips"].location.z += p.get("bounce", 0.035) * math.cos(2 * ph)
    R(J["spine"], x=p.get("lean", 4.0))
    R(J["chest"], z=5 * math.sin(ph))
    R(J["hips"], z=-6 * math.sin(ph))
    for side in ("L", "R"):
        phase = ph if side == "L" else ph + math.pi
        swing = stride * math.sin(phase)                    # + : bacak öne
        lift = max(0.0, math.cos(phase))                    # öne giderken diz bükülür
        R(J["thigh." + side], x=-swing)
        R(J["knee." + side], x=55 * lift)
        R(J["ankle." + side], x=-15 * lift + 0.3 * swing)
        R(J["shoulder." + side], x=arm * math.sin(phase), y=(-5 if side == "L" else 5))  # kol, bacağın tersine
        R(J["elbow." + side], x=-18 - 12 * max(0.0, -math.sin(phase)))


def pose_attack(J, t, p):
    """Kılıç / pençe saldırısı (sağ kol): hazırlık (kol geri ve yukarı, gövde geri burulur) -> hızlı vuruş (kol öne
    ve aşağı, gövde öne atılır, öne adım) -> toparlanma. Vuruş karesi kısa tutulur (zamanlama tablosunda)."""
    rest(J)
    arm = keys(t, [(0, 20), (0.30, 150), (0.45, -70), (0.70, -55), (1.0, 10)])
    twist = keys(t, [(0, 0), (0.30, -25), (0.45, 30), (0.70, 22), (1.0, 0)])
    lean = keys(t, [(0, 2), (0.30, -6), (0.45, 14), (0.70, 10), (1.0, 2)])
    step = keys(t, [(0, 0), (0.30, -0.03), (0.45, -0.07), (1.0, 0)])
    R(J["shoulder.R"], x=arm, y=8)
    R(J["elbow.R"], x=keys(t, [(0, -20), (0.30, -60), (0.45, -5), (1.0, -20)]))
    R(J["shoulder.L"], x=keys(t, [(0, 0), (0.30, -30), (0.45, 25), (1.0, 0)]), y=-12)
    R(J["elbow.L"], x=-30)
    R(J["chest"], z=twist)
    R(J["spine"], x=lean)
    J["hips"].location.y = step
    J["hips"].location.z += keys(t, [(0, 0), (0.30, 0.01), (0.45, -0.04), (1.0, 0)])
    R(J["thigh.L"], x=keys(t, [(0, 0), (0.45, -28), (1.0, 0)]))
    R(J["knee.L"], x=keys(t, [(0, 0), (0.45, 25), (1.0, 0)]))
    R(J["thigh.R"], x=keys(t, [(0, 0), (0.45, 18), (1.0, 0)]))


def pose_cast(J, t, p):
    """Büyü: iki kol öne ve yukarı kalkar, gövde hafif geri, sonra öne itme ve dinlenme."""
    rest(J)
    arm = keys(t, [(0, 0), (0.35, -150), (0.55, -95), (0.8, -90), (1.0, 0)])
    for side, sg in (("L", 1), ("R", -1)):
        R(J["shoulder." + side], x=arm, y=-sg * keys(t, [(0, 6), (0.35, 20), (0.55, 4), (1.0, 6)]))
        R(J["elbow." + side], x=keys(t, [(0, -12), (0.35, -25), (0.55, 0), (1.0, -12)]))
    R(J["spine"], x=keys(t, [(0, 0), (0.35, -8), (0.55, 8), (1.0, 0)]))
    R(J["head"], x=keys(t, [(0, 0), (0.35, -10), (0.55, 4), (1.0, 0)]))
    J["hips"].location.z += keys(t, [(0, 0), (0.35, 0.02), (0.55, -0.03), (1.0, 0)])


def pose_hurt(J, t, p):
    """Hasar: darbeyle gövde ve baş geriye savrulur, kollar açılır, geri itilir; sonra toparlanır."""
    rest(J)
    k = keys(t, [(0, 0), (0.25, 1), (0.6, 0.7), (1.0, 0)])
    R(J["spine"], x=-16 * k)
    R(J["head"], x=-14 * k)
    arms_out(J, 6 + 28 * k)
    R(J["shoulder.L"], x=-20 * k)
    R(J["shoulder.R"], x=-20 * k)
    R(J["elbow.L"], x=-12 - 25 * k)
    R(J["elbow.R"], x=-12 - 25 * k)
    J["hips"].location.y = 0.08 * k
    J["hips"].location.z -= 0.03 * k
    R(J["knee.L"], x=18 * k)
    R(J["knee.R"], x=18 * k)
    R(J["thigh.L"], x=-12 * k)
    R(J["thigh.R"], x=-12 * k)


def pose_death(J, t, p):
    """Ölüm: önce sendeler (dizler bükülür), sonra sırt üstü yere yığılır; son kare yerde yatar (döngüsüz)."""
    rest(J)
    fall = keys(t, [(0, 0), (0.25, 0.05), (0.75, 1.0), (1.0, 1.0)])
    sag = keys(t, [(0, 0), (0.25, 1), (0.6, 0.6), (1.0, 0.2)])
    base = J["hips"]["base_z"]
    R(J["hips"], x=-85 * fall)
    J["hips"].location.z = base - (base - 0.16) * fall - 0.05 * sag * (1 - fall)
    J["hips"].location.y = 0.25 * fall
    R(J["knee.L"], x=50 * sag)
    R(J["knee.R"], x=40 * sag)
    R(J["thigh.L"], x=-40 * sag)
    R(J["thigh.R"], x=-30 * sag)
    R(J["head"], x=-20 * fall)
    # Kollar: sendelerken açılır, yerde gövdenin yanına düşer (T pozu değil); sağ el göğse yakın
    arms_out(J, 10 + 30 * sag * (1 - fall) + 14 * fall)
    R(J["shoulder.L"], x=-25 * sag * (1 - fall) + 8 * fall)
    R(J["shoulder.R"], x=-20 * sag * (1 - fall) - 25 * fall)
    R(J["elbow.R"], x=-10 * fall)
    R(J["elbow.L"], x=-15 * fall)


def pose_shoot(J, t, p):
    """Yay atışı: sol kol yayı öne uzatır, gövde yana döner, sağ el kirişi çeneye çeker, bırakınca hafif geri teper.
    Yay sol ele (elbow.L) takılır."""
    rest(J)
    R(J["shoulder.L"], x=keys(t, [(0, -10), (0.25, -85), (0.8, -85), (1.0, -35)]), y=-4)
    R(J["elbow.L"], x=keys(t, [(0, -12), (0.25, -4), (1.0, -10)]))
    R(J["shoulder.R"], x=keys(t, [(0, -10), (0.25, -85), (0.55, -82), (0.65, -78), (1.0, -30)]), y=-10)
    R(J["elbow.R"], x=keys(t, [(0, -12), (0.25, -30), (0.55, -125), (0.62, -20), (1.0, -15)]))
    R(J["chest"], z=keys(t, [(0, 0), (0.25, -28), (0.8, -28), (1.0, -8)]))
    R(J["head"], z=keys(t, [(0, 0), (0.25, 22), (0.8, 22), (1.0, 6)]))
    R(J["spine"], x=keys(t, [(0, 0), (0.55, 2), (0.65, -5), (1.0, 0)]))
    R(J["thigh.L"], x=keys(t, [(0, 0), (0.25, -14), (0.8, -14), (1.0, 0)]))
    R(J["thigh.R"], x=keys(t, [(0, 0), (0.25, 10), (0.8, 10), (1.0, 0)]))


def pose_bite(J, t, p):
    """Isırma: geri çekilip öne atılır, gövde ve baş öne iner (zombi, gulyabani, kurt adam), kollar kavrar."""
    rest(J)
    lean = keys(t, [(0, 0), (0.35, -8), (0.55, 30), (0.75, 24), (1.0, 0)])
    R(J["spine"], x=lean)
    R(J["head"], x=keys(t, [(0, 0), (0.35, -14), (0.55, 16), (0.75, 12), (1.0, 0)]))
    J["hips"].location.y = keys(t, [(0, 0), (0.35, 0.04), (0.55, -0.12), (0.75, -0.1), (1.0, 0)])
    J["hips"].location.z += keys(t, [(0, 0), (0.35, -0.02), (0.55, -0.05), (1.0, 0)])
    grab = keys(t, [(0, 0), (0.35, 0.5), (0.55, 1), (0.75, 0.9), (1.0, 0)])
    arms_out(J, 8 + 18 * grab)
    R(J["shoulder.L"], x=-75 * grab)
    R(J["shoulder.R"], x=-75 * grab)
    R(J["elbow.L"], x=-12 - 30 * grab)
    R(J["elbow.R"], x=-12 - 30 * grab)
    R(J["thigh.L"], x=keys(t, [(0, 0), (0.55, -30), (1.0, 0)]))
    R(J["knee.L"], x=keys(t, [(0, 0), (0.55, 30), (1.0, 0)]))
    R(J["thigh.R"], x=keys(t, [(0, 0), (0.55, 16), (1.0, 0)]))


def pose_heavy(J, t, p):
    """İki elle ağır vuruş (balta, çekiç, büyük kılıç): iki kol başın üstüne kalkar, gövde geriye gerilir, sonra
    çömelerek yere indirir; vuruş karesi kısa, toparlanma uzun. Silah sağ ele (elbow.R) takılır."""
    rest(J)
    arm = keys(t, [(0, -20), (0.35, -185), (0.5, -55), (0.7, -45), (1.0, -15)])
    crouch = keys(t, [(0, 0), (0.35, -0.2), (0.5, 1), (0.7, 0.9), (1.0, 0)])
    for side in ("L", "R"):
        R(J["shoulder." + side], x=arm, y=(8 if side == "L" else -8))     # eller ortada, sapı birlikte tutar
        R(J["elbow." + side], x=keys(t, [(0, -20), (0.35, -35), (0.5, -4), (1.0, -20)]))
    R(J["spine"], x=keys(t, [(0, 0), (0.35, -12), (0.5, 22), (0.7, 18), (1.0, 0)]))
    R(J["head"], x=keys(t, [(0, 0), (0.35, -8), (0.5, 8), (1.0, 0)]))
    J["hips"].location.z += -0.07 * max(0.0, crouch) + 0.02 * max(0.0, -crouch) * 5
    J["hips"].location.y = keys(t, [(0, 0), (0.5, -0.06), (1.0, 0)])
    c = max(0.0, crouch)
    R(J["thigh.L"], x=-34 * c)
    R(J["knee.L"], x=50 * c)
    R(J["thigh.R"], x=-10 * c)
    R(J["knee.R"], x=40 * c)


def pose_summon(J, t, p):
    """Çağırma: kollar yanlardan yukarı açılır, baş geriye, gövde hafif yükselir; sonra eller yere vurulur (iskelet,
    yarasa sürüsü çağırma). Son kare toparlanır."""
    rest(J)
    up = keys(t, [(0, 0), (0.4, 1), (0.6, 1), (0.75, 0), (1.0, 0)])
    slam = keys(t, [(0, 0), (0.6, 0), (0.75, 1), (0.88, 1), (1.0, 0.3)])
    arms_out(J, 8 + 62 * up + 18 * slam)
    R(J["shoulder.L"], x=-45 * up - 55 * slam, y=-(8 + 62 * up + 18 * slam))
    R(J["shoulder.R"], x=-45 * up - 55 * slam, y=(8 + 62 * up + 18 * slam))
    R(J["elbow.L"], x=-12 - 10 * up)
    R(J["elbow.R"], x=-12 - 10 * up)
    R(J["head"], x=-16 * up + 10 * slam)
    R(J["spine"], x=-8 * up + 28 * slam)
    J["hips"].location.z += 0.03 * up - 0.09 * slam
    R(J["thigh.L"], x=-30 * slam)
    R(J["knee.L"], x=55 * slam)
    R(J["thigh.R"], x=-20 * slam)
    R(J["knee.R"], x=45 * slam)


LOOPING = {"idle", "walk"}
ANIMS = {"idle": pose_idle, "walk": pose_walk, "attack": pose_attack, "cast": pose_cast, "hurt": pose_hurt,
         "death": pose_death, "shoot": pose_shoot, "bite": pose_bite, "heavy": pose_heavy, "summon": pose_summon}


# --- Diğer gövde tipleri ------------------------------------------------------------------------------------------
# body_type: humanoid (varsayılan) | big (iri insansı: dev, ogre, golem) | quadruped (kurt, köpek, ayı, at) |
# flyer (yarasa, kuş, uçan göz). Hepsi aynı kamera ve oyun biçimiyle render edilir; animasyon adları aynıdır.

BIG_BODY = {"height": 1.45, "head": 0.85, "shoulders": 1.35, "belly": 1.3, "arms": 1.15, "legs": 1.0}


def _extra_parts(spec, J, P):
    SWAY.clear()
    for i, a in enumerate(spec.get("parts") or []):
        j = J.get(a.get("joint", "chest"))
        if j is None:
            continue
        size = tuple(a.get("size", (0.1, 0.1, 0.1)))
        off = tuple(a.get("offset", (0, 0, 0)))
        if a.get("sway"):
            sj = joint("sway%d" % i, j, (off[0], off[1], off[2] + size[2] / 2))
            J["sway%d" % i] = sj
            SWAY.append((sj, float(a["sway"])))
            j, off = sj, (0, 0, -size[2] / 2)
        P.append(part("extra%d_%s" % (i, a.get("name", "")), a.get("shape", "box"), size,
                      a.get("color", "#8595a1"), j, off, tuple(a.get("rot", (0, 0, 0))),
                      int(a.get("segments", 10)), float(a.get("taper", 1.0))))


def build_quadruped(spec):
    """Dört ayaklı: gövde yatay (-Y öne), önde boyun ve baş (burun, kulak), dört bacak, kuyruk.
    Eklemler: root, hips (gövde ortası), spine, chest (ön gövde), neck, head, shoulder.L/R + elbow.L/R (ön bacak, diz),
    thigh.L/R + knee.L/R (arka bacak), tail."""
    b = {"height": 1.0, "head": 1.0, "length": 1.0, "belly": 1.0, "legs": 1.0, "neck": 1.0}
    b.update(spec.get("body") or {})
    c = {"fur": "#854c30", "belly": None, "legs": None, "paws": "#442434", "ears": None, "eyes": "#140c1c",
         "nose": "#140c1c", "tail": None, "mane": None}
    c.update(spec.get("colors") or {})
    for k_ in ("belly", "legs", "ears", "tail", "mane"):
        c[k_] = c[k_] or c["fur"]
    k = b["height"]
    L = 0.5 * b["length"] * k          # gövdenin yarı boyu
    leg = 0.21 * b["legs"] * k
    hip_h = 2 * leg + 0.06 * k
    J = {}
    J["root"] = joint("root", None, (0, 0, 0))
    J["hips"] = joint("hips", J["root"], (0, 0, hip_h))
    J["spine"] = joint("spine", J["hips"], (0, 0, 0))
    J["chest"] = joint("chest", J["spine"], (0, -L * 0.7, 0.02 * k))
    J["neck"] = joint("neck", J["chest"], (0, -0.08 * k, 0.12 * k))
    J["head"] = joint("head", J["neck"], (0, -0.12 * k * b["neck"], 0.16 * k * b["neck"]))
    J["tail"] = joint("tail", J["spine"], (0, L * 0.95, 0.08 * k))
    for s, x in (("L", 1), ("R", -1)):
        J["shoulder." + s] = joint("shoulder." + s, J["chest"], (x * 0.16 * k, 0.02 * k, -0.06 * k))
        J["elbow." + s] = joint("elbow." + s, J["shoulder." + s], (0, 0, -leg))
        J["thigh." + s] = joint("thigh." + s, J["spine"], (x * 0.15 * k, L * 0.7, -0.04 * k))
        J["knee." + s] = joint("knee." + s, J["thigh." + s], (0, 0, -leg))
    hs = 0.48 * b["head"] * k
    P = []
    bw = 0.42 * b["belly"] * k
    P.append(part("body", "box", (bw, 2 * L, 0.30 * b["belly"] * k), c["fur"], J["spine"], (0, 0, 0)))
    P.append(part("belly", "box", (bw * 0.8, 2 * L * 0.8, 0.06 * k), c["belly"], J["spine"], (0, 0, -0.15 * b["belly"] * k)))
    P.append(part("chest_m", "sphere", (bw * 1.15, 0.36 * k, 0.36 * b["belly"] * k), c["mane"], J["chest"], (0, 0.02 * k, 0.02 * k),
                  segments=12))
    P.append(part("neck_m", "box", (0.18 * k, 0.16 * k, 0.24 * k * b["neck"]), c["fur"], J["neck"], (0, -0.05 * k, 0.06 * k),
                  (-35, 0, 0)))
    P.append(part("head", "sphere", (hs, hs * 1.05, hs * 0.9), c["fur"], J["head"], (0, 0, 0.04 * k), segments=12))
    P.append(part("snout", "box", (hs * 0.48, hs * 0.62, hs * 0.38), c["fur"], J["head"], (0, -hs * 0.62, -0.03 * k)))
    P.append(part("nose", "box", (hs * 0.22, hs * 0.12, hs * 0.16), c["nose"], J["head"], (0, -hs * 0.95, 0.0)))
    for x in (1, -1):
        P.append(part("ear", "cone", (hs * 0.36, hs * 0.2, hs * 0.52), c["ears"], J["head"], (x * hs * 0.28, hs * 0.1, hs * 0.5),
                      (0, x * -12, 0), segments=4))
        P.append(part("eye", "box", (hs * 0.14, hs * 0.08, hs * 0.14), c["eyes"], J["head"], (x * hs * 0.24, -hs * 0.44, hs * 0.14)))
    for s in ("L", "R"):
        for top, low in (("shoulder." + s, "elbow." + s), ("thigh." + s, "knee." + s)):
            P.append(part("leg_u", "box", (0.12 * k, 0.13 * k, leg * 1.05), c["legs"], J[top], (0, 0, -leg / 2)))
            P.append(part("leg_l", "box", (0.10 * k, 0.11 * k, leg), c["legs"], J[low], (0, 0, -leg / 2 + 0.02 * k)))
            P.append(part("paw", "box", (0.13 * k, 0.17 * k, 0.06 * k), c["paws"], J[low], (0, -0.03 * k, -leg + 0.03 * k)))
    tl = 0.42 * float(spec.get("tail_length", 1.0)) * k
    if tl > 0.01:
        P.append(part("tail_m", "box", (0.09 * k, tl, 0.09 * k), c["tail"], J["tail"], (0, tl / 2, 0), taper=1.0))
    _extra_parts(spec, J, P)
    return J, P


def build_flyer(spec):
    """Uçan: yuvarlak gövde havada süzülür (hover yüksekliği), iki kanat (wing.L/R + wing_tip.L/R), küçük bacaklar.
    Pivot yine yerdedir: oyun gölgeyi oraya çizer, karakter gölgenin üstünde uçar."""
    b = {"height": 1.0, "head": 1.0, "body": 1.0, "wings": 1.0, "hover": 1.0, "legs": 1.0}
    b.update(spec.get("body") or {})
    c = {"body": "#442434", "belly": None, "head": None, "wings": "#4e4a4e", "membrane": None, "eyes": "#d04648",
         "legs": "#140c1c", "beak": None, "ears": None}
    c.update(spec.get("colors") or {})
    c["belly"] = c["belly"] or c["body"]
    c["head"] = c["head"] or c["body"]
    c["membrane"] = c["membrane"] or c["wings"]
    c["ears"] = c["ears"] or c["head"]
    k = b["height"]
    J = {}
    J["root"] = joint("root", None, (0, 0, 0))
    J["hips"] = joint("hips", J["root"], (0, 0, 0.75 * b["hover"] * k))
    J["spine"] = joint("spine", J["hips"], (0, 0, 0))
    J["chest"] = joint("chest", J["spine"], (0, 0, 0.12 * k))
    J["neck"] = joint("neck", J["chest"], (0, 0, 0.10 * k))
    J["head"] = joint("head", J["neck"], (0, -0.02 * k, 0.04 * k))
    ws = b["wings"] * k
    for s, x in (("L", 1), ("R", -1)):
        J["wing." + s] = joint("wing." + s, J["chest"], (x * 0.14 * k, 0.06 * k, 0.02 * k))
        J["wing_tip." + s] = joint("wing_tip." + s, J["wing." + s], (x * 0.36 * ws, 0, 0))
        J["thigh." + s] = joint("thigh." + s, J["hips"], (x * 0.08 * k, 0, -0.14 * k))
        # insansı eklem adları da var: parçalar (silah, taç) aynı adlarla takılabilsin
        J["shoulder." + s] = J["wing." + s]
        J["elbow." + s] = J["wing_tip." + s]
        J["knee." + s] = J["thigh." + s]
    bs = 0.46 * b["body"] * k
    hs = 0.42 * b["head"] * k
    P = []
    P.append(part("body", "sphere", (bs, bs * 0.9, bs * 1.15), c["body"], J["spine"], (0, 0, 0.04 * k), segments=12))
    P.append(part("belly", "sphere", (bs * 0.7, bs * 0.4, bs * 0.8), c["belly"], J["spine"], (0, -bs * 0.32, 0.02 * k), segments=10))
    P.append(part("head", "sphere", (hs, hs, hs * 0.92), c["head"], J["head"], (0, 0, hs * 0.45), segments=12))
    for x in (1, -1):
        P.append(part("eye", "box", (hs * 0.16, hs * 0.08, hs * 0.16), c["eyes"], J["head"], (x * hs * 0.2, -hs * 0.45, hs * 0.5)))
        if spec.get("ears", True):
            P.append(part("ear", "cone", (hs * 0.32, hs * 0.16, hs * 0.5), c["ears"], J["head"], (x * hs * 0.3, 0, hs * 0.95),
                          (0, x * -15, 0), segments=4))
    if c["beak"]:
        P.append(part("beak", "cone", (hs * 0.3, hs * 0.3, hs * 0.45), c["beak"], J["head"], (0, -hs * 0.58, hs * 0.38),
                      (90, 0, 0), segments=4))
    for s, x in (("L", 1), ("R", -1)):
        P.append(part("wing_in", "box", (0.38 * ws, 0.05 * k, 0.40 * k), c["membrane"], J["wing." + s], (x * 0.18 * ws, 0, -0.06 * k),
                      taper=0.75))
        P.append(part("wing_out", "box", (0.40 * ws, 0.04 * k, 0.34 * k), c["membrane"], J["wing_tip." + s],
                      (x * 0.18 * ws, 0, -0.08 * k), taper=0.45))
        P.append(part("wing_bone", "box", (0.76 * ws, 0.06 * k, 0.05 * k), c["wings"], J["wing." + s], (x * 0.38 * ws, 0, 0.08 * k)))
        P.append(part("foot", "box", (0.05 * k, 0.05 * k, 0.14 * b["legs"] * k), c["legs"], J["thigh." + s], (0, 0, -0.06 * k)))
    _extra_parts(spec, J, P)
    return J, P


def flap(J, deg, fold=0.0):
    """Kanat çırpma: + yukarı. fold: uç kanadı içe katlar (0-1)."""
    R(J["wing.L"], y=-deg)
    R(J["wing.R"], y=deg)
    R(J["wing_tip.L"], y=-0.5 * deg + 70 * fold)
    R(J["wing_tip.R"], y=0.5 * deg - 70 * fold)


# Dört ayaklı pozları. X dönüşü +θ: sarkan bacak ARKAYA; yatay gövdede (spine) +θ öne eğilir (burun aşağı).

def q_idle(J, t, p):
    rest(J)
    s = math.sin(2 * math.pi * t)
    J["hips"].location.z += -0.01 * (1 - s)
    R(J["neck"], x=3 * s)
    R(J["tail"], z=18 * s, x=-8)


def q_walk(J, t, p):
    """Tırıs: çapraz bacak çiftleri birlikte (sol ön + sağ arka); kaldırılan bacağın dizi bükülür, baş ve gövde sekmeli."""
    rest(J)
    stride = p.get("stride", 28.0)
    ph = 2 * math.pi * t
    J["hips"].location.z += p.get("bounce", 0.025) * math.cos(2 * ph)
    R(J["neck"], x=4 * math.cos(2 * ph))
    R(J["tail"], z=14 * math.sin(ph), x=-10)
    for leg, phase in (("shoulder.L", ph), ("thigh.R", ph), ("shoulder.R", ph + math.pi), ("thigh.L", ph + math.pi)):
        swing = stride * math.sin(phase)
        lift = max(0.0, math.cos(phase))
        R(J[leg], x=-swing)
        low = leg.replace("shoulder", "elbow").replace("thigh", "knee")
        R(J[low], x=50 * lift if leg.startswith("shoulder") else 40 * lift)


def q_attack(J, t, p):
    """Atılıp ısırma: geri çekilip çömelir, öne fırlar (ön bacaklar uzanır, baş öne ve aşağı), toparlanır."""
    rest(J)
    lunge = keys(t, [(0, 0), (0.3, -0.4), (0.5, 1), (0.7, 0.85), (1.0, 0)])
    J["hips"].location.y = -0.16 * max(0.0, lunge) + 0.05 * max(0.0, -lunge) * 2.5
    J["hips"].location.z += -0.05 * max(0.0, -lunge) * 2.5 + 0.03 * max(0.0, lunge)
    R(J["spine"], x=keys(t, [(0, 0), (0.3, -6), (0.5, 8), (1.0, 0)]))
    R(J["neck"], x=keys(t, [(0, 0), (0.3, -18), (0.5, 26), (0.7, 20), (1.0, 0)]))
    R(J["head"], x=keys(t, [(0, 0), (0.3, -10), (0.5, 12), (1.0, 0)]))
    for s in ("L", "R"):
        R(J["shoulder." + s], x=keys(t, [(0, 0), (0.3, 14), (0.5, -42), (0.7, -30), (1.0, 0)]))
        R(J["elbow." + s], x=keys(t, [(0, 0), (0.3, 30), (0.5, 8), (1.0, 0)]))
        R(J["thigh." + s], x=keys(t, [(0, 0), (0.3, -20), (0.5, 34), (0.7, 20), (1.0, 0)]))
        R(J["knee." + s], x=keys(t, [(0, 0), (0.3, 36), (0.5, 0), (1.0, 0)]))
    R(J["tail"], x=keys(t, [(0, -10), (0.3, -30), (0.5, 10), (1.0, -10)]))


def q_howl(J, t, p):
    """Uluma / çağırma: ön gövde kalkar, baş yukarı, sonra iner."""
    rest(J)
    up = keys(t, [(0, 0), (0.35, 1), (0.75, 1), (1.0, 0)])
    R(J["spine"], x=-14 * up)
    R(J["neck"], x=-40 * up)
    R(J["head"], x=-20 * up)
    J["hips"].location.z += 0.03 * up
    for s in ("L", "R"):
        R(J["thigh." + s], x=14 * up)
        R(J["shoulder." + s], x=10 * up)
    R(J["tail"], x=-25 * up)


def q_hurt(J, t, p):
    rest(J)
    k = keys(t, [(0, 0), (0.25, 1), (0.6, 0.7), (1.0, 0)])
    J["hips"].location.y = 0.08 * k
    J["hips"].location.z -= 0.03 * k
    R(J["spine"], x=-8 * k)
    R(J["neck"], x=-24 * k)
    for s in ("L", "R"):
        R(J["shoulder." + s], x=-18 * k)
        R(J["thigh." + s], x=14 * k)
        R(J["knee." + s], x=20 * k)
    R(J["tail"], x=20 * k)


def q_death(J, t, p):
    """Ölüm: sendeler, yan yatar (gövde ekseni etrafında devrilir), bacaklar kaskatı uzanır."""
    rest(J)
    fall = keys(t, [(0, 0), (0.25, 0.05), (0.75, 1.0), (1.0, 1.0)])
    sag = keys(t, [(0, 0), (0.25, 1), (0.6, 0.5), (1.0, 0)])
    base = J["hips"]["base_z"]
    R(J["hips"], y=88 * fall)
    J["hips"].location.z = base - (base - 0.17) * fall - 0.05 * sag * (1 - fall)
    R(J["neck"], x=12 * sag - 10 * fall)
    for s in ("L", "R"):
        R(J["shoulder." + s], x=-10 * fall, y=12 * fall)
        R(J["thigh." + s], x=14 * fall, y=12 * fall)
        R(J["elbow." + s], x=30 * sag)
        R(J["knee." + s], x=30 * sag)
    R(J["tail"], x=0)


# Uçan pozları

def f_idle(J, t, p):
    rest(J)
    s = math.sin(2 * math.pi * t)
    J["hips"].location.z += 0.05 * s
    flap(J, 38 * s - 6)
    R(J["spine"], x=4)


def f_walk(J, t, p):
    """Uçuş: daha hızlı ve geniş çırpma, gövde öne eğik, çırpışla hafif iner kalkar."""
    rest(J)
    s = math.sin(2 * math.pi * 2 * t)
    J["hips"].location.z += 0.06 * s
    flap(J, 48 * s - 4, fold=max(0.0, -s) * 0.4)
    R(J["spine"], x=p.get("lean", 14.0))
    R(J["head"], x=-8)


def f_attack(J, t, p):
    """Dalış: yükselir ve kanatlar yukarı, sonra öne ve aşağı dalar (kanatlar geride katlı), geri süzülür."""
    rest(J)
    dive = keys(t, [(0, 0), (0.3, -0.5), (0.5, 1), (0.7, 0.8), (1.0, 0)])
    J["hips"].location.y = -0.22 * max(0.0, dive)
    J["hips"].location.z += 0.1 * max(0.0, -dive) * 2 - 0.2 * max(0.0, dive)
    R(J["spine"], x=keys(t, [(0, 4), (0.3, -10), (0.5, 34), (0.7, 26), (1.0, 4)]))
    R(J["head"], x=keys(t, [(0, 0), (0.5, -16), (1.0, 0)]))
    flap(J, keys(t, [(0, 0), (0.3, 60), (0.5, -10), (0.7, -5), (1.0, 10)]),
         fold=keys(t, [(0, 0), (0.3, 0), (0.5, 0.8), (0.7, 0.6), (1.0, 0)]))


def f_cast(J, t, p):
    rest(J)
    up = keys(t, [(0, 0), (0.35, 1), (0.6, 1), (1.0, 0)])
    J["hips"].location.z += 0.08 * up
    flap(J, 70 * up - 10 * (1 - up))
    R(J["head"], x=-20 * up)
    R(J["spine"], x=-10 * up)


def f_hurt(J, t, p):
    rest(J)
    k = keys(t, [(0, 0), (0.25, 1), (0.6, 0.7), (1.0, 0)])
    J["hips"].location.y = 0.1 * k
    J["hips"].location.z -= 0.06 * k
    R(J["spine"], x=-20 * k)
    R(J["head"], x=-16 * k)
    flap(J, -20 * k + 10, fold=0.6 * k)


def f_death(J, t, p):
    """Ölüm: kanatlar çöker, yere düşer ve sırt üstü yatar, kanatlar yere serili."""
    rest(J)
    fall = keys(t, [(0, 0), (0.2, 0.08), (0.75, 1.0), (1.0, 1.0)])
    base = J["hips"]["base_z"]
    J["hips"].location.z = base - (base - 0.16) * fall
    R(J["hips"], x=-80 * fall)
    # kanatlar gövdeye katlanır: yerde yatan yarasa yandan bakınca yassı kalsın
    flap(J, keys(t, [(0, 20), (0.2, 50), (0.6, -40), (1.0, -55)]), fold=keys(t, [(0, 0), (0.6, 0.8), (1.0, 1.0)]))
    R(J["head"], x=-20 * fall)


H_POSES = None   # aşağıda ANIMS'ten sonra doldurulur
Q_POSES = {"idle": q_idle, "walk": q_walk, "attack": q_attack, "bite": q_attack, "heavy": q_attack, "shoot": q_howl,
           "cast": q_howl, "summon": q_howl, "hurt": q_hurt, "death": q_death}
F_POSES = {"idle": f_idle, "walk": f_walk, "attack": f_attack, "bite": f_attack, "heavy": f_attack, "shoot": f_cast,
           "cast": f_cast, "summon": f_cast, "hurt": f_hurt, "death": f_death}
SWAY_AS = {"shoot": "cast", "summon": "cast", "bite": "attack", "heavy": "attack"}


BODIES = {"humanoid": (None, ANIMS), "big": (None, ANIMS), "quadruped": (build_quadruped, Q_POSES),
          "flyer": (build_flyer, F_POSES)}


def build(spec):
    """Gövde tipine göre kurulum; (eklemler, parçalar, pozlar)."""
    bt = spec.get("body_type", "humanoid")
    if bt not in BODIES:
        bt = "humanoid"
    if bt == "big":
        spec = dict(spec, body=dict(BIG_BODY, **(spec.get("body") or {})))
    builder, poses = BODIES[bt]
    J, P = (builder or build_humanoid)(spec)
    return J, P, poses


# --- Kamera ve render ---------------------------------------------------------------------------------------------

def setup_render(canvas, ppu, pitch, target_z):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.render_aa = "OFF"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "OBJECT"
    sc.display.shading.show_object_outline = False
    sc.display.shading.show_specular_highlight = False
    sc.display.shading.show_cavity = False
    sc.display.shading.single_color = (1.0, 1.0, 1.0)
    sc.display.shading.studiolight_rotate_z = math.radians(-35)   # ışık sol üstten
    sc.render.film_transparent = True
    sc.render.resolution_x = canvas
    sc.render.resolution_y = canvas
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = canvas / ppu
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    el = math.radians(pitch)
    d = 20.0
    cam.location = (0, -d * math.cos(el), target_z + d * math.sin(el))
    cam.rotation_euler = (math.radians(90 - pitch), 0, 0)
    sc.camera = cam
    return cam


def main():
    job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
    spec = job["spec"]
    out = job["out"]
    canvas = int(job.get("canvas", 64))
    ppu = float(job.get("ppu", 18.0))
    pitch = float(job.get("pitch", 30.0))
    reset()
    J, _parts, poses = build(spec)
    J["hips"]["base_z"] = J["hips"].location.z
    bt = spec.get("body_type", "humanoid")
    hk = float((spec.get("body") or {}).get("height", BIG_BODY["height"] if bt == "big" else 1.0))
    target_z = (0.55 if bt == "quadruped" else 0.85) * hk
    cam = setup_render(canvas, ppu, pitch, target_z)
    sc = bpy.context.scene
    # Ayak noktası (pivot): dünya merkezinin görüntüdeki pikseli
    bpy.context.view_layer.update()
    v = world_to_camera_view(sc, cam, Vector((0, 0, 0)))
    meta = {"canvas": canvas, "pivot": [v.x * canvas, (1 - v.y) * canvas], "anims": {}}
    params = spec.get("anim_params") or {}
    for name, frames in (job.get("anims") or {"idle": 4, "walk": 8}).items():
        fn = poses.get(name) or poses["attack"]
        meta["anims"][name] = {"frames": frames, "files": []}
        for di, (dname, ang) in enumerate(DIRS):
            J["root"].rotation_euler.z = math.radians(ang)
            row = []
            for f in range(frames):
                t = f / frames if name in LOOPING else f / max(1, frames - 1)   # tek seferlikler son pozda biter
                fn(J, t, params.get(name, {}))
                apply_sway(name, t)
                bpy.context.view_layer.update()
                base = "%s/%s_%d_%d" % (out, name, di, f)
                for pass_name, light, ctype in (("col", "FLAT", "OBJECT"), ("lit", "STUDIO", "SINGLE")):
                    sc.display.shading.light = light
                    sc.display.shading.color_type = ctype
                    sc.render.filepath = base + "_" + pass_name + ".png"
                    bpy.ops.render.render(write_still=True)
                row.append(base)
            meta["anims"][name]["files"].append(row)
    json.dump(meta, open(out + "/render_meta.json", "w", encoding="utf-8"), indent=1)
    print("MOVIX_DONE")


if __name__ == "__main__":
    main()
