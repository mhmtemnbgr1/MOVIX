# Movix

[English](README.md)

Movix oyunlar için piksel çizim, animasyonlu karakter, ses efekti ve müzik üretir. Ne istediğini sohbette Claude'a yazarsın; Claude tasarımı Movix'e gönderir, Movix de senin bilgisayarında çizer ya da seslendirir.

API anahtarı gerekmez. Movix hiçbir yapay zekâ modelini kendisi çağırmaz.

![Movix](docs/img/ui/live.png)

## Karakterler ve bosslar

Karakterler 8 yönlü ve hazır animasyonlu gelir (bekleme, yürüme, saldırı, hasar, ölüm). Hazır gövdeler: insansı, iri, dört ayaklı ve uçan. Örümcek ya da ejderha gibi başka bir şey istersen Claude o anda yeni bir iskelet yazar. Bosslar 64, 96 ya da 128 piksel olabilir.

<p align="center">
  <img src="docs/img/boss/red_dragon.gif" height="230">
  <img src="docs/img/boss/spider_queen.gif" height="230">
  <img src="docs/img/boss/stone_golem.gif" height="230">
</p>

![Karakterler ve bosslar](docs/img/ui/chars.png)

## Ses ve müzik

Ses efektleri (atış, darbe, patlama, altın, menü) ve döngülü müzikler; retrodan piyano, gitar ve orkestraya kadar. Hepsi WAV olarak kaydedilir.

![Ses ve müzik](docs/img/ui/sounds.png)

Movix bir melodinin solfejini ve nota kâğıdını da çıkarır:

![Solfej](docs/img/sound/solfege.png)

## Eşyalar, efektler ve zeminler

Eşyalar, animasyonlu efektler, renk varyantları, kusursuz birleşen zeminler, arka planlar ve asset paketleri.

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

## Kurulum

Windows, [Python 3.10+](https://www.python.org/downloads/), [Git](https://git-scm.com/) ve Claude Code ya da Claude masaüstü uygulaması gerekir. [Blender 4.2+](https://www.blender.org/download/) yalnızca 8 yönlü karakterler ve bosslar için gerekir.

```powershell
git clone https://github.com/mhmtemnbgr1/MOVIX.git
```

```powershell
cd MOVIX
```

```powershell
python -m pip install pillow
```

Claude Code'a bağla (`MOVIX` klasörünün içinde çalıştır):

```powershell
claude mcp add movix --scope user -e "PYTHONPATH=$((Get-Location).Path)" -- python -m movix.pixel_mcp --stdio
```

Pencereyi aç (ya da `Baslat.bat` dosyasına çift tıkla):

```powershell
python -m movix
```

Claude masaüstü uygulaması için penceredeki **Claude'u bağla** düğmesine bas ve oradaki ayarı kopyala. Bağladıktan sonra Claude'u yeniden başlat.

## Kullanım

Claude'a sohbette yaz, örneğin:

- "Movix ile 16 px buz oku çiz, ateş ve zehir varyantlarıyla"
- "Movix ile 96 piksellik taş golem boss yap"
- "Movix ile sakin bir ana menü müziği ve birkaç darbe sesi yap"

Sonuç pencerede görünür. **Beğendim** ya da **Düzelt** düğmesine basıp not bırak; Claude'a söylediğinde notlarını okur.

## Notlar

- Dosyalar `Belgeler\Movix` klasörüne kaydedilir.
- Pencere Türkçe ve İngilizce çalışır.
- Yerel sunucu yalnızca `127.0.0.1` adresini dinler ve senin bilgisayarında üretilen bir token kullanır.
- Testler: `python tests/run_tests.py`
