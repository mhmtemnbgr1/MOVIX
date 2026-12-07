# Movix

[Türkçe](README.tr.md)

Movix makes pixel art, animated characters, sound effects and music for games. You describe what you want to Claude in chat; Claude sends the design to Movix, and Movix draws or synthesises it on your computer.

No API key is needed. Movix never calls an AI model itself.

![Movix](docs/img/ui/live.png)

## Characters and bosses

Characters come with 8 directions and ready animations (idle, walk, attack, hit, death). Ready body types are humanoid, big, four-legged and flying. For anything else, such as a spider or a dragon, Claude writes a new skeleton on the spot. Bosses can be made at 64, 96 or 128 px.

<p align="center">
  <img src="docs/img/boss/red_dragon.gif" height="230">
  <img src="docs/img/boss/spider_queen.gif" height="230">
  <img src="docs/img/boss/stone_golem.gif" height="230">
</p>

![Characters and bosses](docs/img/ui/chars.png)

## Sound and music

Sound effects (shots, hits, explosions, coins, UI) and looping music, from retro to piano, guitar and orchestra. Everything is saved as WAV.

![Sound and music](docs/img/ui/sounds.png)

Movix can also write out a melody as solfège and sheet music:

![Solfège](docs/img/sound/solfege.png)

## Items, effects and tiles

Items, animated effects, colour variants, seamless tiles, backgrounds and asset packs.

<p align="center">
  <img src="docs/img/v2/efekt_bomba_patlama.gif" height="96">
  <img src="docs/img/v2/efekt_simsek_carpma.gif" height="96">
  <img src="docs/img/v2/efekt_iyilesme.gif" height="96">
  <img src="docs/img/v2/efekt_kilic_izi.gif" height="96">
  <img src="docs/img/v2/varyant_buz_oku.png" height="96">
</p>
<p align="center">
  <img src="docs/img/v2/autotile_toprak_yol.png" width="45%">
  <img src="docs/img/v2/autotile_su.png" width="45%">
</p>
<p align="center"><img src="docs/img/v2/govdeler_onizleme.png" width="90%"></p>
<p align="center"><img src="docs/img/v2/anim_yay_onizleme.png" width="60%"></p>

## Install

You need Windows, [Python 3.10+](https://www.python.org/downloads/), [Git](https://git-scm.com/) and Claude Code or the Claude desktop app. [Blender 4.2+](https://www.blender.org/download/) is only needed for 8-direction characters and bosses.

```powershell
git clone https://github.com/mhmtemnbgr1/MOVIX.git
```

```powershell
cd MOVIX
```

```powershell
python -m pip install pillow
```

Connect it to Claude Code (run this inside the `MOVIX` folder):

```powershell
claude mcp add movix --scope user -e "PYTHONPATH=$((Get-Location).Path)" -- python -m movix.pixel_mcp --stdio
```

Open the window (or double-click `Baslat.bat`):

```powershell
python -m movix
```

For the Claude desktop app, press **Connect Claude** in the window and copy the settings shown there. Restart Claude after connecting.

## Use

Ask Claude in chat, for example:

- "Draw a 16 px ice arrow with Movix, plus fire and poison variants"
- "Make a 96 px stone golem boss with Movix"
- "Make a calm main menu theme and a few hit sounds with Movix"

The result appears in the window. Press **Like** or **Fix** and leave a note; Claude reads your notes when you ask it to.

## Notes

- Files are saved to `Documents\Movix`.
- The window has English and Turkish.
- The local server only listens on `127.0.0.1` and uses a token created on your computer.
- Run the tests with `python tests/run_tests.py`.
