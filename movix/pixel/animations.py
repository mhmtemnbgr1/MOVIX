"""İskelet animasyonları: her kare, kemik başına (açı, dx, dy) verir.

Açı derece; pozitif açı aşağı sarkan bir uzvun ucunu İLERİ (sağa) götürür, dik duran gövdeyi GERİ yatırır.
Kemikler: root, torso, head, arm_n, arm_f, thigh_n, thigh_f, shin_n, shin_f, cape, weapon.
"""
from __future__ import annotations


def _frames(n: int, **tracks) -> list[dict]:
    out = [{} for _ in range(n)]
    for bone, vals in tracks.items():
        for i, v in enumerate(vals):
            out[i][bone] = v if isinstance(v, tuple) else (v, 0, 0)
    return out


def _shift(vals: list, k: int) -> list:
    return vals[k:] + vals[:k]


def idle() -> list[dict]:
    return _frames(4, torso=[(0, 0, 0), (0, 0, 0), (0, 0, 1), (0, 0, 1)], cape=[-2, -3, -5, -3])


def walk() -> list[dict]:
    t = [22, 12, 0, -12, -22, -8, 10, 18]
    s = [0, 0, 0, -5, -15, -40, -30, -10]
    return _frames(8, thigh_n=t, shin_n=s, thigh_f=_shift(t, 4), shin_f=_shift(s, 4),
                   arm_n=[-v * 0.8 for v in t], arm_f=[v * 0.8 for v in t],
                   torso=[(0, 0, v) for v in (0, 0, -1, 0, 0, 0, -1, 0)],
                   cape=[-8, -10, -14, -10, -8, -10, -14, -10])


def run() -> list[dict]:
    t = [38, 15, -15, -38, -10, 22]
    s = [-10, 0, 0, -30, -75, -55]
    return _frames(6, thigh_n=t, shin_n=s, thigh_f=_shift(t, 3), shin_f=_shift(s, 3),
                   arm_n=[-v * 1.1 for v in t], arm_f=[v * 1.1 for v in t],
                   torso=[-10] * 6, head=[6] * 6,
                   root=[(0, 0, v) for v in (0, -1, -1, 0, -1, -1)],
                   cape=[-30, -36, -40, -30, -36, -40])


def jump() -> list[dict]:
    return _frames(
        6,
        root=[(0, 0, 1), (0, 0, -3), (0, 0, -7), (0, 0, -9), (0, 0, -5), (0, 0, 1)],
        torso=[-10, 0, 0, 0, 0, -10],
        thigh_n=[35, -5, 30, 35, 10, 35], shin_n=[-60, 0, -50, -60, -20, -60],
        thigh_f=[35, -5, 10, 15, 0, 35], shin_f=[-60, 0, -40, -50, -10, -60],
        arm_n=[-40, 150, 160, 120, 90, -20], arm_f=[-40, 140, 150, 110, 80, -20],
        cape=[-5, -5, -25, -35, -45, -10],
    )


def attack() -> list[dict]:
    return _frames(
        6,
        arm_n=[0, 140, 165, 70, 30, 10],
        arm_f=[0, -20, -25, 30, 20, 0],
        torso=[0, 8, 10, -12, -8, -3],
        root=[(0, 0, 0), (0, -1, 0), (0, -1, 0), (0, 1, 0), (0, 1, 0), (0, 0, 0)],
        thigh_n=[0, -5, -5, 25, 20, 10], shin_n=[0, 0, 0, -10, -10, 0],
        thigh_f=[0, 10, 10, -15, -15, -5],
        cape=[-5, -2, 0, -25, -20, -10],
    )


def hurt() -> list[dict]:
    return _frames(
        3,
        root=[(0, -1, 0), (0, -2, 0), (0, -1, 0)],
        torso=[10, 16, 6], head=[10, 14, 5],
        arm_n=[30, 45, 20], arm_f=[25, 40, 15],
        thigh_n=[10, 15, 5], thigh_f=[-5, -5, 0],
        cape=[10, 15, 5],
    )


# --- Önden / arkadan (kemikler: arm_l, arm_r, thigh_l, thigh_r, shin_l, shin_r) -----------------------

def walk_frontback() -> list[dict]:
    """Klasik 4 kare: dur, sol adım, dur, sağ adım. Adım atan bacak dizden kalkar, kollar ters sallanır."""
    up = [(0, 0, v) for v in (0, -1, 0, 0)]
    return _frames(
        4,
        thigh_l=up, shin_l=up,
        thigh_r=_shift(up, 2), shin_r=_shift(up, 2),
        torso=[(0, 0, v) for v in (0, -1, 0, -1)],
        arm_l=[(0, 0, v) for v in (0, 1, 0, -1)],
        arm_r=[(0, 0, v) for v in (0, -1, 0, 1)],
        cape=[(0, v, 0) for v in (0, 1, 0, -1)],
    )


def idle_frontback() -> list[dict]:
    return _frames(4, torso=[(0, 0, 0), (0, 0, 0), (0, 0, 1), (0, 0, 1)])


def _dy(*vals) -> list:
    return [(0, 0, v) for v in vals]


def run_frontback() -> list[dict]:
    """Yürümeden hızlı ve abartılı: bacak 3 px kalkar, kısa havada kalma, kollar 2 px pompalar."""
    thigh = _dy(0, -1, 0, 0)
    shin = _dy(0, -2, 0, 0)
    return _frames(
        4,
        thigh_l=thigh, shin_l=shin, thigh_r=_shift(thigh, 2), shin_r=_shift(shin, 2),
        root=_dy(0, -1, 0, -1),
        torso=_dy(0, -1, 0, -1),
        arm_l=_dy(0, 2, 0, -2), arm_r=_dy(0, -2, 0, 2),
        cape=[(0, v, 1) for v in (0, 1, 0, -1)],
    )


def jump_frontback() -> list[dict]:
    """Çömel, sıçra, yüksel, tepe, düş, yere in. Kollar yanlardan yukarı açılır."""
    up = [0, -100, -115, -100, -70, 10]   # kafanın üstünü kapatmasın diye yana-yukarı
    return _frames(
        6,
        root=_dy(0, -3, -7, -9, -5, 0),
        torso=_dy(2, 0, 0, 0, 0, 2),
        thigh_l=_dy(1, 0, -1, -1, 0, 1), thigh_r=_dy(1, 0, -1, -1, 0, 1),
        shin_l=_dy(0, 0, -1, -2, -1, 0), shin_r=_dy(0, 0, -1, -2, -1, 0),
        arm_l=up, arm_r=[-v for v in up],
        cape=_dy(0, 1, 2, 2, 0, 0),
    )


def attack_frontback(back: bool) -> list[dict]:
    """Silah kolu dışarıdan yukarı kalkar, sonra gövdenin önünden çapraz iner.
    Önden bakışta silah ekranın solundaki kolda (arm_l), arkadan bakışta sağdakinde (arm_r)."""
    swing = [0, -70, -95, 20, 40, 10]     # yandan kaldır, önden çapraz indir
    other = [0, 15, 20, -10, -15, 0]
    sign = -1 if back else 1
    weapon_arm, free_arm = ("arm_r", "arm_l") if back else ("arm_l", "arm_r")
    return _frames(
        6,
        **{weapon_arm: [v * sign for v in swing], free_arm: [v * sign for v in other]},
        torso=_dy(0, -1, -1, 1, 1, 0),
        cape=[(0, v * sign, 0) for v in (0, 1, 1, -1, -1, 0)],
    )


def hurt_frontback() -> list[dict]:
    """Darbe: gövde ezilir, kollar iki yana açılır, kafa sarsılır."""
    return _frames(
        3,
        torso=_dy(1, 2, 1),
        head=[(4, 0, 0), (-4, 0, 0), (2, 0, 0)],
        arm_l=[-30, -45, -20], arm_r=[30, 45, 20],
        shin_l=_dy(0, -1, 0), shin_r=_dy(0, -1, 0),
    )


# ad -> (kare üretici, kare süresi ms, görünüm). Yan görünüm animasyonları sağa bakar; dışa aktarımda
# her biri için _right ve aynalanmış _left sürümü yazılır.
ANIMATIONS = {
    "idle": (idle, 180, "side"),
    "walk": (walk, 110, "side"),
    "run": (run, 90, "side"),
    "jump": (jump, 110, "side"),
    "attack": (attack, 80, "side"),
    "hurt": (hurt, 120, "side"),
    "idle_down": (idle_frontback, 180, "front"),
    "walk_down": (walk_frontback, 160, "front"),
    "run_down": (run_frontback, 100, "front"),
    "jump_down": (jump_frontback, 110, "front"),
    "attack_down": (lambda: attack_frontback(False), 80, "front"),
    "hurt_down": (hurt_frontback, 120, "front"),
    "idle_up": (idle_frontback, 180, "back"),
    "walk_up": (walk_frontback, 160, "back"),
    "run_up": (run_frontback, 100, "back"),
    "jump_up": (jump_frontback, 110, "back"),
    "attack_up": (lambda: attack_frontback(True), 80, "back"),
    "hurt_up": (hurt_frontback, 120, "back"),
}


# === Hayvanlar ====================================================================================
# Kemik adları animals.py ile aynıdır. Yan görünüm sağa bakar. Slime animasyonları ölçek kullanır: (açı, dx, dy, sx, sy).

def _sc(*pairs) -> list:
    """(sx, sy, dy) üçlülerinden ölçek pozları."""
    return [(0, 0, dy, sx, sy) for sx, sy, dy in pairs]


# --- Dört ayaklı: yan -------------------------------------------------------------------------------

def q_idle() -> list[dict]:
    return _frames(4, body=_dy(0, 0, 1, 1), tail=[0, 8, 15, 8], head=[0, 0, -3, -3])


def q_walk() -> list[dict]:
    t = [20, 12, 0, -12, -20, -8, 10, 16]
    s = [0, 0, 0, -5, -15, -35, -25, -8]
    return _frames(8, f_near=t, f_near_low=s, b_far=t, b_far_low=s,
                   f_far=_shift(t, 4), f_far_low=_shift(s, 4), b_near=_shift(t, 4), b_near_low=_shift(s, 4),
                   body=_dy(0, 0, -1, 0, 0, 0, -1, 0), head=_dy(0, 1, 0, 0, 0, 1, 0, 0),
                   tail=[5, 10, 5, 0, -5, -10, -5, 0])


def q_run() -> list[dict]:
    f = [40, 15, -20, -40, -15, 20]
    s = [-10, 0, 0, -40, -70, -40]
    return _frames(6, f_near=f, f_far=_shift(f, 1), f_near_low=s, f_far_low=_shift(s, 1),
                   b_near=_shift(f, 3), b_far=_shift(f, 4), b_near_low=_shift(s, 3), b_far_low=_shift(s, 4),
                   body=[-5, 0, 5, 5, 0, -5], root=_dy(0, -1, -2, -1, 0, 0), tail=[20, 25, 30, 25, 20, 15], head=[5, 0, -5, -5, 0, 5])


def q_jump() -> list[dict]:
    return _frames(6, root=_dy(1, -3, -7, -9, -5, 1), body=[0, 12, 8, 0, -12, 0],
                   f_near=[0, -30, 60, 70, 30, 0], f_far=[0, -25, 55, 65, 25, 0],
                   f_near_low=[0, 0, -60, -70, -20, 0], f_far_low=[0, 0, -60, -70, -20, 0],
                   b_near=[0, -40, -60, -30, 10, 0], b_far=[0, -35, -55, -25, 10, 0],
                   b_near_low=[0, 20, 30, 20, 0, 0], b_far_low=[0, 20, 30, 20, 0, 0], tail=[0, -10, -20, -25, -10, 0])


def q_attack() -> list[dict]:
    return _frames(6, root=[(0, d, 0) for d in (0, -1, -1, 3, 2, 0)], body=[0, 5, 8, -6, -4, 0],
                   head=[0, 15, 20, -20, -10, 0], f_near=[0, -10, -10, 25, 15, 0], f_far=[0, -5, -5, 20, 10, 0],
                   tail=[0, 15, 20, -10, -5, 0])


def q_hurt() -> list[dict]:
    return _frames(3, root=[(0, d, 0) for d in (-1, -2, -1)], body=[6, 10, 4], head=[10, 15, 5], tail=[-20, -25, -10])


# --- Dört ayaklı: ön / arka (bacaklar: f_l, f_r, b_l, b_r) -----------------------------------------------

def q_walk_fb() -> list[dict]:
    up = _dy(0, -1, 0, 0)
    return _frames(4, f_l=up, f_l_low=up, b_r=up, b_r_low=up, f_r=_shift(up, 2), f_r_low=_shift(up, 2),
                   b_l=_shift(up, 2), b_l_low=_shift(up, 2), body=_dy(0, -1, 0, -1), tail=[0, 10, 0, -10])


def q_idle_fb() -> list[dict]:
    return _frames(4, body=_dy(0, 0, 1, 1), tail=[0, 8, 0, -8])


def q_run_fb() -> list[dict]:
    up = _dy(0, -2, 0, 0)
    return _frames(4, f_l=up, f_r=up, b_l=_shift(up, 2), b_r=_shift(up, 2), root=_dy(0, -1, 0, -1),
                   body=_dy(0, -1, 0, -1), tail=[0, 15, 0, -15])


def q_jump_fb() -> list[dict]:
    tuck = _dy(0, 0, -2, -2, -1, 0)
    return _frames(6, root=_dy(1, -3, -7, -9, -5, 1), body=_dy(1, 0, 0, 0, 0, 1),
                   f_l=tuck, f_r=tuck, b_l=tuck, b_r=tuck, tail=[0, 10, 20, 20, 10, 0])


def q_attack_fb() -> list[dict]:
    return _frames(6, head=_dy(0, -1, -1, 2, 1, 0), body=_dy(0, 0, 0, 1, 1, 0), f_l=_dy(0, -1, -1, 0, 0, 0),
                   f_r=_dy(0, -1, -1, 0, 0, 0), tail=[0, 10, 15, -10, -5, 0])


def q_hurt_fb() -> list[dict]:
    return _frames(3, root=[(0, d, 0) for d in (-1, 1, -1)], head=[8, -8, 4], body=_dy(1, 1, 0))


# --- Kuş -----------------------------------------------------------------------------------------------

def b_idle() -> list[dict]:
    return _frames(4, head=[(0, 0, 0), (0, 0, 0), (0, 0, 1), (0, 0, 0)], tail=[0, 6, 0, -6])


def b_walk() -> list[dict]:
    t = [15, 8, 0, -8, -15, -8, 0, 8]
    return _frames(8, leg_n=t, leg_f=_shift(t, 4), root=_dy(0, -1, 0, 0, 0, -1, 0, 0),
                   head=[(0, d, 0) for d in (1, 0, -1, 0, 1, 0, -1, 0)], tail=[0, 5, 0, -5, 0, 5, 0, -5])


def b_run() -> list[dict]:
    hop = [0, 20, 25, 20, 0, 0]
    return _frames(6, root=_dy(0, -2, -3, -2, 0, 0), leg_n=hop, leg_f=hop, wing_n=[0, -20, -30, -20, 0, 0],
                   wing_f=[0, -20, -30, -20, 0, 0], head=[(0, 1, 0)] * 6, tail=[0, 10, 15, 10, 0, 0])


def b_jump() -> list[dict]:
    flap = [0, -70, 30, -70, 30, 0]
    return _frames(6, root=_dy(0, -3, -6, -8, -5, 0), wing_n=flap, wing_f=flap, leg_n=[0, 30, 40, 40, 20, 0],
                   leg_f=[0, 30, 40, 40, 20, 0], tail=[0, -10, 10, -10, 10, 0])


def b_attack() -> list[dict]:
    return _frames(6, head=[0, 10, 15, -30, -20, 0], root=[(0, d, 0) for d in (0, -1, -1, 2, 1, 0)],
                   wing_n=[0, -20, -30, 0, 0, 0], body=[0, 5, 8, -10, -5, 0])


def b_hurt() -> list[dict]:
    return _frames(3, root=[(0, d, 0) for d in (-1, -2, -1)], wing_n=[-30, -45, -15], wing_f=[-30, -45, -15],
                   head=[10, 15, 5], tail=[15, 20, 5])


def b_idle_fb() -> list[dict]:
    return _frames(4, head=_dy(0, 0, 1, 0), wing_l=[0, -5, 0, 0], wing_r=[0, 5, 0, 0])


def b_walk_fb() -> list[dict]:
    up = _dy(0, -1, 0, 0)
    return _frames(4, leg_l=up, leg_r=_shift(up, 2), body=_dy(0, -1, 0, -1), wing_l=[0, -8, 0, -8], wing_r=[0, 8, 0, 8])


def b_run_fb() -> list[dict]:
    return _frames(4, root=_dy(0, -2, -3, -1), leg_l=_dy(0, -1, -1, 0), leg_r=_dy(0, -1, -1, 0),
                   wing_l=[0, -25, -35, -10], wing_r=[0, 25, 35, 10])


def b_jump_fb() -> list[dict]:
    flap = [0, -80, 10, -80, 10, 0]
    return _frames(6, root=_dy(0, -3, -6, -8, -5, 0), wing_l=flap, wing_r=[-v for v in flap],
                   leg_l=_dy(0, -1, -2, -2, -1, 0), leg_r=_dy(0, -1, -2, -2, -1, 0))


def b_attack_fb() -> list[dict]:
    return _frames(6, head=_dy(0, -1, -1, 2, 2, 0), body=_dy(0, 0, 0, 1, 1, 0), wing_l=[0, -30, -40, 0, 0, 0],
                   wing_r=[0, 30, 40, 0, 0, 0])


def b_hurt_fb() -> list[dict]:
    return _frames(3, root=[(0, d, 0) for d in (-1, 1, -1)], wing_l=[-40, -50, -20], wing_r=[40, 50, 20], head=[8, -8, 4])


# --- Slime (ezilip uzama) ---------------------------------------------------------------------------------

def s_idle() -> list[dict]:
    return _frames(4, body=_sc((1, 1, 0), (1.04, 0.95, 0), (1.08, 0.9, 0), (1.04, 0.95, 0)))


def s_walk() -> list[dict]:
    return _frames(8, body=_sc((1.15, 0.85, 0), (1, 1, 0), (0.9, 1.15, 0), (0.85, 1.2, 0), (0.9, 1.1, 0), (1, 1, 0),
                               (1.1, 0.9, 0), (1.15, 0.85, 0)),
                   root=_dy(0, 0, -1, -2, -2, -1, 0, 0))


def s_run() -> list[dict]:
    return _frames(6, body=_sc((1.25, 0.75, 0), (0.85, 1.2, 0), (0.8, 1.3, 0), (0.9, 1.1, 0), (1.1, 0.9, 0), (1.25, 0.75, 0)),
                   root=_dy(0, -2, -4, -3, -1, 0))


def s_jump() -> list[dict]:
    return _frames(6, body=_sc((1.3, 0.7, 0), (0.8, 1.35, 0), (0.85, 1.2, 0), (1, 1, 0), (0.9, 1.15, 0), (1.3, 0.7, 0)),
                   root=_dy(0, -4, -9, -10, -5, 0))


def s_attack() -> list[dict]:
    return _frames(6, body=[(0, dx, 0, sx, sy) for dx, sx, sy in
                            ((0, 1, 1), (-1, 0.85, 1.15), (-2, 0.8, 1.2), (3, 1.35, 0.8), (2, 1.2, 0.9), (0, 1, 1))])


def s_attack_fb() -> list[dict]:
    return _frames(6, body=[(0, 0, dy, s, s) for dy, s in ((0, 1), (0, 0.9), (0, 0.85), (1, 1.25), (1, 1.15), (0, 1))])


def s_hurt() -> list[dict]:
    return _frames(3, body=[(0, dx, 0, sx, sy) for dx, sx, sy in ((-1, 1.2, 0.8), (1, 1.3, 0.7), (-1, 1.1, 0.9))])


def _set(side: dict, fb: dict) -> dict:
    """Yan + ön/arka animasyonlarından ANIMATIONS biçiminde bir set kurar."""
    out = {}
    for name, (fn, ms) in side.items():
        out[name] = (fn, ms, "side")
    for name, (fn, ms) in fb.items():
        out[name + "_down"] = (fn, ms, "front")
        out[name + "_up"] = (fn, ms, "back")
    return out


ANIMAL_ANIMATIONS = {
    "quadruped": _set(
        {"idle": (q_idle, 180), "walk": (q_walk, 100), "run": (q_run, 80), "jump": (q_jump, 100), "attack": (q_attack, 80),
         "hurt": (q_hurt, 120)},
        {"idle": (q_idle_fb, 180), "walk": (q_walk_fb, 150), "run": (q_run_fb, 100), "jump": (q_jump_fb, 100),
         "attack": (q_attack_fb, 80), "hurt": (q_hurt_fb, 120)}),
    "bird": _set(
        {"idle": (b_idle, 200), "walk": (b_walk, 100), "run": (b_run, 80), "jump": (b_jump, 90), "attack": (b_attack, 80),
         "hurt": (b_hurt, 120)},
        {"idle": (b_idle_fb, 200), "walk": (b_walk_fb, 140), "run": (b_run_fb, 90), "jump": (b_jump_fb, 90),
         "attack": (b_attack_fb, 80), "hurt": (b_hurt_fb, 120)}),
    "slime": _set(
        {"idle": (s_idle, 160), "walk": (s_walk, 100), "run": (s_run, 80), "jump": (s_jump, 100), "attack": (s_attack, 80),
         "hurt": (s_hurt, 120)},
        {"idle": (s_idle, 160), "walk": (s_walk, 100), "run": (s_run, 80), "jump": (s_jump, 100), "attack": (s_attack_fb, 80),
         "hurt": (s_hurt, 120)}),
}


def animations_for(spec: dict) -> dict:
    """Tarifin vücut şablonuna göre animasyon seti (insan ya da hayvan türü)."""
    animal = (spec or {}).get("animal")
    if isinstance(animal, dict) and animal.get("type") in ANIMAL_ANIMATIONS:
        return ANIMAL_ANIMATIONS[animal["type"]]
    return ANIMATIONS
