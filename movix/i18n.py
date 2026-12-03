"""Arayüz ve mesaj dili (Türkçe / English). t("anahtar", ...) seçili dilde metni verir; dil ayarı kaydedilir."""
from __future__ import annotations

import locale

LANGS = {"tr": "Türkçe", "en": "English"}
_lang: list = [None]

STRINGS: dict[str, dict[str, str]] = {
    "tr": {
        # --- Üst çubuk
        "app_subtitle": "Tariften 4 yönlü, iskeletli piksel oyun karakterleri",
        "pick_blender": "Blender seç…",
        "claude_ready": "● Claude hazır", "claude_missing": "● Claude Code yok",
        "blender_missing": "● Blender bulunamadı", "blender_opening": "● Blender açılıyor…",
        "blender_failed": "● Blender bağlanamadı", "blender_ok": "● Blender bağlı",
        "blender_not_installed": "Blender kurulu değil ya da bulunamadı. 'Blender seç…' ile blender.exe'yi göster ya da winget install BlenderFoundation.Blender.LTS.4.5",
        "lang_button": "🌐  EN", "dialog_blender": "blender.exe seç", "all_files": "Tümü",
        # --- Sol panel
        "sec1_title": "Karakter isteği",
        "sec1_hint": "Karakteri tarif et. Claude bir tarif yazar; karakter piksel piksel çizilir, iskelet giydirilir ve 4 yönde animasyonları üretilir.",
        "placeholder": "Örn. kırmızı pelerinli bir şövalye, yeşil cübbeli büyücü, sinsi bir hırsız…",
        "suggest": "★  3 karakter öner", "direct": "Direkt yap",
        "sec2_title": "Değişiklik iste", "sec2_hint": "Beğenmediğin yeri yaz: örn. “pelerini kaldır, mavi yap”.", "apply": "Uygula",
        "make": "Karakteri yap  →",
        "ready": "Hazır.",
        # --- Sağ panel
        "animations": "Animasyonlar",
        "anim_walk_right": "Sağa yürüme", "anim_walk_left": "Sola yürüme", "anim_idle": "Bekleme",
        "anim_walk": "Yürüme", "anim_run": "Koşma", "anim_jump": "Zıplama", "anim_attack": "Saldırı", "anim_hurt": "Hasar",
        "dir_down": "Öne (aşağı)", "dir_up": "Arkaya (yukarı)", "dir_left": "Sola", "dir_right": "Sağa",
        "open_sheet": "🖼  Sprite sheet", "char_badge": "%d animasyon · 4 yön · 48×48",
        "pix_writing_spec": "Claude karakter tarifini yazıyor…", "pix_drawing": "Karakter çiziliyor, iskelet giydiriliyor, 4 yönlü animasyonlar üretiliyor…",
        "pix_fixed": "Tarif düzeltildi: %s",
        "frames_fps": "%d kare · %d fps",
        "empty": "Henüz karakter yok. Soldan bir istek yaz, 3 öneriden birini seç ya da direkt yap; karakter 4 yönlü animasyonlarıyla burada oynar.",
        "open_folder": "📂  Klasörü aç", "open_blender": "Blender'da aç", "saved": "Kayıtlı",
        "live": "Canlı akış", "live_sub": "ne yapılıyor?", "clear": "Temizle", "character": "karakter",
        # --- Durum mesajları
        "thinking": "Claude 3 karakter fikri düşünüyor…", "working": "Claude karakteri tasarlıyor…",
        "cancel": "✕ İptal", "cancelling": "İptal ediliyor…", "cancelled": "İptal edildi.", "error": "HATA: ",
        "busy_wait": "Şu an bir iş sürüyor, bitmesini bekle (ya da İptal).", "busy_ignored": "Tıklandı ama bir iş zaten sürüyor; yok sayıldı.",
        "claude_not_found": "Claude Code bulunamadı. Kurulum: https://claude.com/claude-code", "claude_not_found_log": "Claude Code bulunamadı.",
        "pick_one": "Birini seç; karakter piksel olarak çizilsin.",
        "describe_first": "Önce karakteri tarif et.",
        "blender_not_connected": "Blender bağlı değil. Üstten 'Blender seç…' ile başlat.", "blender_not_connected_log": "Blender bağlı değil, iş başlatılmadı.",
        "log_change": "DEĞİŞİKLİK: %s", "log_started": "BAŞLADI: %s",
        "done_status": "✔ Bitti: %s (%s).", "log_done": "BİTTİ: %s · %s · kaydedildi: %s", "summary": "Claude özeti: ",
        "need_character": "Önce bir karakter yap ya da kayıtlı birini aç.",
        # --- Üretim hattı
        "need_folder": "değişiklik için mevcut klasör gerekir",
        "prep_scene": "Blender sahnesi hazırlanıyor…",
        "missing_parts": "Karakterde eksik parça var (kafa, gövde, kol veya bacak). Tekrar dene.",
        "making_anims": "Animasyonlar oluşturuluyor…",
        "rendering": "Animasyon kareleri çiziliyor (sağa yürüme, sola yürüme, sabit durma)…",
        # --- Claude çalıştırıcı
        "runner_not_found": "Claude Code bulunamadı. Kurulum: https://claude.com/claude-code",
        "runner_timeout": "Claude %d dakikada bitiremedi, durduruldu. Tekrar dene.",
        "runner_no_ideas": "Claude fikir üretmedi (cevap: %s). Tekrar dene.", "runner_empty": "boş",
        "runner_error": "Claude hata verdi.",
        "sec3_title": "Asset üret (sınırsız)", "sec3_hint": "Ne istersen yaz: çevre, bitki, eşya, silah, mobilya, efekt, zemin karosu, arka plan ya da bütün bir tema paketi. Hazır türler anında çizilir; yenilerini Claude tarif eder ve kütüphaneye yeni tür olarak eklenir.",
        "asset_desc_hint": "Örn. “kristal lamba”, “yosunlu kütük”, “gece çöl arka planı”, “korku temalı asset paketi”, “kırmızı çatılı taş ev”",
        "asset_theme": "Tema", "asset_theme_auto": "Otomatik (metinden)", "asset_kind": "Tür",
        "asset_kind_auto": "✨ Serbest: ne yazarsam", "asset_kind_bg": "🌄 Arka plan (parallax)", "asset_kind_pack": "📦 Tema paketi",
        "asset_new_kind": "✨ Yeni tarif", "asset_new_kind_tip": "Kütüphanede benzeri olsa da Claude yeni bir tarif yazsın",
        "as_found": "Kütüphanede bulundu: %s", "as_need_claude": "Bu istek için yeni tarif gerekiyor ama Claude kullanılamıyor. Listeden hazır bir tür seç ya da Claude Code'a giriş yap.",
        "as_writing": "Claude yeni asset tarifini yazıyor…", "as_repair": "Tarif onarılıyor: %s", "as_failed": "Tarif çizilemedi: %s",
        "as_saved_kind": "Yeni tür kütüphaneye eklendi: %s (artık her çeşitte farklı çizilir)",
        "as_pack_writing": "Claude tema paketini tasarlıyor…", "as_pack_item": "Paket %d/%d: %s",
        "as_to_character": "Bu bir karakter/hayvan isteği: karakter bölümüne aktarıldı.", "as_working": "Asset üretiliyor…",
        "pk_planning": "Claude paketi planlıyor (parça listesi)…", "pk_need_claude": "Paketi Claude planlar ve her parçayı sıfırdan çizer; bunun için Claude Code'a giriş gerekli (PowerShell'de bir kez: claude).",
        "as_agent": "Claude çiziyor; çizdiğini görüp düzeltecek…", "as_agent_step": "Claude adım %d: %s", "as_agent_failed": "Görsel döngü tamamlanamadı (%s); tek seferlik tarife geçiliyor.", "as_limit": "Adım/süre sınırı (%d adım, %d sn); son çizim kullanılıyor.", "pk_local_plan": "Hazır paket şablonu kullanıldı: %s",
        "pk_piece": "Parça %d/%d: %s", "pk_no_piece": "Böyle bir parça yok: %s (parçalar: %s)", "pk_full": "Bir pakette en çok %d parça olabilir.",
        "pk_title": "Paket (parça parça)", "pk_hint": "Önce paketi planla; parçalar listede çıkar. Sonra hepsini ya da seçtiğini üret, beğenmediğini yeniden üret, yeni parça ekle. Bitince atlas + zip olarak dışa aktar.",
        "pk_request_hint": "Örn. “karanlık zindan tileset”, “kış köyü paketi”, “RPG eşya ikonları”",
        "pk_plan": "① Planla", "pk_build_all": "② Hepsini üret", "pk_export": "Dışa aktar", "pk_open": "Paket",
        "pk_rebuild": "↻ Yeni çeşit", "pk_redesign": "✨ Yeniden tasarla", "pk_add": "+ Parça ekle", "pk_remove": "Sil",
        "pk_build_one": "Seçileni üret", "pk_none": "(paket yok)", "pk_status": "%s · %d/%d parça hazır · tema: %s",
        "pk_add_hint": "Eklenecek parçayı üstteki kutuya yaz.", "pk_exported": "Dışa aktarıldı: %d resim atlasta → %s",
        "pk_select_first": "Önce listeden bir parça seç.", "pk_count": "Parça sayısı",
        "as_bg_layers": "%d katman + birleşik resim (parallax)", "as_pack_done": "%d asset + arka plan", "as_theme_l": "tema: %s",
        "asset_make": "Üret", "asset_again": "↻  Başka çeşit", "asset_variant": "çeşit",
        "asset_saved": "Kaydedildi: %s", "asset_understood": "Anlaşılan: %s",
        "claude_off": "● Claude kapalı (ücretsiz) · aç", "claude_off_log": "Claude Code kapalı: uygulama Claude'u hiç çağırmaz, ücret oluşmaz. Hazır türler ve arka planlar çalışır; yeni şeyleri Claude sohbetinden movix bağlantısıyla çizdirebilirsin. Açmak için üstteki Claude etiketine tıkla.",
        "claude_cost_warning": "Claude Code açılsın mı?\n\nAçılırsa uygulama, yeni asset ve paket parçalarını çizmek için Claude Code'u çağırır. Claude Code ücretli API hesabıyla (API Usage Billing) giriş yaptıysa HER ÇİZİM PARA HARCAR; Claude Pro/Max aboneliğiyle giriş yaptıysa abonelik limitinden düşer.\n\nEmin değilsen Hayır de.",
        "ws_card_title": "Claude sohbetine yaz",
        "ws_assets_title": "Asset atölyesi",
        "ws_assets_hint": "Yeni bir şey çizdirmek için Claude sohbetine yaz; Claude movix araçlarıyla çizer, sonuç burada anında görünür ve kütüphaneye eklenir. Burada kütüphanedeki her türü istediğin tema ve çeşitle yeniden çizebilirsin.",
        "ws_assets_card": "Örnekler:\n• Movix ile buzlu bir fener çiz\n• Movix ile 3 çeşit büyülü iksir şişesi yap, animasyonlu\n• Movix ile gece çöl arka planı yap\n• Movix'teki fener tarifinin alevini mavi yap",
        "ws_packs_title": "Paket atölyesi",
        "ws_packs_hint": "Paketi Claude sohbetinde iste; Claude parçaları tek tek çizer, liste burada canlı dolar. Burada parçalara bakar, beğenmediğine yeni çeşit verir, siler ve dışa aktarırsın.",
        "ws_packs_card": "Örnekler:\n• Movix ile karanlık zindan tileset'i yap, 20 parça\n• Movix'teki zindan paketine 3 meşale çeşidi ekle\n• Movix'teki zindan paketinin kalan parçalarını çiz\n• Movix'teki zindan paketinde taş zemini daha yosunlu yap",
        "fb_note_ph": "Not yaz (ör. dallar daha kalın, rengi daha koyu)…", "fb_like": "👍 Beğendim", "fb_fix": "✏ Düzelt",
        "fb_nothing": "Önce bir asset göster.", "fb_need_note": "Neyi düzelteyim? Kısa bir not yaz.",
        "fb_saved_ok": "Beğendin: %s (Claude bunu tarz örneği olarak kullanabilir).",
        "fb_saved_fix": "Düzeltme notu kaydedildi: %s. Claude sohbetine “Movix notlarımı düzelt” yaz.",
        "fb_pending": "Bekleyen not: %d (Claude sohbetinde “Movix notlarımı düzelt” yaz)", "fb_reply": "Claude (%s): %s",
        "fb_claude_replied": "Claude bir notunu yanıtladı.",
        "ws_piece_needs_claude": "«%s» paketindeki «%s» henüz çizilmedi. Claude sohbetine yaz: “Movix'teki bu paketin kalan parçalarını çiz”.",
        "claude_mcp": "● Claude: sohbetten (MCP, API yok)",
        "claude_mcp_log": "Uygulama Claude'u hiç çağırmaz (API yok, ücret yok). Yeni asset ve paketleri Claude sohbetinde iste (örn. “Movix ile buzlu fener çiz”); Claude movix araçlarıyla çizer, sonuç burada anında görünür.",
        "mcp_got_asset": "✔ Claude sohbetten çizdi: %s", "mcp_got_pack": "✔ Claude sohbetten paketi güncelledi: %s (%d/%d)",
        "claude_local": "● Yerel tasarımcı", "claude_checking": "● Claude kontrol ediliyor…",
        "pix_local": "Tarif bu bilgisayarda yazılıyor (yerel tasarımcı)…",
        "pix_local_fallback": "Claude kullanılamadı (%s); yerel tasarımcıya geçildi.",
        "local_mode_log": "Claude Code'a giriş yok: düğmeler yerel tasarımcıyla çalışacak. Claude ile tasarlatmak için Claude sohbetinde movix bağlantısını kullanabilirsin.",
        "thinking_local": "3 karakter fikri hazırlanıyor (yerel)…",
        "mcp_ready": "● MCP hazır (:%d)", "mcp_busy": "● MCP portu dolu (:%d)",
        "mcp_log_ready": "MCP sunucusu açık: http://127.0.0.1:%d/mcp. Claude bu adresten bağlanıp karakter üretebilir.",
        "mcp_log_busy": "MCP portu %d kullanımda (başka bir Movix açık olabilir). Bu pencere MCP'den gelen karakterleri göstermeyecek.",
        "mcp_got": "✔ Claude MCP ile karakter gönderdi: %s",
        "runner_login": "Claude Code'a giriş yapılmamış. PowerShell'de bir kez claude yazıp giriş yap, sonra tekrar dene.",
        "runner_closed": "Claude cevap vermeden kapandı. Giriş yaptığından emin ol (claude auth login).",
        "prog_code": "Claude karakteri hazırlıyor… (kod adımı %d)", "prog_preview": "Claude Blender'da çizimi kontrol ediyor… (önizleme %d)",
        "prog_scene": "Claude sahneyi inceliyor…",
        "limit_reached": "Adım/süre sınırına ulaşıldı (%d adım, %d sn). Karakter mevcut haliyle tamamlanıyor…", "repairing": "Eksik parçalar yerine konuyor…",
        # --- Blender istemcisi
        "bl_closed": "Blender bağlantıyı kapattı", "bl_connect": "Blender'a bağlanılamadı: %s",
        "bl_exited": "Blender kendiliğinden kapandı", "bl_timeout": "Blender %d saniyede hazır olmadı",
    },
    "en": {
        "app_subtitle": "Rigged 4-direction pixel game characters from a description",
        "pick_blender": "Choose Blender…",
        "claude_ready": "● Claude ready", "claude_missing": "● Claude Code missing",
        "blender_missing": "● Blender not found", "blender_opening": "● Blender starting…",
        "blender_failed": "● Blender could not connect", "blender_ok": "● Blender connected",
        "blender_not_installed": "Blender is not installed or could not be found. Use 'Choose Blender…' to point to blender.exe, or run: winget install BlenderFoundation.Blender.LTS.4.5",
        "lang_button": "🌐  TR", "dialog_blender": "Select blender.exe", "all_files": "All files",
        "sec1_title": "Character request",
        "sec1_hint": "Describe the character. Claude writes a recipe; the character is drawn pixel by pixel, rigged with a skeleton and animated in 4 directions.",
        "placeholder": "E.g. a knight in a red cape, a wizard in a green robe, a sneaky thief…",
        "suggest": "★  Suggest 3 characters", "direct": "Build directly",
        "sec2_title": "Request a change", "sec2_hint": "Describe what to change, e.g. “remove the cape, make it blue”.", "apply": "Apply",
        "make": "Make character  →",
        "ready": "Ready.",
        "animations": "Animations",
        "anim_walk_right": "Walk right", "anim_walk_left": "Walk left", "anim_idle": "Idle",
        "anim_walk": "Walk", "anim_run": "Run", "anim_jump": "Jump", "anim_attack": "Attack", "anim_hurt": "Hurt",
        "dir_down": "Down (front)", "dir_up": "Up (back)", "dir_left": "Left", "dir_right": "Right",
        "open_sheet": "🖼  Sprite sheet", "char_badge": "%d animations · 4 directions · 48×48",
        "pix_writing_spec": "Claude is writing the character recipe…", "pix_drawing": "Drawing the character, rigging it and rendering 4-direction animations…",
        "pix_fixed": "Recipe corrected: %s",
        "frames_fps": "%d frames · %d fps",
        "empty": "No character yet. Write a request on the left, pick one of the 3 ideas or build directly; the character plays here in 4 directions.",
        "open_folder": "📂  Open folder", "open_blender": "Open in Blender", "saved": "Saved",
        "live": "Live log", "live_sub": "what's happening?", "clear": "Clear", "character": "character",
        "thinking": "Claude is thinking of 3 character ideas…", "working": "Claude is designing the character…",
        "cancel": "✕ Cancel", "cancelling": "Cancelling…", "cancelled": "Cancelled.", "error": "ERROR: ",
        "busy_wait": "A job is running, wait for it to finish (or cancel).", "busy_ignored": "Clicked while a job was already running; ignored.",
        "claude_not_found": "Claude Code not found. Install: https://claude.com/claude-code", "claude_not_found_log": "Claude Code not found.",
        "pick_one": "Pick one; the character will be drawn in pixels.",
        "describe_first": "Describe the character first.",
        "blender_not_connected": "Blender is not connected. Start it with 'Choose Blender…' above.", "blender_not_connected_log": "Blender is not connected, job not started.",
        "log_change": "CHANGE: %s", "log_started": "STARTED: %s",
        "done_status": "✔ Done: %s (%s).", "log_done": "DONE: %s · %s · saved: %s", "summary": "Claude summary: ",
        "need_character": "Build a character first or open a saved one.",
        "need_folder": "an existing folder is required for a change",
        "prep_scene": "Preparing the Blender scene…",
        "missing_parts": "The character is missing a part (head, body, arm or leg). Try again.",
        "making_anims": "Creating animations…",
        "rendering": "Rendering animation frames (walk right, walk left, idle)…",
        "runner_not_found": "Claude Code not found. Install: https://claude.com/claude-code",
        "runner_timeout": "Claude did not finish within %d minutes and was stopped. Try again.",
        "runner_no_ideas": "Claude produced no ideas (reply: %s). Try again.", "runner_empty": "empty",
        "runner_error": "Claude reported an error.",
        "sec3_title": "Make assets (unlimited)", "sec3_hint": "Type anything: environment, plants, items, weapons, furniture, effects, floor tiles, a background or a whole themed pack. Built-in kinds draw instantly; new ones are designed by Claude and added to the library as new kinds.",
        "asset_desc_hint": "E.g. “crystal lamp”, “mossy stump”, “desert background at night”, “spooky asset pack”, “red roof stone house”",
        "asset_theme": "Theme", "asset_theme_auto": "Auto (from text)", "asset_kind": "Kind",
        "asset_kind_auto": "✨ Free: whatever I type", "asset_kind_bg": "🌄 Background (parallax)", "asset_kind_pack": "📦 Theme pack",
        "asset_new_kind": "✨ New recipe", "asset_new_kind_tip": "Let Claude write a new recipe even if the library has a similar one",
        "as_found": "Found in the library: %s", "as_need_claude": "This needs a new recipe but Claude is not available. Pick a built-in kind or sign in to Claude Code.",
        "as_writing": "Claude is writing the new asset recipe…", "as_repair": "Repairing the recipe: %s", "as_failed": "The recipe could not be drawn: %s",
        "as_saved_kind": "New kind added to the library: %s (every variant is now drawn differently)",
        "as_pack_writing": "Claude is designing the theme pack…", "as_pack_item": "Pack %d/%d: %s",
        "as_to_character": "This is a character/animal request: sent to the character section.", "as_working": "Generating asset…",
        "pk_planning": "Claude is planning the pack (piece list)…", "pk_need_claude": "Claude plans the pack and draws every piece from scratch; this needs Claude Code to be signed in (run claude once in PowerShell).",
        "as_agent": "Claude is drawing; it will look at the result and fix it…", "as_agent_step": "Claude step %d: %s", "as_agent_failed": "The visual loop did not finish (%s); falling back to a one-shot recipe.", "as_limit": "Step/time limit (%d steps, %d s); using the last drawing.", "pk_local_plan": "Used a ready-made pack template: %s",
        "pk_piece": "Piece %d/%d: %s", "pk_no_piece": "No such piece: %s (pieces: %s)", "pk_full": "A pack can have at most %d pieces.",
        "pk_title": "Pack (piece by piece)", "pk_hint": "Plan the pack first; its pieces appear in the list. Then build all or the selected one, rebuild what you do not like, add pieces. Export as atlas + zip when done.",
        "pk_request_hint": "E.g. “dark dungeon tileset”, “winter village pack”, “RPG item icons”",
        "pk_plan": "① Plan", "pk_build_all": "② Build all", "pk_export": "Export", "pk_open": "Pack",
        "pk_rebuild": "↻ New variant", "pk_redesign": "✨ Redesign", "pk_add": "+ Add piece", "pk_remove": "Delete",
        "pk_build_one": "Build selected", "pk_none": "(no pack)", "pk_status": "%s · %d/%d pieces ready · theme: %s",
        "pk_add_hint": "Type the piece to add in the box above.", "pk_exported": "Exported: %d images in the atlas → %s",
        "pk_select_first": "Select a piece in the list first.", "pk_count": "Pieces",
        "as_bg_layers": "%d layers + composite (parallax)", "as_pack_done": "%d assets + background", "as_theme_l": "theme: %s",
        "asset_make": "Generate", "asset_again": "↻  Another variant", "asset_variant": "variant",
        "asset_saved": "Saved: %s", "asset_understood": "Understood: %s",
        "claude_off": "● Claude off (free) · enable", "claude_off_log": "Claude Code is off: the app never calls Claude, so nothing is charged. Built-in kinds and backgrounds work; new things can be drawn from a Claude chat through the movix connection. Click the Claude label at the top to enable.",
        "claude_cost_warning": "Turn on Claude Code?\n\nWhen on, the app calls Claude Code to draw new assets and pack pieces. If Claude Code is signed in with a paid API account (API Usage Billing), EVERY DRAWING COSTS MONEY; with a Claude Pro/Max subscription it uses your plan limits.\n\nIf unsure, choose No.",
        "ws_card_title": "Write in the Claude chat",
        "ws_assets_title": "Asset workshop",
        "ws_assets_hint": "To draw something new, ask in the Claude chat; Claude draws it with the movix tools, it appears here instantly and joins the library. Here you can redraw any kind in the library with any theme and variant.",
        "ws_assets_card": "Examples:\n• Draw an icy lantern with Movix\n• Make 3 kinds of animated magic potion bottles with Movix\n• Make a night desert background with Movix\n• Make the flame of the Movix lantern recipe blue",
        "ws_packs_title": "Pack workshop",
        "ws_packs_hint": "Ask for a pack in the Claude chat; Claude draws the pieces one by one and the list fills here live. Here you review pieces, give a new variant to one you dislike, delete and export.",
        "ws_packs_card": "Examples:\n• Make a dark dungeon tileset with Movix, 20 pieces\n• Add 3 torch variants to the Movix dungeon pack\n• Draw the remaining pieces of the Movix dungeon pack\n• Make the stone floor in the Movix dungeon pack mossier",
        "fb_note_ph": "Write a note (e.g. thicker branches, darker colour)…", "fb_like": "👍 Like", "fb_fix": "✏ Fix",
        "fb_nothing": "Show an asset first.", "fb_need_note": "What should be fixed? Write a short note.",
        "fb_saved_ok": "Liked: %s (Claude can use it as a style reference).",
        "fb_saved_fix": "Fix note saved: %s. Write “fix my Movix notes” in the Claude chat.",
        "fb_pending": "Pending notes: %d (write “fix my Movix notes” in the Claude chat)", "fb_reply": "Claude (%s): %s",
        "fb_claude_replied": "Claude replied to a note.",
        "ws_piece_needs_claude": "“%s”: the piece “%s” is not drawn yet. Write in the Claude chat: “Draw the remaining pieces of this Movix pack”.",
        "claude_mcp": "● Claude: from chat (MCP, no API)",
        "claude_mcp_log": "The app never calls Claude (no API, no charges). Ask for new assets and packs in the Claude chat (e.g. “Draw an icy lantern with Movix”); Claude draws them with the movix tools and they appear here instantly.",
        "mcp_got_asset": "✔ Claude drew from chat: %s", "mcp_got_pack": "✔ Claude updated the pack from chat: %s (%d/%d)",
        "claude_local": "● Local designer", "claude_checking": "● Checking Claude…",
        "pix_local": "Writing the recipe on this computer (local designer)…",
        "pix_local_fallback": "Claude was not available (%s); switched to the local designer.",
        "local_mode_log": "Claude Code is not signed in: the buttons will use the local designer. To let Claude design, use the movix connection in a Claude chat.",
        "thinking_local": "Preparing 3 character ideas (local)…",
        "mcp_ready": "● MCP ready (:%d)", "mcp_busy": "● MCP port busy (:%d)",
        "mcp_log_ready": "MCP server running: http://127.0.0.1:%d/mcp. Claude can connect here and create characters.",
        "mcp_log_busy": "MCP port %d is in use (another Movix may be open). This window will not show characters sent over MCP.",
        "mcp_got": "✔ Claude sent a character over MCP: %s",
        "runner_login": "Claude Code is not signed in. Run claude once in PowerShell and sign in, then try again.",
        "runner_closed": "Claude closed without answering. Make sure you are signed in (claude auth login).",
        "prog_code": "Claude is customising the character… (code step %d)", "prog_preview": "Claude is checking the preview in Blender… (preview %d)",
        "prog_scene": "Claude is inspecting the scene…",
        "limit_reached": "Step/time limit reached (%d steps, %d s). Finishing the character as it is…", "repairing": "Putting back missing parts…",
        "bl_closed": "Blender closed the connection", "bl_connect": "Could not connect to Blender: %s",
        "bl_exited": "Blender exited on its own", "bl_timeout": "Blender was not ready after %d seconds",
    },
}


def detect() -> str:
    """Kayıtlı ayar, yoksa sistem dili (Türkçe ise tr, değilse en)."""
    try:
        from . import config
        saved = config.load_settings().get("lang")
        if saved in LANGS:
            return saved
    except Exception:  # noqa: BLE001
        pass
    try:
        loc = (locale.getlocale()[0] or "").lower()
    except Exception:  # noqa: BLE001
        loc = ""
    return "tr" if loc.startswith("tr") else "en"


def get_lang() -> str:
    if _lang[0] is None:
        _lang[0] = detect()
    return _lang[0]


def set_lang(code: str, persist: bool = True) -> None:
    if code not in LANGS:
        raise ValueError("desteklenmeyen dil: %s" % code)
    _lang[0] = code
    if persist:
        from . import config
        data = config.load_settings()
        data["lang"] = code
        config.save_settings(data)


def lang_name() -> str:
    """Claude'a verilen yönergelerde çıktı dili adı."""
    return "TURKISH" if get_lang() == "tr" else "ENGLISH"


def t(key: str, *args) -> str:
    table = STRINGS.get(get_lang(), STRINGS["en"])
    text = table.get(key) or STRINGS["en"].get(key) or key
    return text % args if args else text

