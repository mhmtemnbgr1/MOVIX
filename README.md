<h1 align="center">◆ Movix 2</h1>

<p align="center">
  <b>Pixel-art game assets, designed by Claude in chat, drawn and checked on your own computer.</b><br>
  <sub>Piksel sanat oyun asset'leri: Claude sohbette tasarlar, Movix senin bilgisayarında çizer ve kontrol eder.</sub>
</p>

<p align="center">
  <img src="docs/img/v2/efekt_bomba_patlama.gif" width="128">
  <img src="docs/img/v2/efekt_simsek_carpma.gif" height="128">
  <img src="docs/img/v2/efekt_iyilesme.gif" width="128">
  <img src="docs/img/v2/efekt_kilic_izi.gif" width="128">
  <img src="docs/img/v2/efekt_buz_oku.gif" height="64">
</p>

<p align="center">
  <img alt="MCP only" src="https://img.shields.io/badge/Claude-MCP%20only-8A63D2">
  <img alt="No API key" src="https://img.shields.io/badge/API%20key-none-brightgreen">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-blue">
  <img alt="Blender optional" src="https://img.shields.io/badge/Blender-optional%20(3D%20chars)-orange">
  <img alt="Tools" src="https://img.shields.io/badge/MCP%20tools-39-informational">
  <img alt="Languages" src="https://img.shields.io/badge/Languages-EN%20%7C%20TR-purple">
</p>

<p align="center"><b>🇬🇧 English</b> &nbsp;·&nbsp; <a href="#-türkçe">🇹🇷 Türkçe</a></p>

---

# 🇬🇧 English

## What's new in 2.0

| | |
|---|---|
| 🔌 **MCP only, no API** | Movix never calls an AI model and costs nothing to run. You talk to Claude in your normal chat; Claude uses Movix's local MCP tools to draw. |
| 🎨 **Style profiles** | `measure_style` measures palette, outline, cell size and shading from any set of reference images and turns them into a reusable profile. The built-in `db16` profile locks everything to the 16-colour DawnBringer palette. |
| 👍 **Like / Fix feedback** | Every result in the window has **👍 Like** and **✏ Fix** buttons with a note. Claude reads them with `get_feedback`, redraws, and answers with `resolve_feedback`. |
| 🧬 **Variant families** | One drawing, many families: `fire`, `ice`, `poison`, `holy`, `shadow`, `elite`, `boss`. Works on single assets and on whole 8-direction character folders. |
| 🐺 **New body types** | Besides humanoids: `quadruped` (wolves, hounds), `flyer` (bats, birds) and `big` (ogres, brutes). Each has its own skeleton and animations. |
| 🏹 **New animations** | `shoot` (bow), `bite`, `heavy` (two-handed slam) and `summon`. |
| 🧱 **Autotiles** | 16-tile dual-grid sets (paths, walls, water) whose edges meet seamlessly in every combination. |
| 🖼 **Icon rules** | Checks for items and UI icons: light direction, edge contact, consistent size across a set. |
| ✅ **Built-in quality check** | Every result is checked (palette, outline, readability, animation timing). Claude gets a report with errors, warnings and an eye checklist, and fixes it before showing you. |

## Gallery

**Variant families**: same drawing, new colour family (top row is the original):

<p align="center">
  <img src="docs/img/v2/varyant_buz_oku.png" height="200">
  &nbsp;&nbsp;
  <img src="docs/img/v2/varyant_mezar_tasi.png" height="200">
</p>

**Body types**: quadruped, flyer, big. Every row is a facing direction (8 in total):

<p align="center">
  <img src="docs/img/v2/govdeler_onizleme.png" width="100%">
</p>

**New animations**: bow shot shown in 4 of its 8 directions. Bite, heavy attack and summon work the same way ([full sheet](docs/img/v2/anim_avci_yay_isirma_agir_cagirma.png)):

<p align="center">
  <img src="docs/img/v2/anim_yay_onizleme.png" width="70%">
</p>

**Autotiles**: left is the 16-tile set, right is a test map built from it:

<p align="center">
  <img src="docs/img/v2/autotile_toprak_yol.png" width="32%">
  <img src="docs/img/v2/autotile_mezarlik_duvari.png" width="32%">
  <img src="docs/img/v2/autotile_su.png" width="32%">
</p>

## How it works

```mermaid
flowchart LR
    U["You"] -- "chat" --> C["Claude<br>(Claude Code / Claude desktop)"]
    C -- "MCP tools" --> M["Movix<br>127.0.0.1, token-protected"]
    M --> D["Draw · animate · recolor<br>quality check"]
    D -- "preview + report" --> C
    D -- "live view" --> W["Movix window<br>👍 Like / ✏ Fix"]
    W -- "get_feedback" --> C
```

1. You ask Claude in chat, e.g. *"a 16 px ice arrow with fire and poison variants"*.
2. Claude writes a drawing recipe and calls Movix tools. Movix draws it, runs the quality check and returns a preview.
3. Claude looks at the preview, fixes what the report flags, and draws again.
4. The result shows up live in the Movix window. Press **👍** or **✏** with a note, and Claude picks it up next time.

Everything is drawn from recipes. Movix does **not** copy assets from other games: reference images are only *measured* (palette, size, outline) to match a style.

## Install

```powershell
winget install Python.Python.3.12
```

```powershell
git clone https://github.com/mhmtemnbgr1/MOVIX.git
```

```powershell
cd MOVIX; python -m pip install pillow
```

Connect Movix to Claude Code once (run it inside the `MOVIX` folder):

```powershell
claude mcp add movix --scope user -e "PYTHONPATH=$((Get-Location).Path)" -- python -m movix.pixel_mcp --stdio
```

Then start the window (optional, for the live view and feedback buttons):

```powershell
python -m movix.app
```

Now ask Claude for pixel art "with Movix". **Blender 4.2+** is only needed for 8-direction 3D-rigged characters (`create_character3d`).
Output goes to `Documents\Movix\` (characters, packs, autotiles, exports).

## Tools at a glance

| Area | Tools |
|---|---|
| Single assets | `asset_guide`, `create_blueprint`, `render_asset`, `check_asset`, `get_blueprint`, `make_variants` |
| Style | `measure_style`, `list_styles`, `export_cell_sheet`, `export_effect_sheet` |
| 8-direction characters | `character3d_guide`, `create_character3d`, `check_character3d`, `recolor_character3d` |
| Simple 4-direction characters | `pixel_guide`, `create_character`, `update_character`, `preview_animation`, … |
| Tiles and packs | `make_autotile`, `make_background`, `create_theme`, `pack_create` … `pack_export` |
| Feedback | `get_feedback`, `resolve_feedback` |

<details>
<summary><b>Tests, security and project layout</b></summary>

```powershell
python tests/run_tests.py
```

94 tests. They never call Claude; the Blender tests are skipped if Blender is not installed.

- The MCP server listens on `127.0.0.1` only and requires a random bearer token. The token is generated on first run and stored in your local settings.
- The repo contains no keys, tokens or personal paths.
- The old `claude -p` command-line mode is switched off (`CLI_DISABLED` in `movix/claude_runner.py`), so nothing runs without you in the chat.

| Path | Purpose |
|---|---|
| `movix/pixel_mcp.py` | MCP server (HTTP + stdio), 39 tools |
| `movix/pixel/` | Blueprint engine, styles, quality checks, recolor, autotile |
| `movix/blender3d/` | Own rig, poses and 8-direction sheets rendered in Blender |
| `movix/feedback.py` | Like / Fix notes shared between the window and Claude |
| `movix/app.py`, `movix/i18n.py` | Window (EN/TR) |

</details>

<details>
<summary><b>Earlier version (1.x): toy-style 3D bases</b></summary>

Version 1 mixed and repainted six CC0 toy-style characters in Blender. The assets and code are still in the repo (`assets/kaykit`, `movix/blender_side`).

<p align="center"><img src="docs/img/hepsi_yuru.gif" width="100%"></p>
<p align="center"><img src="docs/img/karistir_boya.png" width="100%"></p>

</details>

---

# 🇹🇷 Türkçe

## 2.0'da neler yeni?

| | |
|---|---|
| 🔌 **Yalnızca MCP, API yok** | Movix hiçbir yapay zekâ modelini çağırmaz, para harcamaz. Claude'la normal sohbetinde konuşursun; Claude çizmek için Movix'in yerel MCP araçlarını kullanır. |
| 🎨 **Tarz profilleri** | `measure_style` herhangi bir referans görsel setinden palet, dış çizgi, hücre boyu ve gölgelemeyi ölçer, tekrar kullanılabilir bir profile çevirir. Hazır `db16` profili her şeyi 16 renkli DawnBringer paletine kilitler. |
| 👍 **Beğen / Düzelt** | Penceredeki her sonucun altında notlu **👍 Beğendim** ve **✏ Düzelt** düğmeleri var. Claude bunları `get_feedback` ile okur, yeniden çizer ve `resolve_feedback` ile cevaplar. |
| 🧬 **Varyant aileleri** | Tek çizim, çok aile: `fire`, `ice`, `poison`, `holy`, `shadow`, `elite`, `boss`. Tek asset'lerde de, 8 yönlü karakter klasörlerinde de çalışır. |
| 🐺 **Yeni gövde tipleri** | İnsansıların yanında `quadruped` (kurt, tazı), `flyer` (yarasa, kuş) ve `big` (dev, iri yaratık). Her birinin kendi iskeleti ve animasyonları var. |
| 🏹 **Yeni animasyonlar** | `shoot` (yay), `bite` (ısırma), `heavy` (iki elle ağır vuruş) ve `summon` (çağırma). |
| 🧱 **Autotile** | Her kombinasyonda kenarları kusursuz birleşen 16 karolu çift ızgara setler (yol, duvar, su). |
| 🖼 **İkon kuralları** | Eşya ve arayüz ikonları için kontroller: ışık yönü, kenara değme, set içinde tutarlı boyut. |
| ✅ **Dahili kalite kontrolü** | Her sonuç kontrol edilir (palet, dış çizgi, okunurluk, animasyon zamanlaması). Claude hata, uyarı ve göz kontrol listesi içeren bir rapor alır, sana göstermeden önce düzeltir. |

Görseller ve akış şeması yukarıdaki İngilizce bölümdedir.

## Nasıl çalışır?

1. Claude'a sohbette istediğini yaz. Örn. *"16 px buz oku, ateş ve zehir varyantlarıyla"*.
2. Claude bir çizim tarifi yazar ve Movix araçlarını çağırır. Movix çizer, kalite kontrolünü yapar ve önizleme döndürür.
3. Claude önizlemeye bakar, raporun işaret ettiklerini düzeltir ve yeniden çizer.
4. Sonuç Movix penceresinde canlı görünür. Notla **👍** ya da **✏**'ya bas; Claude bir sonraki sefer okur.

Her şey tariften çizilir. Movix başka oyunların asset'lerini **kopyalamaz**: referans görseller yalnızca tarza uymak için *ölçülür* (palet, boyut, dış çizgi).

## Kurulum

```powershell
winget install Python.Python.3.12
```

```powershell
git clone https://github.com/mhmtemnbgr1/MOVIX.git
```

```powershell
cd MOVIX; python -m pip install pillow
```

Movix'i Claude Code'a bir kez bağla (`MOVIX` klasörünün içinde çalıştır):

```powershell
claude mcp add movix --scope user -e "PYTHONPATH=$((Get-Location).Path)" -- python -m movix.pixel_mcp --stdio
```

Pencereyi aç (isteğe bağlı; canlı görüntü ve geri bildirim düğmeleri için):

```powershell
python -m movix.app
```

Artık Claude'dan "Movix ile" piksel sanat iste. **Blender 4.2+** yalnızca 8 yönlü 3B iskeletli karakterler (`create_character3d`) için gerekir.
Çıktılar `Belgeler\Movix\` altına kaydedilir (karakterler, paketler, autotile'lar, dışa aktarımlar).

<details>
<summary><b>Testler ve güvenlik</b></summary>

```powershell
python tests/run_tests.py
```

94 test. Claude'u hiç çağırmazlar; Blender kurulu değilse Blender testleri atlanır.

- MCP sunucusu yalnızca `127.0.0.1`'de dinler ve rastgele bir token ister. Token ilk açılışta üretilir ve yerel ayarlarında saklanır.
- Repoda anahtar, token ya da kişisel dosya yolu yoktur.
- Eski `claude -p` komut satırı modu kapalıdır (`movix/claude_runner.py` içinde `CLI_DISABLED`), yani sen sohbette olmadan hiçbir şey çalışmaz.

</details>
