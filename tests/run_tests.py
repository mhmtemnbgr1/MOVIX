"""Testler: python tests/run_tests.py  (Blender kuruluysa başsız Blender denemesi de çalışır; gerçek Claude çağrısı yapmaz)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "movix" / "blender_side"))

from movix import claude_runner, config, i18n, mcp_server, pipeline, prompts  # noqa: E402
import code_guard  # noqa: E402


class TestGuard(unittest.TestCase):
    def test_allows_kit_code(self):
        code = "import math\nnew_character('Knight')\nuse('Mage_Hat')\nshift_color('Body', 120, 1.1, 1.0)\nanimate(walk='Running_A')\n"
        self.assertEqual(code_guard.check(code), [])

    def test_blocks_dangerous(self):
        for bad in ["import os", "from subprocess import run", "open('a','w')", "exec('1')", "eval('1')", "__import__('os')",
                    "getattr(bpy, 'ops')", "bpy.ops.wm.quit_blender()", "bpy.data.libraries.load('x')", "x = ().__class__",
                    "bpy.ops.export_scene.fbx(filepath='C:/x.fbx')", "p = 'C:/Users/a'", "bpy.context.preferences", "global x"]:
            self.assertTrue(code_guard.check(bad), "geçmemeli: " + bad)

    def test_syntax_and_size(self):
        self.assertTrue(code_guard.check("def ("))
        self.assertTrue(code_guard.check("x=1\n" * 40000))

    def test_safe_builtins(self):
        b = code_guard.safe_builtins({"math": object()})
        self.assertNotIn("open", b)
        self.assertNotIn("exec", b)
        with self.assertRaises(ImportError):
            b["__import__"]("os")


class TestRunner(unittest.TestCase):
    def test_extract_json(self):
        self.assertEqual(claude_runner.extract_json('metin ```json\n{"a": {"b": "}"}}\n``` son')["a"]["b"], "}")
        with self.assertRaises(claude_runner.ClaudeError):
            claude_runner.extract_json("hiç json yok")

    def test_parse_ideas(self):
        text = json.dumps({"ideas": [{"title": "A", "description": "x"}, {"title": "B", "description": "y"},
                                      {"title": "", "description": "z"}, {"title": "C", "description": "w"}, {"title": "D", "description": "v"}]})
        ideas = claude_runner.parse_ideas(text)
        self.assertEqual([i["title"] for i in ideas], ["A", "B", "C"])
        with self.assertRaises(claude_runner.ClaudeError):
            claude_runner.parse_ideas('{"ideas": []}')
        alt = claude_runner.parse_ideas('Tabii!\n[{"name": "X", "desc": "y"}, {"title": "Z", "açıklama": "w"}]')
        self.assertEqual([i["title"] for i in alt], ["X", "Z"])
        self.assertEqual(claude_runner.parse_ideas('{"karakterler": [{"title": "K", "description": "d"}]}')[0]["title"], "K")

    def test_progress_lines(self):
        seen: list[str] = []
        state: dict = {}
        ev = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__movix__blender_run", "input": {}}]}}
        claude_runner._progress_from(json.dumps(ev), state, seen.append)
        ev["message"]["content"][0]["name"] = "mcp__movix__blender_preview"
        claude_runner._progress_from(json.dumps(ev), state, seen.append)
        self.assertEqual(len(seen), 2)
        self.assertIn("1", seen[0])

    def test_mcp_config_only_movix(self):
        p = claude_runner.mcp_config(12345, "tok")
        cfg = json.loads(p.read_text(encoding="utf-8"))
        p.unlink()
        self.assertEqual(list(cfg["mcpServers"]), ["movix"])
        self.assertEqual(cfg["mcpServers"]["movix"]["env"]["MOVIX_PORT"], "12345")
        self.assertNotIn("Bash", config.TOOLS_ALLOWED)
        self.assertEqual(len(config.TOOLS_ALLOWED.split(",")), 3)


class TestI18n(unittest.TestCase):
    def test_same_keys_and_placeholders(self):
        tr, en = i18n.STRINGS["tr"], i18n.STRINGS["en"]
        self.assertEqual(set(tr), set(en), "iki dilde de aynı anahtarlar olmalı")
        for key in tr:
            self.assertEqual(tr[key].count("%s") + tr[key].count("%d"), en[key].count("%s") + en[key].count("%d"), key)

    def test_switch_and_prompts(self):
        try:
            i18n.set_lang("en", persist=False)
            self.assertEqual(i18n.t("cancel"), "✕ Cancel")
            self.assertEqual(i18n.t("prog_code", 3), "Claude is customising the character… (code step 3)")
            self.assertIn("IN ENGLISH", prompts.ideas_prompt("pirate"))
            self.assertIn("English sentence", prompts.build_prompt("pirate"))
            i18n.set_lang("tr", persist=False)
            self.assertEqual(i18n.t("cancel"), "✕ İptal")
            self.assertIn("IN TURKISH", prompts.ideas_prompt("korsan"))
            self.assertIn("Turkish sentence", prompts.refine_prompt("mavi yap"))
            self.assertNotIn("{LANG}", prompts.build_prompt("x"))
            with self.assertRaises(ValueError):
                i18n.set_lang("xx", persist=False)
        finally:
            i18n.set_lang("tr", persist=False)


class TestBudget(unittest.TestCase):
    def test_run_stops_when_budget_is_over(self):
        """Adım/süre bütçesi dolunca süreç öldürülür ve hata vermeden dönülür."""
        import time
        real = config.find_claude
        config.find_claude = lambda: sys.executable
        claude_runner.CLI_DISABLED = False   # yalnız süreç makinesini python ile sınar; Claude çalışmaz
        try:
            code = "import sys,time\nfor i in range(100):\n    print('satir', i, flush=True)\n    time.sleep(0.2)\n"
            seen: list[str] = []
            t0 = time.time()
            out = claude_runner._run(["-c", code], "", 60.0, None, seen.append, stop=lambda: len(seen) >= 3)
            self.assertLess(time.time() - t0, 10)
            self.assertGreaterEqual(len(out), 3)
            self.assertLess(len(out), 20)
        finally:
            config.find_claude = real
            claude_runner.CLI_DISABLED = True

    def test_step_counting_includes_scene_info(self):
        state: dict = {}
        ev = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__movix__blender_scene_info", "input": {}}]}}
        claude_runner._progress_from(json.dumps(ev), state, lambda _m: None)
        self.assertEqual(state.get("infos"), 1)

    def test_missing_parts_detection(self):
        full = ["Knight_Head", "Knight_Body", "Knight_ArmLeft", "Knight_ArmRight", "Knight_LegLeft", "Knight_LegRight"]
        self.assertEqual(pipeline._missing({"worn": full}), [])
        self.assertEqual(pipeline._missing({"worn": [n for n in full if "Head" not in n]}), ["Head"])
        self.assertEqual(pipeline._missing({"worn": []}), list(pipeline.REQUIRED))


class TestPrompts(unittest.TestCase):
    def test_prompts(self):
        self.assertIn("new_character", prompts.KIT_REFERENCE)
        self.assertIn("NO props", prompts.KIT_REFERENCE)
        for tool in ("resize(", "replace_color(", "swatches(", "tint("):
            self.assertIn(tool, prompts.KIT_REFERENCE)
        for gone in ("add(name", "bounds(", "'dome'"):
            self.assertNotIn(gone, prompts.KIT_REFERENCE)
        self.assertIn("robot", prompts.build_prompt("robot"))
        self.assertIn("kırmızı pelerin", prompts.refine_prompt("kırmızı pelerin ekle"))
        self.assertIn("3 ideas", prompts.ideas_prompt("korsan"))

    def test_reference_example_passes_guard(self):
        example = prompts.KIT_REFERENCE.split("EXAMPLE (")[1].split("):\n", 1)[1]
        self.assertEqual(code_guard.check(example), [])


class TestMcp(unittest.TestCase):
    def test_handshake_and_tools(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(r["result"]["serverInfo"]["name"], "movix")
        self.assertIsNone(mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = [t["name"] for t in mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertEqual(names, config.MCP_TOOLS)
        self.assertIn("error", mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "yok"}))

    def test_tool_without_blender_is_error_not_crash(self):
        os.environ["MOVIX_PORT"] = "1"
        os.environ["MOVIX_TOKEN"] = "x"
        res = mcp_server.call_tool("blender_scene_info", {})
        self.assertTrue(res["isError"])

    def test_stdio_roundtrip(self):
        p = subprocess.run([sys.executable, str(config.MCP_SCRIPT)], input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n",
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(len(json.loads(p.stdout.splitlines()[0])["result"]["tools"]), 3)


class TestConfig(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(config.slug("Şirin Ağaç Çocuğu!"), "sirin-agac-cocugu")
        self.assertEqual(config.slug("../../etc"), "etc")
        self.assertEqual(config.slug("???"), "karakter")

    def test_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["MOVIX_DOCS"] = tmp
            f = pipeline.unique_folder("Robot")
            (f / "frames").mkdir(parents=True)
            (f / "karakter.json").write_text(json.dumps({"title": "Robot", "character": "Knight"}), encoding="utf-8")
            (f / "frames" / "walk_right_01.png").write_bytes(b"x")
            self.assertEqual(pipeline.unique_folder("Robot").name, "robot-2")
            self.assertEqual([m["title"] for m in pipeline.list_characters()], ["Robot"])
            self.assertEqual(list(pipeline.load_frames(f)), ["walk_right"])
            del os.environ["MOVIX_DOCS"]


@unittest.skipUnless(config.find_blender(), "Blender kurulu değil")
class TestBlender(unittest.TestCase):
    """Başsız Blender'da karakter yükleme, parça karıştırma, boyama, süzgeç, animasyon, önizleme, kare ve sheet çizimi."""

    def test_selftest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([config.find_blender(), "-b", "--factory-startup", "--python", str(ROOT / "tests" / "blender_selftest.py"),
                                "--", "--no-serve", "--out", tmp], capture_output=True, text=True, timeout=300)
            line = next((ln for ln in p.stdout.splitlines() if ln.startswith("SELFTEST_JSON ")), None)
            self.assertIsNotNone(line, p.stdout[-1500:] + p.stderr[-1500:])
            r = json.loads(line[len("SELFTEST_JSON "):])
            self.assertTrue(r["run"]["ok"], r["run"])
            self.assertIn("Mage_Hat", r["run"]["scene"]["worn"])
            self.assertNotIn("Knight_Helmet", r["run"]["scene"]["worn"])
            self.assertTrue(r["run"]["scene"]["animated"])
            for k in ("blocked_os", "blocked_open", "blocked_wm", "blocked_dunder"):
                self.assertFalse(r[k]["ok"], k)
            for k in ("bad_part", "bad_color", "bad_character", "bad_anim", "bad_resize", "no_add"):
                self.assertFalse(r[k]["ok"], k)
            self.assertTrue(r["preview_exists"])
            self.assertEqual(r["frames"], {"idle": 6, "walk_right": 8, "walk_left": 8})
            self.assertTrue(r["sheet_exists"] and r["all_frames_exist"])
            self.assertTrue(r["save"]["ok"])


class TestPixel(unittest.TestCase):
    """Piksel karakter sistemi: tarif doğrulama, eşyalar ve sahte Claude ile uçtan uca üretim."""

    def test_validate_cleans_bad_spec(self):
        from movix.pixel.spec import validate
        spec, warn = validate({"skin": "pembe", "build": "dev", "hair": "uzun", "hat": {"style": "uçan"},
                               "top": {"style": "robe", "color": "#ABC"}, "cape": "#123456",
                               "weapon": {"type": "sword", "length": 99, "blade": "#zzzzzz", "seed": "x"}})
        self.assertEqual(spec["skin"], "#f1c27d")
        self.assertEqual(spec["build"], "normal")
        self.assertEqual(spec["hair"]["style"], "short")
        self.assertIsNone(spec["hat"])
        self.assertEqual(spec["top"], {"style": "robe", "color": "#aabbcc"})
        self.assertEqual(spec["cape"], "#123456")
        self.assertEqual(spec["weapon"], {"type": "sword", "seed": 0, "length": 11})
        self.assertGreaterEqual(len(warn), 4)
        self.assertIsNone(validate({"weapon": "laser"})[0]["weapon"])

    def test_asset_options_from_text(self):
        from movix.pixel import assets
        self.assertEqual(assets.options_from_text("house", "kırmızı çatılı taş ev, mavi kapılı"),
                         {"material": "stone", "roof": "#c0392b", "door": "#2f6fcf"})
        self.assertEqual(assets.options_from_text("tree", "turuncu yapraklı çam"), {"kind": "pine", "leaves": "#e67e22"})
        self.assertEqual(assets.options_from_text("sword", "altın kabzalı mavi kılıç"), {"hilt": "#d4af37", "blade": "#2f6fcf"})
        dark = assets.options_from_text("grass", "koyu yeşil çimen")["color"]
        self.assertNotEqual(dark, "#3e8e41")
        self.assertEqual(assets.options_from_text("rock", ""), {})
        self.assertEqual(sorted(sum((g[2] for g in assets.GROUPS), [])), sorted(assets.KINDS))
        self.assertEqual(set(assets.KINDS), set(assets.KIND_NAMES))

    def test_assets_all_kinds(self):
        from movix.pixel import assets
        self.assertEqual(assets.make("tree", 1, kind="pine").size, (32, 32))   # seçenek adı "kind" çakışmasın
        for kind in assets.KINDS:
            img = assets.make(kind, 5)
            self.assertGreater(sum(1 for px in img.getdata() if px[3]), 20, kind)

    def test_pipeline_with_fake_claude(self):
        from movix import pixel_pipeline
        replies = [
            {"name": "Mavi Şövalye", "summary": "Mavi zırhlı şövalye.", "spec": {
                "top": {"style": "armor", "color": "#4060c0"}, "hat": {"style": "helmet", "color": "#9fb2cc"},
                "weapon": {"type": "sword"}, "cape": "#c03030"}},
            {"name": "Mavi Şövalye", "summary": "Pelerin yeşil oldu.", "spec": {
                "top": {"style": "armor", "color": "#4060c0"}, "hat": {"style": "helmet", "color": "#9fb2cc"},
                "weapon": {"type": "sword"}, "cape": "#30c030"}},
        ]
        prompts_seen = []
        real = claude_runner.ask
        claude_runner.ask = lambda prompt, *a, **k: (prompts_seen.append(prompt), json.dumps(replies[len(prompts_seen) - 1]))[1]
        old_env = os.environ.get("MOVIX_DOCS")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["MOVIX_DOCS"] = tmp
            try:
                log = []
                meta = pixel_pipeline.make_character("mavi şövalye", "mavi zırhlı şövalye", log.append)
                folder = Path(meta["folder"])
                self.assertTrue((folder / "sprite_sheet.png").exists())
                self.assertTrue((folder / "rig" / "front" / "rig.json").exists())
                files, ms = pixel_pipeline.load_frames(folder)
                self.assertEqual(len(files), 24)
                for a in pixel_pipeline.ANIMS:
                    for d in pixel_pipeline.DIRS:
                        self.assertIn("%s_%s" % (a, d), files)
                self.assertEqual(len(files["walk_down"]), 4)
                self.assertEqual(ms["attack_right"], 80)
                meta2 = pixel_pipeline.make_character(meta["title"], meta["concept"], log.append, refine="pelerini yeşil yap", folder=folder)
                self.assertEqual(meta2["spec"]["cape"], "#30c030")
                self.assertEqual(meta2["history"], ["pelerini yeşil yap"])
                self.assertIn('"cape": "#c03030"', prompts_seen[1])
                self.assertEqual([m["name"] for m in pixel_pipeline.list_characters()], ["Mavi Şövalye"])
            finally:
                claude_runner.ask = real
                if old_env is None:
                    os.environ.pop("MOVIX_DOCS", None)
                else:
                    os.environ["MOVIX_DOCS"] = old_env

    def test_pixel_prompts(self):
        from movix import pixel_prompts
        i18n.set_lang("tr", persist=False)
        self.assertIn("IN TURKISH", pixel_prompts.ideas_prompt("korsan"))
        self.assertIn("korsan", pixel_prompts.spec_prompt("korsan"))
        self.assertIn('"weapon"', pixel_prompts.spec_prompt("x"))
        self.assertIn("mavi yap", pixel_prompts.refine_prompt({"cape": "#ff0000"}, "mavi yap"))


class TestPixelMCP(unittest.TestCase):
    """MCP sunucusu: gerçek HTTP üzerinden yetki, el sıkışma ve tüm araçlar."""

    def setUp(self):
        import socket
        from movix import pixel_mcp
        self.tmp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.changed = []
        self.srv = pixel_mcp.serve(on_change=self.changed.append, port=self.port, token="test-token")

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        if self.old_env is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old_env
        self.tmp.cleanup()

    def post(self, body, token="test-token"):
        import urllib.error
        import urllib.request
        req = urllib.request.Request("http://127.0.0.1:%d/mcp" % self.port, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                                              "Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, None, dict(e.headers)

    def call(self, name, args):
        code, body, _h = self.post({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": name, "arguments": args}})
        self.assertEqual(code, 200)
        return body["result"]

    def test_auth_and_handshake(self):
        self.assertEqual(self.post({"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="wrong")[0], 401)
        code, body, headers = self.post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(code, 200)
        self.assertEqual(body["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("Mcp-Session-Id", headers)
        self.assertEqual(self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})[0], 202)
        names = [t["name"] for t in self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})[1]["result"]["tools"]]
        self.assertEqual(names, ["pixel_guide", "create_character", "update_character", "get_character", "list_characters",
                                 "preview_animation", "draw_asset", "get_drawing", "add_character_part", "animate_character_part",
                                 "remove_character_part",
                                 "make_asset", "asset_guide", "create_blueprint", "render_asset", "check_asset",
                                 "export_cell_sheet", "export_effect_sheet", "make_variants", "recolor_character3d",
                                 "make_autotile", "get_feedback", "resolve_feedback", "measure_style", "list_styles",
                                 "list_library", "get_blueprint",
                                 "make_background", "create_theme", "pack_create", "pack_status", "pack_set_piece",
                                 "pack_build_piece", "pack_add_piece", "pack_remove_piece", "pack_export",
                                 "character3d_guide", "create_character3d", "check_character3d"])

    def test_tools_end_to_end(self):
        res = self.call("create_character", {"name": "Test Korsan", "spec": {
            "hat": {"style": "bandana", "color": "#c03030"}, "weapon": {"type": "sword"}, "eyes": "renkli"}})
        self.assertFalse(res["isError"])
        self.assertIn("Corrected", res["content"][0]["text"])
        self.assertEqual(res["content"][1]["type"], "image")
        self.assertEqual(len(self.changed), 1)
        res = self.call("update_character", {"character": "test korsan", "changes": {"cape": "#3040c0", "weapon": None}})
        self.assertFalse(res["isError"], res)
        self.assertEqual(self.changed[-1]["spec"]["cape"], "#3040c0")
        self.assertIsNone(self.changed[-1]["spec"]["weapon"])
        self.assertEqual(self.changed[-1]["spec"]["hat"]["style"], "bandana")
        res = self.call("preview_animation", {"character": "Test Korsan", "animation": "walk", "direction": "up"})
        self.assertIn("4 frames", res["content"][0]["text"])
        self.assertIn("Test Korsan", self.call("list_characters", {})["content"][0]["text"])
        self.assertTrue(self.call("get_character", {"character": "yok"})["isError"])
        res = self.call("make_asset", {"kind": "potion", "seed": 3, "options": {"liquid": "#30c030"}, "name": "yeşil iksir"})
        self.assertFalse(res["isError"])
        self.assertTrue((Path(self.tmp.name) / "Movix" / "Pixel" / "_esyalar" / "yesil-iksir.png").exists())
        self.assertIn("RECIPE FORMAT", self.call("pixel_guide", {})["content"][0]["text"])

    def test_free_drawing_tools(self):
        bridge = {"palette": {"A": "#6b4f2a", "B": "#a0703c", "R": "#8d8d96"},
                  "shapes": [{"shape": "rect", "color": "B", "x": 0, "y": 6, "w": 24, "h": 3},
                             {"shape": "line", "color": "A", "x0": 0, "y0": 5, "x1": 23, "y1": 5}],
                  "pixels": ["R..........................R"[:24]], "width": 24, "height": 10}
        res = self.call("draw_asset", {"name": "Köprü", "drawing": bridge})
        self.assertFalse(res["isError"], res)
        self.assertEqual(res["content"][1]["type"], "image")
        png = Path(self.tmp.name) / "Movix" / "Pixel" / "_esyalar" / "kopru.png"
        self.assertTrue(png.exists())
        from PIL import Image as _I
        with _I.open(png) as im:
            self.assertEqual(im.size, (26, 12))           # 1 px dış hat payı
        got = self.call("get_drawing", {"name": "Köprü"})
        self.assertIn('"palette"', got["content"][0]["text"])
        tile = self.call("draw_asset", {"name": "çatı karosu", "tile": True,
                                        "drawing": {"palette": {"a": "#b5402c", "b": "#7b1e2b"}, "pixels": ["aaab"] * 3 + ["bbbb"]}})
        self.assertFalse(tile["isError"])
        self.assertTrue(self.call("draw_asset", {"name": "boş", "drawing": {"palette": {}, "pixels": []}})["isError"])
        self.assertTrue(self.call("draw_asset", {"name": "dev", "drawing": {"palette": {"a": "#fff"}, "pixels": ["a" * 80]}})["isError"])

        flame = {"palette": {"R": "#c0392b", "O": "#ff8c1a", "Y": "#ffe066", "W": "#6b4f2a"}, "frames": [
            {"pixels": ["..Y..", ".YOY.", ".ORO.", "..W..", "..W.."]},
            {"pixels": [".Y...", ".OY..", ".ORO.", "..W..", "..W.."]},
            {"pixels": ["...Y.", "..YO.", ".ORO.", "..W..", "..W.."]}]}
        res = self.call("draw_asset", {"name": "meşale anim", "drawing": flame, "frame_ms": 90})
        self.assertFalse(res["isError"], res)
        self.assertIn("3 frames", res["content"][0]["text"])
        base = Path(self.tmp.name) / "Movix" / "Pixel" / "_esyalar"
        with _I.open(base / "mesale-anim.png") as im:
            self.assertEqual(im.size, (21, 7))                 # 3 kare x (5+2) px
        with _I.open(base / "mesale-anim.gif") as im:
            self.assertEqual(im.n_frames, 3)
        self.assertEqual(len(list((base / "mesale-anim_kareler").glob("*.png"))), 3)
        self.assertFalse(self.call("get_drawing", {"name": "meşale anim"})["isError"])

        self.call("create_character", {"name": "Melek", "spec": {"top": {"style": "robe", "color": "#eeeeee"}}})
        wings = {"name": "kanatlar", "attach": "back", "palette": {"A": "#eef4ff", "B": "#b9c8e8"},
                 "side": {"pixels": ["..AA", ".AAB", "AABB", "AB.."], "anchor": [3, 2]},
                 "front": {"pixels": ["AA....AA", "AAB..BAA", ".B....B."], "anchor": [4, 1]}}
        res = self.call("add_character_part", {"character": "Melek", "part": wings})
        self.assertFalse(res["isError"], res)
        self.assertEqual([p["name"] for p in self.changed[-1]["spec"]["custom_parts"]], ["kanatlar"])
        res = self.call("add_character_part", {"character": "Melek", "part": {**wings, "attach": "kuyruk"}})
        self.assertTrue(res["isError"])
        self.call("add_character_part", {"character": "Melek", "part": {"name": "hale", "attach": "head", "palette": {"Y": "#ffe066"},
                                                                        "front": {"pixels": [".YY.", "Y..Y", ".YY."], "anchor": [2, 5]}}})
        self.assertEqual(len(self.changed[-1]["spec"]["custom_parts"]), 2)
        res = self.call("animate_character_part", {"character": "Melek", "name": "kanatlar", "motion": "flap", "amount": 30, "speed": 2})
        self.assertFalse(res["isError"], res)
        wing = [p for p in self.changed[-1]["spec"]["custom_parts"] if p["name"] == "kanatlar"][0]
        self.assertEqual((wing["motion"], wing["amount"], wing["speed"]), ("flap", 30, 2))
        self.assertTrue(self.call("animate_character_part", {"character": "Melek", "name": "yok", "motion": "flap"})["isError"])
        self.assertFalse(self.call("remove_character_part", {"character": "Melek", "name": "kanatlar"})["isError"])
        self.assertEqual([p["name"] for p in self.changed[-1]["spec"]["custom_parts"]], ["hale"])
        self.assertTrue(self.call("remove_character_part", {"character": "Melek", "name": "yok"})["isError"])

    def _stdio(self, port, msgs):
        env = dict(os.environ, MOVIX_DOCS=self.tmp.name, MOVIX_MCP_PORT=str(port), MOVIX_MCP_TOKEN="test-token", PYTHONPATH=str(ROOT))
        data = "".join(json.dumps(m) + chr(10) for m in msgs)
        out = subprocess.run([sys.executable, "-m", "movix.pixel_mcp", "--stdio"], input=data, capture_output=True, text=True,
                             encoding="utf-8", env=env, timeout=120, cwd=tempfile.gettempdir())
        return [json.loads(ln) for ln in out.stdout.splitlines() if ln.strip()]

    def test_stdio_forwards_to_open_app(self):
        """Uygulama açıkken stdio sürecindeki çağrı uygulamaya gider (pencere karakteri görür)."""
        replies = self._stdio(self.port, [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "create_character", "arguments": {
                "name": "Stdio Kahraman", "spec": {"hat": {"style": "cap", "color": "#c03030"}}}}}])
        self.assertEqual([r["id"] for r in replies], [1, 2])
        self.assertFalse(replies[1]["result"]["isError"])
        self.assertEqual([m["name"] for m in self.changed], ["Stdio Kahraman"])

    def test_stdio_works_without_app(self):
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            free = sock.getsockname()[1]
        replies = self._stdio(free, [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "create_character", "arguments": {
                "name": "Yalniz Kahraman", "spec": {}}}}])
        self.assertEqual(len(replies[0]["result"]["tools"]), 39)
        self.assertFalse(replies[1]["result"]["isError"])
        self.assertEqual(self.changed, [])
        self.assertTrue((Path(self.tmp.name) / "Movix" / "Pixel" / "yalniz-kahraman" / "sprite_sheet.png").exists())



class TestAnimals(unittest.TestCase):
    """Hayvan şablonları: her tür, her görünüm, her animasyon."""

    def test_every_species_draws_and_animates(self):
        from movix.pixel import animals
        from movix.pixel.animations import animations_for
        from movix.pixel.character import VIEWS, build
        from movix.pixel.spec import validate
        for sp in animals.SPECIES:
            spec, warn = validate({"animal": {"species": sp}})
            self.assertEqual(warn, [], sp)
            self.assertEqual(spec["animal"]["species"], sp)
            anims = animations_for(spec)
            self.assertEqual(len(anims), 18)
            rigs = {v: build(spec, v) for v in VIEWS}
            for name, (fn, _ms, view) in anims.items():
                poses = fn()
                for i, pose in enumerate(poses):
                    img = rigs[view].render(pose, 48, 48, 8, 12)
                    self.assertGreater(sum(1 for px in img.getdata() if px[3]), 25, (sp, name, i))
            walk = [rigs["side"].compose(p) for p in anims["walk"][0]()]
            self.assertGreater(len({tuple(sorted(f)) for f in walk}), 2, sp)    # yürürken kareler gerçekten değişiyor

    def test_animal_options_and_validation(self):
        from movix.pixel.spec import validate
        spec, warn = validate({"animal": {"species": "wolf", "color": "#ff0000", "ears": "kanat", "tail": "bushy", "horns": "#eee"}})
        a = spec["animal"]
        self.assertEqual((a["type"], a["color"], a["tail"], a["horns"], a["ears"]), ("quadruped", "#ff0000", "bushy", "#eeeeee", "pointy"))
        self.assertEqual(len(warn), 1)
        self.assertIsNone(validate({"animal": {"type": "ejderha"}})[0]["animal"])
        self.assertEqual(validate({"animal": {"type": "slime", "shape": "drop"}})[0]["animal"]["shape"], "drop")

    def test_slime_squashes(self):
        from movix.pixel.character import build
        from movix.pixel.spec import validate
        from movix.pixel.animations import s_jump
        rig = build(validate({"animal": {"species": "slime"}})[0], "front")
        frames = [rig.compose(p) for p in s_jump()]
        heights = [max(y for _x, y in f) - min(y for _x, y in f) for f in frames]
        widths = [max(x for x, _y in f) - min(x for x, _y in f) for f in frames]
        self.assertLess(heights[0], heights[1])     # ezik -> uzamış
        self.assertGreater(widths[0], widths[1])

    def test_custom_parts_on_animals(self):
        from movix.pixel.character import VIEWS, build
        from movix.pixel.spec import validate
        wings = {"name": "kanat", "attach": "back", "motion": "flap", "palette": {"A": "#a83232"},
                 "front": {"pixels": ["AAA.....AAA", "AAAA...AAAA"], "anchor": [5, 1]}}
        spec, _w = validate({"animal": {"species": "lizard"}, "custom_parts": [wings]})
        for v in VIEWS:
            rig = build(spec, v)
            self.assertTrue(any(l.name.startswith("custom_") for l in rig.layers), v)
            self.assertTrue(rig.motions)

    def test_designer_animals(self):
        from movix.pixel import designer
        s, _ = designer.design("beyaz karınlı turuncu tilki")
        self.assertEqual((s["animal"]["species"], s["animal"]["color"], s["animal"]["belly"]), ("fox", "#e67e22", "#eeeeee"))
        self.assertEqual(designer.design("kırmızı ibikli tavuk")[0]["animal"]["crest"], "#c0392b")
        self.assertEqual(designer.design("siyah benekli büyük inek")[0]["animal"]["pattern"], "spots")
        self.assertEqual(designer.design("mavi jöle")[0]["animal"]["type"], "slime")
        self.assertIsNone(designer.design("kurt adam")[0]["animal"])
        self.assertIsNone(designer.design("at kuyruklu kız")[0]["animal"])
        base, _ = designer.design("gri kurt")
        r, _ = designer.design("kırmızı yap, kabarık kuyruk", base=base)
        self.assertEqual((r["animal"]["color"], r["animal"]["tail"], r["animal"]["species"]), ("#c0392b", "bushy", "wolf"))
        ideas = designer.suggest("kurt")
        self.assertEqual(len({i["spec"]["animal"]["color"] for i in ideas}), 3)
        self.assertTrue(all(i["spec"]["animal"]["species"] == "wolf" for i in ideas))
        self.assertEqual(len({i["spec"]["animal"]["species"] for i in designer.suggest("bir hayvan")}), 3)


class TestDesigner(unittest.TestCase):
    """Yerel tasarımcı: Claude girişi yokken düğmelerin çalışması."""

    def test_reads_colors_and_items(self):
        from movix.pixel import designer
        s, _ = designer.design("kırmızı cüppeli, uzun beyaz sakallı, elinde mor taşlı asa olan yaşlı bir büyücü")
        self.assertEqual(s["top"], {"style": "robe", "color": "#c0392b"})
        self.assertEqual(s["hat"]["style"], "wizard")
        self.assertEqual(s["weapon"]["type"], "staff")
        self.assertEqual(s["weapon"]["gem"], "#7d3c98")
        self.assertIsNotNone(s["beard"])
        s, _ = designer.design("sarışın genç bir okçu kız, yeşil kapüşon")
        self.assertEqual(s["hair"]["color"], "#e0b24a")
        self.assertNotIn("wood", s["weapon"])
        self.assertIsNone(s["beard"])
        s, _ = designer.design("a fat pirate with a red bandana and a black vest")
        self.assertEqual((s["build"], s["hat"]["color"], s["top"]["color"]), ("fat", "#c0392b", "#23232b"))

    def test_new_character_options(self):
        from movix.pixel import designer
        cases = [
            ("göz bandı olan, kırmızı paltolu, çizmeli korsan", {"eyepatch": True, "boots": True, "top": {"style": "coat", "color": "#c0392b"}}),
            ("sivri kulaklı örgülü elf kız, mavi kalkanlı", {"ears": "elf", "hat": None, "offhand": {"type": "shield", "color": "#2f6fcf"}}),
            ("silindir şapkalı, gözlüklü beyefendi, elinde kitap", {"glasses": "#2b2b2b"}),
            ("siyah maskeli ninja, kırmızı atkı", {"mask": "#23232b", "scarf": "#c0392b"}),
            ("hasır şapkalı, şortlu, sırt çantalı maceracı", {"pants": "short"}),
            ("boynuzlu miğferli savaşçı", {"horns": None}),
            ("boynuzlu iblis", {"horns": "#efe6cf"}),
        ]
        for text, want in cases:
            s, _ = designer.design(text)
            for k, v in want.items():
                self.assertEqual(s[k], v, "%s -> %s" % (text, k))
        self.assertEqual(designer.design("silindir şapkalı beyefendi")[0]["hat"]["style"], "tophat")
        self.assertEqual(designer.design("hasır şapkalı maceracı")[0]["hat"]["style"], "straw")
        self.assertEqual(designer.design("boynuzlu miğferli savaşçı")[0]["hat"]["style"], "viking")
        self.assertEqual(designer.design("kıvırcık saçlı çiftçi")[0]["hair"]["style"], "afro")
        base, _ = designer.design("kalkanlı, atkılı şövalye")
        s, _ = designer.design("kalkanı sil, gözlük ekle", base=base)
        self.assertIsNone(s["offhand"])
        self.assertEqual(s["glasses"], "#2b2b2b")
        self.assertEqual(s["scarf"], base["scarf"])

    def test_custom_parts_follow_bones(self):
        from movix.pixel.character import VIEWS, build
        from movix.pixel.spec import validate
        tail = {"name": "kuyruk", "attach": "hip", "palette": {"R": "#c03030"},
                "side": {"pixels": ["....RR", "...RR.", "RRR..."], "anchor": [5, 0]}}
        spec, warn = validate({"custom_parts": [tail]})
        self.assertEqual(warn, [])
        for view in VIEWS:   # yalnız yan çizim verildi: ön/arka ondan türetilir
            rig = build(spec, view)
            lay = [l for l in rig.layers if l.name.startswith("custom_")]
            self.assertEqual(len(lay), 1, view)
            self.assertEqual(lay[0].bone, "torso")
            self.assertEqual(len(lay[0].px), 7)
        side = build(spec, "side")
        self.assertLess([l for l in side.layers if l.name.startswith("custom_")][0].z, 0)   # yandan: gövdenin arkasında
        back = build(spec, "back")
        self.assertGreater([l for l in back.layers if l.name.startswith("custom_")][0].z, 4)  # arkadan: önde

    def test_part_motions(self):
        from movix.pixel.character import build
        from movix.pixel.spec import validate
        from movix.pixel.animations import idle_frontback, walk
        wings = {"name": "kanat", "attach": "back", "motion": "flap", "palette": {"A": "#eeeeee"},
                 "front": {"pixels": ["AAA.....AAA", "AAAA...AAAA"], "anchor": [5, 1]},
                 "side": {"pixels": ["..AA", "AAA."], "anchor": [3, 1]}}
        halo = {"name": "hale", "attach": "head", "motion": "bob", "amount": 2, "palette": {"Y": "#ffe066"},
                "front": {"pixels": ["YYYY"], "anchor": [2, 3]}}
        spec, warn = validate({"custom_parts": [wings, halo, {**halo, "name": "x", "motion": "dans"}]})
        self.assertEqual(len(warn), 1)                       # bilinmeyen hareket -> uyarı, hareketsiz
        front = build(spec, "front")
        kinds = sorted((m[1], m[3]) for m in front.motions)
        self.assertEqual(kinds, [("bob", 1), ("flap", -1), ("flap", 1)])   # iki kanat ters yönde + hale
        poses = idle_frontback()
        frames = [front.compose(front.with_motion(p, i, len(poses))) for i, p in enumerate(poses)]
        self.assertNotEqual(frames[0], frames[1])            # kanatlar karede karede değişiyor
        self.assertEqual(front.with_motion({}, 0, 4)["cp0_l"], (-25.0, 0, 0))
        spec2, _w = validate({"custom_parts": [{**wings, "speed": 2}]})
        fr2 = build(spec2, "front")
        angles = [fr2.with_motion({}, i, 4)["cp0_r"][0] for i in range(4)]
        self.assertEqual([round(x) for x in angles], [25, -25, 25, -25])   # 4 karede 2 tur: her karede çırpar
        side = build(spec, "side")
        self.assertEqual([m[1] for m in side.motions], ["flap", "bob"])    # yandan tek parça çırpar
        p = walk()
        self.assertNotEqual(side.compose(side.with_motion(p[0], 0, 8)), side.compose(side.with_motion(p[0], 2, 8)))

    def test_part_frames(self):
        from movix.pixel.character import build
        from movix.pixel.spec import validate
        eye = {"name": "göz", "attach": "face", "palette": {"W": "#ffffff", "K": "#000000"}, "frame_speed": 2,
               "front": {"frames": [{"pixels": ["WKW"]}, {"pixels": ["KKK"]}, {"pixels": ["WKW"], "anchor": [0, 0]}], "anchor": [1, 0]}}
        spec, warn = validate({"custom_parts": [eye]})
        self.assertEqual(warn, [])
        self.assertEqual(len(spec["custom_parts"][0]["front"]["frames"]), 3)
        rig = build(spec, "front")
        lays = [l for l in rig.layers if l.group]
        self.assertEqual(sorted(l.key for l in lays), [0, 1, 2])
        self.assertEqual(rig.switches, [("cpf0", 3, 2)])
        shown = [rig.with_motion({}, i, 6)["_show"]["cpf0"] for i in range(6)]
        self.assertEqual(shown, [0, 1, 2, 0, 1, 2])            # 6 karede 2 tur
        a0 = rig.compose(rig.with_motion({}, 0, 6))
        a1 = rig.compose(rig.with_motion({}, 1, 6))
        self.assertNotEqual(a0, a1)
        back = build(spec, "back")                            # ön karelerden aynalanarak türetilir
        self.assertEqual(len([l for l in back.layers if l.group]), 3)
        # hareket + kareler birlikte
        wing = {"name": "kanat", "attach": "back", "motion": "flap", "palette": {"A": "#eeeeee"},
                "front": {"anchor": [3, 1], "frames": [{"pixels": ["AA.....", "AAA.AAA"]}, {"pixels": [".A...A.", "AA...AA"]}]}}
        spec2, _w = validate({"custom_parts": [wing]})
        r2 = build(spec2, "front")
        self.assertEqual(len(r2.motions), 2)
        self.assertEqual({l.key for l in r2.layers if l.group}, {0, 1})

    def test_every_option_draws_in_every_view(self):
        from movix.pixel.character import OPTIONS, VIEWS, build
        from movix.pixel.spec import validate
        from movix.pixel.animations import ANIMATIONS
        full = {"pants": "short", "boots": True, "gloves": "#aa3030", "glasses": "#202020", "eyepatch": True, "scarf": "#c03030",
                "mask": "#202020", "ears": "elf", "horns": "#eeeeee", "backpack": "#7a4b2a", "cape": "#3040a0", "belt": "#5b3a24"}
        combos = []
        for i, hair in enumerate(OPTIONS["hair"]):
            combos.append({**full, "hair": hair, "top": OPTIONS["top"][i % len(OPTIONS["top"])], "hat": OPTIONS["hat"][i % len(OPTIONS["hat"])],
                           "offhand": OPTIONS["offhand"][i % 3], "weapon": OPTIONS["weapon"][i % len(OPTIONS["weapon"])]})
        for raw in combos:
            spec, warn = validate(raw)
            self.assertEqual(warn, [], raw)
            for view in VIEWS:
                rig = build(spec, view)
                names = {l.name for l in rig.layers}
                self.assertTrue({"offhand", "scarf", "backpack"} <= names, (view, names))
                for name, (fn, _ms, v) in ANIMATIONS.items():
                    if v == view or (v == "side" and view == "side"):
                        img = rig.render(fn()[0], 48, 48, 8, 12)
                        self.assertGreater(sum(1 for px in img.getdata() if px[3]), 150, (view, name))

    def test_change_request(self):
        from movix.pixel import designer
        base, _ = designer.design("mavi pelerinli şövalye")
        s, _ = designer.design("pelerini kaldır, kılıç yerine balta ver, miğferi kırmızı yap", base=base)
        self.assertIsNone(s["cape"])
        self.assertEqual(s["weapon"]["type"], "axe")
        self.assertEqual(s["hat"], {"style": "helmet", "color": "#c0392b"})
        self.assertEqual(s["top"], base["top"])

    def test_suggestions_carry_spec(self):
        from movix.pixel import designer
        for lang in ("tr", "en"):
            ideas = designer.suggest("", lang)
            self.assertEqual(len(ideas), 3)
            self.assertEqual(len({i["title"] for i in ideas}), 3)
            for i in ideas:
                self.assertTrue(i["description"] and i["spec"]["top"])

    def test_pipeline_falls_back_when_not_signed_in(self):
        from movix import pixel_pipeline
        real = claude_runner.ask

        def no_login(*_a, **_k):
            raise claude_runner.ClaudeError(i18n.t("runner_login"))
        claude_runner.ask = no_login
        old_env = os.environ.get("MOVIX_DOCS")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["MOVIX_DOCS"] = tmp
            try:
                log = []
                meta = pixel_pipeline.make_character("korsan", "kırmızı bandanalı korsan", log.append)
                self.assertEqual(meta["spec"]["hat"], {"style": "bandana", "color": "#c0392b"})
                self.assertTrue(any("yerel" in m.lower() or "local" in m.lower() for m in log), log)
                meta2 = pixel_pipeline.make_character("korsan", "", log.append, refine="mavi pelerin ekle",
                                                      folder=Path(meta["folder"]), use_claude=False)
                self.assertEqual(meta2["spec"]["cape"], "#2f6fcf")
                self.assertEqual(meta2["spec"]["hat"]["style"], "bandana")
            finally:
                claude_runner.ask = real
                if old_env is None:
                    os.environ.pop("MOVIX_DOCS", None)
                else:
                    os.environ["MOVIX_DOCS"] = old_env


class TestAssetEngine(unittest.TestCase):
    """Sınırsız asset mimarisi: tarif motoru, temalar, arka planlar, kütüphane, yönlendirici ve MCP araçları."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old_env
        self.tmp.cleanup()

    def test_themes_complete(self):
        from movix.pixel import themes
        for key, th in themes.THEMES.items():
            for role in themes.ROLES:
                self.assertRegex(th[role], r"^#[0-9a-f]{6}$", "%s.%s" % (key, role))
            self.assertIn(th["feature"], themes.FEATURES)
        self.assertEqual(themes.from_text("karlı bir kış köyü"), "snow")
        self.assertEqual(themes.resolve("$wood", "desert"), themes.THEMES["desert"]["wood"])
        self.assertIsNone(themes.resolve("$nope", "desert"))

    def test_expression_is_safe(self):
        import random as _r
        from movix.pixel.blueprint import Expr
        ex = Expr(_r.Random(1))
        ex.names["h"] = 10
        self.assertEqual(ex.eval("16 - h / 2"), 11)
        self.assertIn(ex.eval("rand(3, 5)"), (3, 4, 5))
        self.assertEqual(ex.eval("1 / 0"), 0)
        for bad in ["__import__('os')", "().__class__", "open('x')", "[1][0]", "lambda: 1", "2 ** 999", "x"]:
            with self.assertRaises(Exception, msg=bad):
                ex.eval(bad)

    def test_blueprints_render_and_vary(self):
        from movix.pixel import blueprint
        for bp in blueprint.EXAMPLES:
            a, warn = blueprint.render(bp, 1, "forest")
            self.assertEqual(warn, [], bp["name"])
            self.assertEqual(len(a), bp.get("frames", 1))
            b, _w = blueprint.render(bp, 1, "volcano")
            c, _w = blueprint.render(bp, 1, "forest")
            self.assertEqual(a[0].tobytes(), c[0].tobytes(), "aynı tohum + tema aynı resmi vermeli")
            self.assertNotEqual(a[0].tobytes(), b[0].tobytes(), "tema renkleri değiştirmeli")
        seeds = {blueprint.render(blueprint.EXAMPLES[0], s)[0][0].tobytes() for s in range(6)}
        self.assertGreater(len(seeds), 3, "tohumlar farklı çeşit vermeli")
        anim, _w = blueprint.render(blueprint.EXAMPLES[2], 0)
        self.assertNotEqual(anim[0].tobytes(), anim[1].tobytes(), "kareler farklı olmalı")

    def test_blueprint_tile_is_seamless_and_errors_are_reported(self):
        from movix.pixel import blueprint
        tile, _w = blueprint.render(blueprint.EXAMPLES[1], 3)
        self.assertEqual(tile[0].size, (16, 16))
        self.assertEqual(tile[0].getchannel("A").histogram()[255], 256, "karo her pikseli doldurmalı")
        bad = {"name": "x", "size": [16, 16], "materials": {"a": "#ff0000"},
               "layers": [{"op": "rect", "m": "a", "x": 0, "y": 0, "w": 4, "h": 4}, {"op": "boom"}, {"op": "rect", "m": "zz"},
                          {"op": "rect", "m": "a", "x": "unknown + 1"}]}
        frames, warn = blueprint.render(bad, 0)
        self.assertGreaterEqual(len(warn), 3)
        self.assertEqual(frames[0].getpixel((3, 3))[3], 255)
        for broken in ({}, {"size": [999, 4], "materials": {"a": "#fff"}, "layers": [{}]}, {"size": [16, 16], "layers": [{}]}):
            with self.assertRaises(ValueError):
                blueprint.validate(broken)

    def test_backgrounds(self):
        from movix.pixel import backgrounds, themes
        for th in ("meadow", "cave", "beach"):
            L = backgrounds.make(th, 2, "night", 128, 72)
            self.assertEqual(L["_composite"].size, (128, 72))
            g = L["far"]
            self.assertEqual(g.getpixel((0, 71)), g.getpixel((0, 71)))
        res = backgrounds.export(Path(self.tmp.name) / "bg", "snow", 1, "dusk", 96, 64)
        meta = json.loads((Path(res["folder"]) / "background.json").read_text())
        self.assertEqual([l["name"] for l in meta["layers"]], backgrounds.ORDER)
        self.assertTrue(all((Path(res["folder"]) / l["file"]).exists() for l in meta["layers"]))
        self.assertEqual(set(themes.FEATURES) - {"none"} - set(t["feature"] for t in themes.THEMES.values()), set())

    def test_library_and_router_without_claude(self):
        from movix import asset_pipeline
        from movix.pixel import blueprint, library
        self.assertEqual(asset_pipeline.detect_route("kış temalı asset paketi"), "pack")
        self.assertEqual(asset_pipeline.detect_route("gece çöl arka planı"), "background")
        self.assertEqual(asset_pipeline.detect_route("kırmızı tilki"), "character")
        self.assertEqual(asset_pipeline.detect_route("baykuş heykeli"), "asset")
        self.assertEqual(asset_pipeline.detect_route("at arabası"), "asset")
        r = asset_pipeline.generate("kırmızı çatılı ev", "snow", 4, use_claude=False)
        self.assertEqual(r["kind_id"], "builtin:house")
        self.assertEqual(r["options"]["roof"], "#c0392b")
        self.assertTrue(Path(r["files"]["png"]).exists())
        with self.assertRaises(RuntimeError):
            asset_pipeline.generate("uzay gemisi kapısı", None, 1, use_claude=False)
        kid = library.save_blueprint(blueprint.EXAMPLES[0], "yosunlu kütük")
        self.assertEqual(library.find("mossy stump lütfen")["id"], kid)
        self.assertEqual(library.find("kırmızı kütük")["id"], kid)
        # bilinen bir kelime içerse de başka bir şey olan istekler yeni tasarım ister
        for new in ("ağaç ev", "eski ev", "kristal kılıç", "zehirli iksir", "yosunlu taş duvar", "uzay gemisi kapısı"):
            self.assertIsNone(library.find(new), new)
        for known, kind in (("karlı çam ağacı", "builtin:tree"), ("mavi iksir", "builtin:potion"), ("taş duvar", "builtin:stone_wall")):
            self.assertEqual(library.find(known)["id"], kind, known)
        self.assertIn(kid, [k["id"] for k in library.kinds()])
        bg = asset_pipeline.generate("gece orman arka planı", seed=2, use_claude=False)
        self.assertEqual((bg["route"], bg["theme"], bg["time"]), ("background", "forest", "night"))
        with self.assertRaises(RuntimeError, msg="paket hazır şablondan yapılmaz; Claude gerekir"):
            asset_pipeline.generate("kış paketi", seed=3, use_claude=False)

    def test_claude_blueprint_flow_with_repair(self):
        from movix import asset_pipeline
        from movix.pixel import blueprint, library
        real = claude_runner.ask_json
        calls = []
        broken = {"name": "glow lamp", "category": "prop", "size": [24, 24], "materials": {"a": "$metal"},
                  "layers": [{"op": "pixel", "m": "a", "x": 1, "y": 1}]}
        good = dict(blueprint.EXAMPLES[2], name="glow lamp")

        def fake(prompt, *_a, **_k):
            calls.append(prompt)
            return {"blueprint": broken if len(calls) == 1 else good, "summary": "bir lamba"}
        claude_runner.ask_json = fake
        try:
            log = []
            r = asset_pipeline.generate("parlayan lamba", "cave", 5, log.append, force_new=True)
        finally:
            claude_runner.ask_json = real
        self.assertEqual(len(calls), 2, "boş sonuç onarım turu açmalı")
        self.assertIn("almost empty", calls[1])
        self.assertTrue(r["new_kind"])
        self.assertEqual(r["kind_id"], "bp:glow-lamp")
        self.assertEqual(len(r["frames"]), 4)
        self.assertTrue(Path(r["files"]["gif"]).exists())
        self.assertIsNotNone(library.load_blueprint("bp:glow-lamp"))
        again = asset_pipeline.generate("glow lamp", "snow", 9, use_claude=False)
        self.assertEqual(again["kind_id"], "bp:glow-lamp", "kaydedilen tarif yeni tür olarak yeniden kullanılmalı")

    def test_mcp_asset_tools(self):
        from movix import pixel_mcp
        from movix.pixel import blueprint
        srv = pixel_mcp.PixelMCP()
        names = [t["name"] for t in pixel_mcp.TOOLS]
        for n in ("asset_guide", "create_blueprint", "render_asset", "list_library", "get_blueprint", "make_background", "create_theme"):
            self.assertIn(n, names)
        self.assertIn("mirror", srv.call_tool("asset_guide", {})["content"][0]["text"])
        r = srv.call_tool("create_blueprint", {"blueprint": blueprint.EXAMPLES[0], "theme": "autumn", "variants": 4})
        self.assertFalse(r["isError"], r)
        self.assertIn("bp:mossy-stump", r["content"][0]["text"])
        self.assertEqual(r["content"][1]["type"], "image")
        self.assertIn("bp:mossy-stump", srv.call_tool("list_library", {"query": "stump"})["content"][0]["text"])
        self.assertFalse(srv.call_tool("render_asset", {"kind": "mossy stump", "seed": 3, "theme": "snow"})["isError"])
        self.assertFalse(srv.call_tool("render_asset", {"kind": "tree", "theme": "autumn"})["isError"])
        self.assertIn("mossy", srv.call_tool("get_blueprint", {"kind": "bp:mossy-stump"})["content"][0]["text"])
        self.assertFalse(srv.call_tool("make_background", {"theme": "graveyard", "time": "night", "width": 96, "height": 64})["isError"])
        t = srv.call_tool("create_theme", {"name": "Mor Orman", "base": "forest", "roles": {"foliage": "#8e44ad", "grass": "mor"}})
        self.assertFalse(t["isError"], t)
        self.assertIn("mor-orman", srv.call_tool("list_library", {})["content"][0]["text"])
        self.assertTrue(srv.call_tool("create_blueprint", {"blueprint": {"size": [8, 8]}})["isError"])
        self.assertFalse(srv.call_tool("make_asset", {"kind": "rock", "theme": "volcano"})["isError"])


class TestPacks(unittest.TestCase):
    """Parça parça paket: plan, tek tek üretim (önceki parçalar örnek), yeniden üretim, ekleme/silme, atlas + zip."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name
        self.real = claude_runner.ask_json

    def tearDown(self):
        claude_runner.ask_json = self.real
        if self.old_env is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old_env
        self.tmp.cleanup()

    def test_build_export_and_edit(self):
        import zipfile
        from movix import pack as P
        from movix.pixel import blueprint
        with self.assertRaises(RuntimeError, msg="plan Claude'suz yapılmaz (hazır şablon yok)"):
            P.plan_pack("karanlık zindan tileset", None, use_claude=False)
        pk = P.new_pack("Zindan", "karanlık zindan tileset", None, "dark", [
            {"name": "grass", "group": "terrain", "category": "tile", "variants": 3, "builtin": "grass"},
            {"name": "stump", "group": "decor", "category": "plant", "size": [24, 20], "variants": 2},
            {"name": "sky", "category": "background", "size": [160, 90]}])
        self.assertEqual(pk["theme"], "dungeon")
        P.build_piece(pk, "stump", bp=blueprint.EXAMPLES[0])
        P.build_all(pk, use_claude=False)
        self.assertEqual(P.progress(pk), (3, 3), [p.get("error") for p in pk["pieces"]])
        grass = P.piece(pk, "grass")
        self.assertEqual(len(grass["files"]), grass["variants"])
        img0 = (P.folder_of(pk) / grass["files"][0]).read_bytes()
        P.build_piece(pk, "grass", new_seed=True, use_claude=False)
        self.assertNotEqual(img0, (P.folder_of(pk) / grass["files"][0]).read_bytes(), "yeni çeşit farklı olmalı")
        out = P.export_pack(pk)
        atlas = json.loads((Path(out["folder"]) / "atlas.json").read_text())
        self.assertEqual(len(atlas["frames"]), out["count"])
        self.assertIn("terrain/grass_1.png", atlas["frames"])
        with zipfile.ZipFile(out["zip"]) as z:
            names = z.namelist()
        self.assertTrue(any(n.endswith("atlas.png") for n in names))
        self.assertTrue(any("background/" in n for n in names))
        P.remove_piece(pk, "grass")
        self.assertNotIn("grass", [p["id"] for p in P.load(pk["slug"])["pieces"]])
        p = P.add_piece(pk, "kırmızı çatılı ev")
        self.assertEqual((p["builtin"], p["status"]), (None, P.PENDING), "eklenen parça hazır türe çevrilmemeli")
        P.build_piece(pk, p["id"], use_claude=False)
        self.assertEqual(P.piece(pk, p["id"])["status"], P.FAILED, "Claude yoksa tasarlanmamış parça başarısız kalmalı")

    def test_claude_plans_then_builds_piece_by_piece(self):
        from movix import pack as P
        from movix.pixel import blueprint
        prompts = []
        tile = dict(blueprint.EXAMPLES[1], name="moss floor")
        stump = dict(blueprint.EXAMPLES[0], size=[24, 20])

        def fake(prompt, *_a, **_k):
            prompts.append(prompt)
            if "TEXTURE / ASSET PACK" in prompt:
                return {"name": "Mossy Ruins", "theme": "forest", "style": "mossy, cracked, soft greens", "pieces": [
                    {"name": "moss floor", "group": "terrain", "category": "tile", "size": [16, 16], "variants": 3, "request": "mossy stone floor"},
                    {"name": "old stump", "group": "decor", "category": "plant", "size": [24, 20], "variants": 2, "request": "mossy stump"},
                    {"name": "bush", "category": "plant", "builtin": "bush", "variants": 2},
                    {"name": "sky", "category": "background", "size": [160, 90]}]}
            if "PIECE: moss floor" in prompt:
                return {"blueprint": tile, "summary": "yosunlu zemin"}
            return {"blueprint": stump, "summary": "kütük"}
        claude_runner.ask_json = fake
        log = []
        pk = P.plan_pack("yosunlu harabe paketi", None, 4, log.append)
        self.assertEqual([p["id"] for p in pk["pieces"]], ["moss-floor", "old-stump", "bush", "sky"])
        self.assertEqual(len(prompts), 1, "plan yalnız liste ister, çizmez")
        P.build_all(pk, log.append)
        self.assertEqual(P.progress(pk), (4, 4), [p.get("error") for p in pk["pieces"]])
        piece_prompts = [x for x in prompts if "PIECE:" in x]
        self.assertEqual(len(piece_prompts), 2, "hazır tür ve arka plan Claude'a gitmemeli; her tarif ayrı çağrı")
        self.assertIn("mossy, cracked", piece_prompts[0])
        self.assertIn("PIECES ALREADY IN THIS PACK", piece_prompts[1], "sonraki parça öncekini örnek almalı")
        self.assertIn("Size MUST be exactly [24, 20]", piece_prompts[1])
        self.assertTrue(P.piece(pk, "moss-floor")["tile"])
        n = len(prompts)
        P.build_piece(pk, "old-stump", new_seed=True)
        self.assertEqual(len(prompts), n, "yeni çeşit Claude'a gitmeden tarifi yeniden çizer")
        P.build_piece(pk, "old-stump", new_recipe=True)
        self.assertEqual(len(prompts), n + 1)

    def test_wrong_size_triggers_repair(self):
        from movix import pack as P
        from movix.pixel import blueprint
        calls = []

        def fake(prompt, *_a, **_k):
            calls.append(prompt)
            return {"blueprint": dict(blueprint.EXAMPLES[0], size=[24, 20] if len(calls) > 1 else [32, 32])}
        claude_runner.ask_json = fake
        pk = P.new_pack("x", "x", None, "", [])
        p = P.add_piece(pk, "stump", "a stump", "plant", [24, 20], 1)
        P.build_piece(pk, p["id"])
        self.assertIn("size must be exactly [24, 20]", calls[1])
        self.assertEqual(P.piece(pk, p["id"])["blueprint"]["size"], [24, 20])

    def test_mcp_pack_tools(self):
        from movix import pixel_mcp
        from movix.pixel import blueprint
        srv = pixel_mcp.PixelMCP()
        r = srv.call_tool("pack_create", {"name": "Test Pack", "theme": "candy", "style": "sweet", "pieces": [
            {"name": "floor", "category": "tile", "size": [16, 16], "variants": 2, "request": "glowing floor"},
            {"name": "tree", "builtin": "tree"}]})
        self.assertFalse(r["isError"], r)
        self.assertIn("needs blueprint", r["content"][0]["text"])
        brief = json.loads(srv.call_tool("pack_status", {"pack": "test-pack", "piece": "floor"})["content"][0]["text"])
        self.assertEqual(brief["piece"]["size"], [16, 16])
        self.assertTrue(srv.call_tool("pack_set_piece", {"pack": "test-pack", "piece": "floor",
                                                         "blueprint": blueprint.EXAMPLES[0]})["isError"], "yanlış boyut reddedilmeli")
        ok = srv.call_tool("pack_set_piece", {"pack": "test-pack", "piece": "floor", "blueprint": blueprint.EXAMPLES[1]})
        self.assertFalse(ok["isError"], ok)
        self.assertFalse(srv.call_tool("pack_build_piece", {"pack": "test-pack", "piece": "tree"})["isError"])
        self.assertFalse(srv.call_tool("pack_add_piece", {"pack": "test-pack", "name": "sky", "category": "background"})["isError"])
        self.assertFalse(srv.call_tool("pack_build_piece", {"pack": "Test Pack", "piece": "sky"})["isError"])
        st = srv.call_tool("pack_status", {"pack": "test-pack"})
        self.assertIn("3/3", st["content"][0]["text"])
        self.assertEqual(st["content"][1]["type"], "image")
        ex = srv.call_tool("pack_export", {"pack": "test-pack"})
        self.assertFalse(ex["isError"], ex)
        self.assertIn("test-pack", srv.call_tool("pack_status", {})["content"][0]["text"])
        self.assertFalse(srv.call_tool("pack_remove_piece", {"pack": "test-pack", "piece": "tree"})["isError"])
        self.assertTrue(srv.call_tool("pack_status", {"pack": "nope"})["isError"])
        self.assertTrue(srv.call_tool("pack_create", {"name": "Empty"})["isError"], "parça listesiz paket olmaz")


class TestBlender3D(unittest.TestCase):
    """Kendi gövde/iskelet/animasyon hattımız: piksel rötuşu her zaman, Blender render'ı Blender kuruluysa sınanır."""

    def test_finish_uses_only_db16_and_outline(self):
        from PIL import Image
        from movix import blender3d
        col = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        lit = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        for y in range(3, 9):
            for x in range(3, 9):
                col.putpixel((x, y), (210, 70, 72, 255))                   # kırmızıya yakın
                lit.putpixel((x, y), (60, 60, 60, 255) if x < 5 else (200, 200, 200, 255) if x > 6 else (150, 150, 150, 255))
        out = blender3d.finish(col, lit)
        pal = {blender3d._rgb(c) for c in blender3d.DB16}
        used = {p[:3] for p in out.get_flattened_data() if p[3]}
        self.assertTrue(used <= pal, used - pal)
        self.assertEqual(out.getpixel((2, 5))[:3], blender3d._rgb(blender3d.OUTLINE), "1 px koyu dış çizgi")
        self.assertEqual(out.getpixel((3, 5))[:3], blender3d._rgb("#442434"), "gölge tonu (kırmızının rampası)")
        self.assertEqual(out.getpixel((8, 5))[:3], blender3d._rgb("#d27d2c"), "ışık tonu")
        self.assertEqual({p[3] for p in out.get_flattened_data()}, {0, 255}, "saydamlık ya hep ya hiç")

    def test_main_colour_stays_dominant_when_fully_lit(self):
        """Işığa dönen pozda (yerde yatma) bölgenin tamamı ışık tonuna dönmesin: ton kayması kusuru."""
        from PIL import Image
        from movix import blender3d
        col = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        lit = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        for y in range(2, 10):
            for x in range(2, 10):
                col.putpixel((x, y), blender3d._rgb("#442434") + (255,))
                lit.putpixel((x, y), (200 + x * 5, 200 + x * 5, 200 + x * 5, 255))   # hepsi eşik üstü
        out = blender3d.shade(col, lit)
        px = [p[:3] for p in out.get_flattened_data() if p[3]]
        light = sum(1 for p in px if p == blender3d._rgb("#854c30"))
        self.assertGreater(light, 0, "en parlak kısım yine ışık tonu")
        self.assertLessEqual(light / len(px), blender3d.LIGHT_MAX + 0.05)

    def test_orphan_pixels_are_cleaned(self):
        from PIL import Image
        from movix import blender3d
        im = Image.new("RGBA", (5, 5), (48, 52, 109, 255))
        im.putpixel((2, 2), (218, 212, 94, 255))
        self.assertEqual(blender3d.clean_orphans(im).getpixel((2, 2)), (48, 52, 109, 255))

    def test_every_ramp_stays_in_palette(self):
        from movix import blender3d
        self.assertEqual(set(blender3d.RAMPS), set(blender3d.DB16))
        for sh, li in blender3d.RAMPS.values():
            self.assertIn(sh, blender3d.DB16)
            self.assertIn(li, blender3d.DB16)

    def test_render_matches_game_sheet_format(self):
        from movix import blender3d
        if not config.find_blender():
            self.skipTest("Blender yok")
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            res = blender3d.make_character({"hair": "short"}, "test/hero", Path(tmp), anims={"idle": 2, "walk": 4})
            self.assertEqual([r["animation"] for r in res], ["Idle_Loop", "Walk_Loop"])
            for r in res:
                im = Image.open(r["png"])
                fw, fh = r["frame_size"]
                self.assertEqual(im.size, (fw * r["frames"], fh * 8), "satır = 8 yön, sütun = kare")
                self.assertEqual(r["directions"][0], "right")
                self.assertTrue(fh - 6 <= r["pivot"][1] <= fh, "pivot ayakta")
                self.assertTrue(26 <= fh <= 44, fh)
                rows = [im.crop((0, i * fh, fw, (i + 1) * fh)).tobytes() for i in range(8)]
                self.assertGreater(len(set(rows)), 4, "yönler birbirinden farklı")

    def test_mcp_character3d_tool_and_app_event(self):
        from movix import blender3d, pixel_mcp
        if not config.find_blender():
            self.skipTest("Blender yok")
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("MOVIX_DOCS")
            os.environ["MOVIX_DOCS"] = tmp
            try:
                events = []
                srv = pixel_mcp.PixelMCP(on_event=events.append)
                guide = srv.call_tool("character3d_guide", {})["content"][0]["text"]
                for w in ("joint", "elbow.R", "DawnBringer", "Sword_Attack", "create_character3d"):
                    self.assertIn(w, guide)
                self.assertTrue(srv.call_tool("create_character3d", {"key": "x"})["isError"])
                res = srv.call_tool("create_character3d", {"key": "enemies/Test Knight", "spec": {"hair": "slick", "parts": [
                    {"name": "cape", "joint": "chest", "size": [0.6, 0.05, 0.8], "offset": [0, 0.19, -0.24], "taper": 0.6,
                     "sway": 20, "color": "#d04648"}]},
                                                           "anims": ["idle", "attack"]})
                self.assertFalse(res.get("isError"), res)
                text = res["content"][0]["text"]
                self.assertIn('enemies/test_knight/Sword_Attack_32_three_quarter: frame', text)
                self.assertEqual(res["content"][1]["type"], "image")
                self.assertIn("KALİTE KONTROLÜ", text)
                self.assertIn("silah", text, "saldırı var, silah yok uyarısı")
                self.assertEqual(events[-1], {"type": "char3d", "key": "enemies/test_knight"})
                folder = blender3d.characters_root() / "enemies/test_knight"
                self.assertTrue((folder / "spec.json").exists())
                self.assertEqual(len(blender3d.front_frames(folder, "Idle_Loop")), 4)
            finally:
                if old is None:
                    os.environ.pop("MOVIX_DOCS", None)
                else:
                    os.environ["MOVIX_DOCS"] = old



class TestQuality(unittest.TestCase):
    """Kalite kontrolü: temiz sheet geçer, ton kayması/yarı saydamlık/eksik silah yakalanır, MCP raporu ve görseli döner."""

    @staticmethod
    def _sheet(folder, anim="Idle_Loop", frames=6, colors=None, loop=True, alpha=255):
        """Her karede gövde (üst) + bacak (alt) dikdörtgeni; colors[i] = (gövde, bacak) i. karede."""
        from PIL import Image
        from movix import blender3d as b3
        fw, fh = 12, 20
        colors = colors or [("#442434", "#30346d")] * frames
        im = Image.new("RGBA", (fw * frames, fh * 8), (0, 0, 0, 0))
        for r in range(8):
            for c in range(frames):
                f = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
                for y in range(2, 18):
                    for x in range(3, 9):
                        col = colors[c][0] if y < 10 else colors[c][1]
                        f.putpixel((x, y), b3._rgb(col) + (alpha,))
                f = b3.outline(f)
                im.alpha_composite(f, (c * fw, r * fh))
        stem = "%s_32_three_quarter" % anim
        im.save(Path(folder) / (stem + ".png"))
        (Path(folder) / (stem + ".json")).write_text(json.dumps({
            "animation": anim, "frames": frames, "frame_size": [fw, fh], "pivot": [6, 18], "loop": loop,
            "durations": [0.1] * frames, "directions": b3.DIRS}), encoding="utf-8")

    def test_clean_sheet_passes(self):
        from movix.blender3d import qa
        with tempfile.TemporaryDirectory() as tmp:
            self._sheet(tmp)
            rep = qa.check_folder(Path(tmp))
            self.assertTrue(qa.is_clean(rep), rep["issues"])
            self.assertIn("GÖZ KONTROLÜ", qa.report_text(rep))
            self.assertGreater(qa.review_image(Path(tmp)).width, 30)

    def test_tone_swap_is_caught(self):
        from movix.blender3d import qa
        with tempfile.TemporaryDirectory() as tmp:
            self._sheet(tmp)
            # ölüm: 3. kareden sonra gövde #442434 yerine kendi ışık tonu #854c30
            cols = [("#442434", "#30346d")] * 2 + [("#854c30", "#30346d")] * 4
            self._sheet(tmp, "Death01", 6, cols, loop=False)
            rep = qa.check_folder(Path(tmp))
            msgs = [i for i in rep["issues"] if i[1] == "Death01"]
            self.assertTrue(any(i[0] == qa.WARN and "#854c30" in i[2] for i in msgs), rep["issues"])
            self.assertFalse(qa.is_clean(rep))

    def test_occlusion_is_not_a_tone_swap(self):
        from movix.blender3d import qa
        with tempfile.TemporaryDirectory() as tmp:
            self._sheet(tmp)
            # renk başka bir ana renge döndü (kapanma gibi): kendi rampası değil, uyarı yok
            self._sheet(tmp, "Hit_Chest", 4, [("#30346d", "#30346d")] * 4, loop=False)
            rep = qa.check_folder(Path(tmp))
            self.assertFalse([i for i in rep["issues"] if "ton kayması" in i[2]], rep["issues"])

    def test_semi_transparent_and_broken_outline_are_errors(self):
        from movix.blender3d import qa
        with tempfile.TemporaryDirectory() as tmp:
            self._sheet(tmp, alpha=200)
            rep = qa.check_folder(Path(tmp))
            self.assertTrue(any(i[0] == qa.ERROR and "yarı saydam" in i[2] for i in rep["issues"]), rep["issues"])

    def test_spec_lint(self):
        from movix.blender3d import qa
        bare = qa.lint_spec({"parts": []}, ["idle", "attack"])
        self.assertTrue(any("silah" in m for _l, _w, m in bare))
        armed = qa.lint_spec({"parts": [{"name": "sword", "joint": "elbow.R", "size": [0.05, 0.05, 0.55]}]}, ["attack"])
        self.assertFalse(any("silah" in m for _l, _w, m in armed))
        self.assertTrue(any("#140c1c" in m for _l, _w, m in qa.lint_spec({"colors": {"hair": "#140c1c"}}, ["idle"])))

    def test_mcp_check_tool(self):
        from movix import pixel_mcp
        with tempfile.TemporaryDirectory() as tmp:
            self._sheet(tmp)
            srv = pixel_mcp.PixelMCP()
            res = srv.call_tool("check_character3d", {"folder": tmp})
            self.assertFalse(res.get("isError"), res)
            self.assertIn("KALİTE KONTROLÜ: 0 hata, 0 uyarı", res["content"][0]["text"])
            self.assertEqual(res["content"][1]["type"], "image")
            self.assertTrue(srv.call_tool("check_character3d", {})["isError"])
            self.assertTrue(srv.call_tool("check_character3d", {"folder": tmp + "/yok"})["isError"])


class TestStyleMode(unittest.TestCase):
    """Tarz modu (db16): 16x16 hücre, DB16 kilidi, dış çizgi, kalite kontrolü ve hücre sayfası olarak dışa aktarma."""

    GRAVE = {"name": "rm test grave", "category": "prop", "size": [16, 16], "style": "db16",
             "materials": {"stone": "$stone", "moss": "$grass"}, "vars": {"h": "rand(9, 12)", "wd": "rand(7, 9)"},
             "layers": [{"op": "rect", "m": "stone", "x": "8 - wd // 2", "y": "15 - h", "w": "wd", "h": "h"},
                        {"op": "ellipse", "m": "stone", "cx": 8, "cy": "15 - h", "rx": "wd // 2", "ry": 2},
                        {"op": "rect", "m": "moss", "x": "8 - wd // 2", "y": 13, "w": "wd", "h": 2}]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old
        self.tmp.cleanup()

    def test_theme_is_db16(self):
        from movix.blender3d import DB16
        from movix.pixel import themes
        th = themes.get("db16")
        for role in themes.ROLES:
            self.assertIn(th[role], DB16, role)

    def test_render_locks_palette_and_size(self):
        from movix.blender3d import DB16, _rgb
        from movix.pixel import blueprint
        im = blueprint.render(self.GRAVE, 3)[0][0]
        self.assertEqual(im.size, (16, 16))
        px = [p for p in im.get_flattened_data() if p[3]]
        self.assertTrue({p[:3] for p in px} <= {_rgb(c) for c in DB16})
        self.assertEqual({p[3] for p in im.get_flattened_data()}, {0, 255})
        self.assertIn(_rgb("#140c1c"), {p[:3] for p in px}, "dış çizgi #140c1c")
        with self.assertRaises(ValueError):
            blueprint.validate({**self.GRAVE, "size": [24, 24]})

    def test_check_passes_good_and_catches_bad(self):
        from PIL import Image
        from movix.pixel import blueprint, pixstyle
        good = [blueprint.render(self.GRAVE, s)[0][0] for s in range(4)]
        self.assertTrue(pixstyle.is_clean(pixstyle.check_variants(good)), pixstyle.check_variants(good))
        # küçük, havada, koyu ve hep aynı
        bad = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        for y in range(3, 6):
            for x in range(6, 9):
                bad.putpixel((x, y), (68, 36, 52, 255))
        iss = pixstyle.check_variants([bad, bad, bad])
        text = " ".join(m for _l, _w, m in iss)
        for w in ("dolu", "havada", "koyu", "aynı resmi"):
            self.assertIn(w, text)
        semi = Image.new("RGBA", (16, 16), (117, 113, 97, 120))
        self.assertTrue(any(l == pixstyle.ERROR for l, _m in pixstyle.check_cell(semi)))
        self.assertTrue(any(l == pixstyle.ERROR for l, _m in pixstyle.check_cell(Image.new("RGBA", (20, 20)))))

    def test_mcp_create_check_and_export(self):
        from PIL import Image
        from movix import pixel_mcp
        srv = pixel_mcp.PixelMCP()
        self.assertIn("STYLE MODE", srv.call_tool("asset_guide", {})["content"][0]["text"])
        res = srv.call_tool("create_blueprint", {"blueprint": self.GRAVE})
        self.assertFalse(res.get("isError"), res)
        self.assertIn("STİL KALİTE KONTROLÜ", res["content"][0]["text"])
        self.assertIn("0 hata, 0 uyarı", res["content"][0]["text"])
        self.assertEqual(res["content"][1]["type"], "image")
        chk = srv.call_tool("check_asset", {"kind": "rm test grave"})
        self.assertIn("STİL KALİTE KONTROLÜ", chk["content"][0]["text"])
        plain = {**self.GRAVE, "name": "rm plain", "size": [20, 20]}
        plain.pop("style")
        srv.call_tool("create_blueprint", {"blueprint": plain})
        exp = srv.call_tool("export_cell_sheet", {"name": "Mezarlık Test", "kinds": ["rm test grave", "rm plain"], "variants": 3})
        self.assertFalse(exp.get("isError"), exp)
        text = exp["content"][0]["text"]
        self.assertIn("rm-test-grave: (0, 0), (1, 0), (2, 0)", text)
        self.assertIn("Not exported: bp:rm-plain", text)
        png = [w for w in text.split() if w.endswith("mezarlik_test.png")][0]
        with Image.open(png) as im:
            self.assertEqual(im.size, (48, 16))
        self.assertTrue(srv.call_tool("export_cell_sheet", {"name": "x", "kinds": ["rm plain"]})["isError"])


class TestStyleEffects(unittest.TestCase):
    """Tarz efektleri: animasyonlu, 8-64 px, animasyon kontrolü ve efekt sayfası olarak dışa aktarma."""

    BOOM = {"name": "fx test boom", "category": "effect", "style": "db16", "size": [26, 26], "frames": 6,
            "durations": [0.05, 0.05, 0.07, 0.08, 0.1, 0.12],
            "materials": {"fire": {"color": "#d27d2c", "flat": True}, "core": {"color": "#dad45e", "flat": True}},
            "vars": {}, "layers": [
                {"op": "ellipse", "m": "fire", "cx": 13, "cy": 13, "rx": "max(1, 11 - abs(f - 2) * 3)", "ry": "max(1, 11 - abs(f - 2) * 3)"},
                {"op": "ellipse", "m": "core", "cx": 13, "cy": 13, "rx": "max(1, 6 - abs(f - 2) * 2)", "ry": "max(1, 6 - abs(f - 2) * 2)", "if": "f < 4"}]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old
        self.tmp.cleanup()

    def test_effect_sizes(self):
        from movix.pixel import blueprint
        clean, _w = blueprint.validate(self.BOOM)
        self.assertTrue(clean["outline"])
        self.assertFalse(clean["loop"])
        with self.assertRaises(ValueError):
            blueprint.validate({**self.BOOM, "size": [80, 80]})
        frames = blueprint.render(self.BOOM, 0)[0]
        self.assertEqual([f.size for f in frames], [(26, 26)] * 6)

    def test_animation_check(self):
        from movix.pixel import blueprint, pixstyle
        frames = blueprint.render(self.BOOM, 0)[0]
        self.assertTrue(pixstyle.is_clean(pixstyle.check_animation(frames, False, self.BOOM["durations"])),
                        pixstyle.check_animation(frames, False, self.BOOM["durations"]))
        # büyük başlayıp sönmeden biten "patlama": iki uyarı
        flat = blueprint.render({**self.BOOM, "name": "fx flat", "layers": [
            {"op": "ellipse", "m": "fire", "cx": 13, "cy": 13, "rx": 10, "ry": 10},
            {"op": "pixel", "m": "core", "x": "2 + f", "y": 2}]}, 0)[0]
        msgs = " ".join(m for _l, _w, m in pixstyle.check_animation(flat, False, [0.1] * 6))
        self.assertIn("büyük başlıyor", msgs)
        self.assertIn("sönmeden", msgs)
        # ortada boş kare hata
        gap = list(frames)
        gap[2] = gap[2].copy()
        gap[2].paste((0, 0, 0, 0), (0, 0, 26, 26))
        self.assertTrue(any(l == pixstyle.ERROR for l, _w, _m in pixstyle.check_animation(gap, False, [0.1] * 6)))
        # döngüde sert dikiş: sürekli büyüyen daire, son kareden ilke sıçrar
        grow = blueprint.render({**self.BOOM, "name": "fx grow", "loop": True, "layers": [
            {"op": "ellipse", "m": "fire", "cx": 13, "cy": 13, "rx": "2 + f * 2", "ry": "2 + f * 2"}]}, 0)[0]
        self.assertIn("döngü", [w for _l, w, _m in pixstyle.check_animation(grow, True, [0.1] * 6)])
        self.assertNotIn("döngü", [w for _l, w, _m in pixstyle.check_animation(frames, True, [0.1] * 6)], "yumuşak dikiş")

    def test_profile_references(self):
        from movix.pixel import blueprint, pixstyle
        frames = blueprint.render(self.BOOM, 0)[0]
        self.assertEqual(pixstyle.reference_effect(), [], "yerleşik profilde referans yok")
        ref = pixstyle.export_effect("ref boom", self.BOOM, frames, Path(self.tmp.name) / "ref")
        cells = Path(self.tmp.name) / "decor"
        cells.mkdir()
        frames[2].crop((5, 5, 21, 21)).save(cells / "a.png")
        pf = dict(pixstyle.BUILTIN, reference_effect=ref["json"], reference_dir=str(cells))
        self.assertEqual(len(pixstyle.reference_effect(pf)), 6)
        self.assertEqual(len(pixstyle.neighbours(3, pf)), 1)
        self.assertGreater(pixstyle.fx_review_image(frames, pf=pf).height, pixstyle.fx_review_image(frames).height)

    def test_mcp_effect_create_and_export(self):
        from PIL import Image
        from movix import pixel_mcp
        srv = pixel_mcp.PixelMCP()
        self.assertIn("STYLE EFFECTS", srv.call_tool("asset_guide", {})["content"][0]["text"])
        res = srv.call_tool("create_blueprint", {"blueprint": self.BOOM})
        self.assertFalse(res.get("isError"), res)
        self.assertIn("STİL EFEKT KONTROLÜ", res["content"][0]["text"])
        self.assertIn("0 hata, 0 uyarı", res["content"][0]["text"])
        exp = srv.call_tool("export_effect_sheet", {"kind": "fx test boom", "name": "Bomba Patlama"})
        self.assertFalse(exp.get("isError"), exp)
        text = exp["content"][0]["text"]
        self.assertIn("frame 26x26, 6 frames", text)
        png = [w for w in text.split() if w.endswith("bomba_patlama_26_three_quarter.png")][0]
        with Image.open(png) as im:
            self.assertEqual(im.size, (26 * 6, 26))
        info = json.loads(Path(png).with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual((info["format"], info["kind"], info["frames"], info["loop"]), ("movix.sprites/1", "effect", 6, False))
        self.assertTrue(srv.call_tool("export_effect_sheet", {"kind": "nothing"})["isError"])


class TestNoApi(unittest.TestCase):
    """API yok: uygulama Claude CLI'yi hiç çalıştırmaz; çizim sohbetten MCP ile gelir ve pencerede olay olarak görünür."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_env = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old_env
        self.tmp.cleanup()

    def test_cli_never_runs(self):
        import subprocess
        from unittest import mock
        from movix import claude_runner
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("CLI çalıştırıldı")),                 mock.patch.object(subprocess, "run", side_effect=AssertionError("CLI çalıştırıldı")):
            self.assertFalse(claude_runner.logged_in())
            with self.assertRaises(claude_runner.ClaudeError):
                claude_runner.ask("merhaba")
            with self.assertRaises(claude_runner.ClaudeError):
                claude_runner.ask_json("{}")

    def test_mcp_instructions_need_no_extra_prompt(self):
        """Kullanıcı yalnız "Movix ile X çiz" der; sunucu yönergeleri Claude'a yolu tarif eder."""
        from movix import pixel_mcp
        for word in ("asset_guide", "create_blueprint", "pack_create", "pack_set_piece", "pack_export", "pixel_guide"):
            self.assertIn(word, pixel_mcp.INSTRUCTIONS)
        res = pixel_mcp.PixelMCP().handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(res["result"]["instructions"], pixel_mcp.INSTRUCTIONS)

    def test_mcp_calls_emit_events_for_the_window(self):
        from movix import pixel_mcp
        from movix.pixel import blueprint
        events = []
        srv = pixel_mcp.PixelMCP(on_event=events.append)
        bp = dict(blueprint.EXAMPLES[0], name="Neon Cactus")
        res = srv.call_tool("create_blueprint", {"blueprint": bp, "theme": "desert"})
        self.assertFalse(res.get("isError"), res)
        self.assertEqual(events[-1], {"type": "asset", "kind_id": "bp:neon-cactus", "theme": "desert"})
        n = len(events)
        self.assertTrue(srv.call_tool("create_blueprint", {"blueprint": "bozuk"})["isError"])
        self.assertEqual(len(events), n, "hatalı çağrı olay üretmez")
        srv.call_tool("pack_create", {"name": "Neon Desert", "pieces": [{"name": "sand", "category": "tile", "size": [16, 16]}]})
        self.assertEqual(events[-1]["type"], "pack")
        srv.call_tool("make_background", {"theme": "desert", "time": "night"})
        self.assertEqual(events[-1]["type"], "background")


class _DocsTmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("MOVIX_DOCS")
        os.environ["MOVIX_DOCS"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("MOVIX_DOCS", None)
        else:
            os.environ["MOVIX_DOCS"] = self.old
        self.tmp.cleanup()


GEM = {"name": "test gem", "category": "item", "style": "db16", "size": [16, 16],
       "materials": {"gem": "#597dce", "band": "#8595a1"},
       "layers": [{"op": "ellipse", "m": "gem", "cx": 8, "cy": 7, "rx": 5, "ry": 5},
                  {"op": "rect", "m": "band", "x": 4, "y": 12, "w": 8, "h": 2}]}


class TestFeedback(_DocsTmp):
    """Pencereden beğen/düzelt notu: dosyada saklanır, Claude MCP ile okur ve kapatır (API yok)."""

    def test_store_and_resolve(self):
        from movix import feedback
        t = feedback.target_of({"kind_id": "bp:olu-agac", "name": "Ölü ağaç", "seed": 2})
        self.assertIn("get_blueprint bp:olu-agac", t["how"])
        fix = feedback.add(t, "fix", "  dallar daha ince  ")
        feedback.add(feedback.target_of({"route": "char3d", "name": "enemies/wolf"}), "ok")
        self.assertEqual(fix["note"], "dallar daha ince")
        self.assertEqual([i["id"] for i in feedback.pending()], [fix["id"]])
        self.assertEqual(len(feedback.liked()), 1)
        with self.assertRaises(ValueError):
            feedback.add(t, "belki")
        self.assertEqual(feedback.resolve(fix["id"], "inceltildi")["status"], "done")
        self.assertEqual(feedback.pending(), [])
        self.assertIsNone(feedback.resolve("yok", "x"))

    def test_mcp_tools(self):
        from movix import feedback, pixel_mcp
        events = []
        srv = pixel_mcp.PixelMCP(on_event=events.append)
        item = feedback.add(feedback.target_of({"kind_id": "bp:x"}), "fix", "daha koyu")
        txt = srv.call_tool("get_feedback", {})["content"][0]["text"]
        self.assertIn(item["id"], txt)
        self.assertIn("daha koyu", txt)
        self.assertTrue(srv.call_tool("resolve_feedback", {"id": "yok", "reply": "x"})["isError"])
        res = srv.call_tool("resolve_feedback", {"id": item["id"], "reply": "koyulaştırdım"})
        self.assertFalse(res["isError"])
        self.assertEqual(events[-1], {"type": "feedback"})
        self.assertIn("0 pending", srv.call_tool("get_feedback", {})["content"][0]["text"])


class TestStyles(_DocsTmp):
    """Tarz profili: bir klasörün asset'lerinden palet, dış çizgi, rampa ve eşikler ölçülür; tarifte style ile kullanılır."""

    def _folder(self):
        from PIL import Image, ImageDraw
        from movix import blender3d as b3
        folder = Path(self.tmp.name) / "game_assets"
        folder.mkdir()
        cols = [("#854c30", "#d27d2c"), ("#346524", "#6daa2c"), ("#30346d", "#597dce"), ("#4e4a4e", "#757161")]
        sheet = Image.new("RGBA", (16 * 8, 16), (0, 0, 0, 0))
        for i in range(8):
            base, light = cols[i % 4]
            c = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            d = ImageDraw.Draw(c)
            d.ellipse((3, 3 + i % 2, 12, 14), fill=base)
            d.ellipse((5, 5, 8, 8), fill=light)
            sheet.alpha_composite(b3.outline(c), (16 * i, 0))
        sheet.save(folder / "props.png")
        return folder

    def test_measure_and_use(self):
        from movix.blender3d import DB16
        from movix.pixel import blueprint, styles
        pf = styles.measure("Benim Oyun", self._folder(), 16)
        self.assertEqual(pf["outline"], "#140c1c")
        self.assertTrue(set(pf["palette"]) <= set(DB16), pf["palette"])
        self.assertIn("benim_oyun", styles.all_styles())
        self.assertEqual(styles.get("benim oyun")["cell"], 16)
        self.assertIn("STYLE PROFILE", styles.summary(pf))
        bp = dict(GEM, style="benim_oyun", materials={"gem": "#ff0000", "band": "#00ff00"})
        frame = blueprint.render(bp, 0)[0][0]
        used = {"#%02x%02x%02x" % p[:3] for p in frame.get_flattened_data() if p[3]}
        self.assertTrue(used <= set(pf["palette"]), used)
        with self.assertRaises(ValueError):
            styles.measure("bos", Path(self.tmp.name) / "yok", 16)


class TestVariants(_DocsTmp):
    """Varyant aileleri: aynı çizim, yeni renk ailesi; dış çizgi ve palet korunur, parlaklık yapısı kalır."""

    def test_presets(self):
        from movix.pixel import blueprint, recolor, pixstyle
        base = blueprint.render(GEM, 0)[0][0]
        for name in recolor.PRESETS:
            v = recolor.apply(base, name, pixstyle.BUILTIN)
            used = {"#%02x%02x%02x" % p[:3] for p in v.get_flattened_data() if p[3]}
            self.assertTrue(used <= set(pixstyle.BUILTIN["palette"]), (name, used))
            outline = pixstyle._rgb("#140c1c")
            for a, b in zip(base.get_flattened_data(), v.get_flattened_data()):
                if a[3] and a[:3] == outline:
                    self.assertEqual(a, b, "dış çizgi değişmez")
        fire = recolor.apply(base, "fire", pixstyle.BUILTIN)
        self.assertGreater(recolor.changed_share(base, fire), 0.3)
        w = []
        self.assertIsNone(recolor.normalize("yok-boyle", w))
        self.assertTrue(w)
        rc = recolor.normalize({"rules": [["all", ["#442434", "#d04648"]]]})
        self.assertEqual(recolor.normalize(rc), rc)
        self.assertIn("boss", recolor.presets_text())

    def test_protect_keeps_skin(self):
        from PIL import Image
        from movix.pixel import recolor, pixstyle
        im = Image.new("RGBA", (2, 1))
        im.putpixel((0, 0), (0xd2, 0xaa, 0x99, 255))
        im.putpixel((1, 0), (0x59, 0x7d, 0xce, 255))
        out = recolor.apply(im, {"rules": [["all", ["#442434", "#d04648"]]]}, pixstyle.BUILTIN, protect={"#d2aa99"})
        self.assertEqual(out.getpixel((0, 0)), (0xd2, 0xaa, 0x99, 255))
        self.assertNotEqual(out.getpixel((1, 0)), (0x59, 0x7d, 0xce, 255))

    def test_blueprint_field_and_mcp(self):
        from movix import pixel_mcp
        from movix.pixel import blueprint
        clean, _w = blueprint.validate(dict(GEM, recolor="fire"))
        self.assertEqual(clean["recolor"]["preset"], "fire")
        self.assertNotEqual(blueprint.render(clean, 0)[0][0].tobytes(), blueprint.render(GEM, 0)[0][0].tobytes())
        events = []
        srv = pixel_mcp.PixelMCP(on_event=events.append)
        self.assertFalse(srv.call_tool("create_blueprint", {"blueprint": GEM})["isError"])
        res = srv.call_tool("make_variants", {"kind": "bp:test-gem", "presets": ["fire", "poison"]})
        self.assertFalse(res["isError"], res)
        self.assertIn("bp:test-gem-fire", res["content"][0]["text"])
        self.assertEqual(res["content"][1]["type"], "image")
        self.assertEqual(events[-1]["kind_id"], "bp:test-gem-poison")
        self.assertTrue(srv.call_tool("make_variants", {"kind": "bp:test-gem"})["isError"])
        self.assertTrue(srv.call_tool("recolor_character3d", {"key": "yok/boyle", "preset": "boss"})["isError"])

    def test_recolor_character_folder(self):
        from movix import blender3d as b3, pixel_mcp
        folder = b3.characters_root() / "test" / "knight"
        folder.mkdir(parents=True)
        TestQuality._sheet(folder, "Idle_Loop", 4, [("#d04648", "#30346d")] * 4)
        (folder / "spec.json").write_text(json.dumps({"colors": {"skin": "#deeed6"}}), encoding="utf-8")
        res = pixel_mcp.PixelMCP().call_tool("recolor_character3d", {"key": "test/knight", "preset": "ice"})
        self.assertFalse(res["isError"], res)
        new = b3.characters_root() / "test" / "knight_ice"
        self.assertTrue((new / "Idle_Loop_32_three_quarter.png").exists())
        self.assertIn("test/knight_ice/Idle_Loop", res["content"][0]["text"])
        self.assertEqual(json.loads((new / "spec.json").read_text(encoding="utf-8"))["recolor"], "ice")


class TestAutotile(_DocsTmp):
    """Köşe tabanlı 16 karoluk set: dikişsiz, duvar ön yüzü, örnek harita ve MCP aracı."""

    def test_ground_set(self):
        from movix.pixel import autotile, pixstyle
        pf = pixstyle.BUILTIN
        fill = autotile.texture("#854c30", 16, 0, pf)
        base = autotile.texture("#346524", 16, 0, pf)
        tiles = autotile.tileset(fill, base, "ground", pf, 0, 0.3)
        self.assertEqual(len(tiles), 16)
        self.assertEqual(tiles[0].tobytes(), pixstyle.finish(base, pf).tobytes(), "boş köşeler = salt zemin")
        self.assertEqual([i for i in autotile.check(tiles, fill, base, "ground", pf) if i[0] != pixstyle.NOTE], [])
        over = autotile.tileset(fill, None, "ground", pf, 0, 0.3)
        self.assertEqual(over[0].getbbox(), None)
        self.assertEqual([i for i in autotile.check(over, fill, None, "ground", pf) if i[1] == "dikiş"], [])
        demo = autotile.demo_map(tiles, base, autotile.demo_corners(6, 4, 1))
        self.assertEqual(demo.size, (96, 64))

    def test_wall_face_and_contrast(self):
        from movix.pixel import autotile, pixstyle
        pf = pixstyle.BUILTIN
        fill = autotile.texture("#757161", 16, 0, pf)
        base = autotile.texture("#4e4a4e", 16, 0, pf)
        wall = autotile.tile(3, fill, base, "wall", pf)       # üst iki köşe duvar: ön yüz alt yarıda
        ground = autotile.tile(3, fill, base, "ground", pf)
        self.assertNotEqual(wall.crop((0, 8, 16, 13)).tobytes(), ground.crop((0, 8, 16, 13)).tobytes())
        same = autotile.texture("#4e4a4e", 16, 0, pf)
        warn = autotile.check(autotile.tileset(same, base), same, base, "ground", pf)
        self.assertTrue(any(i[1] == "kontrast" for i in warn))

    def test_mcp(self):
        from movix import pixel_mcp
        srv = pixel_mcp.PixelMCP()
        res = srv.call_tool("make_autotile", {"name": "Toprak Yol", "fill": "#854c30", "base": "#346524"})
        self.assertFalse(res["isError"], res)
        self.assertIn("AUTOTILE", res["content"][0]["text"])
        out = Path(self.tmp.name) / "Movix" / "Autotiles"
        self.assertTrue((out / "toprak_yol.png").exists())
        self.assertEqual(json.loads((out / "toprak_yol.json").read_text())["bits"]["BR"], 8)
        self.assertTrue(srv.call_tool("make_autotile", {"name": "x", "fill": "bp:yok"})["isError"])
        self.assertTrue(srv.call_tool("make_autotile", {"name": "x", "fill": "#854c30", "style": "yok"})["isError"])


class TestIcons(unittest.TestCase):
    """UI ikon kuralları: ortalı, kenara değmeyen, sol üstten ışıklı ve setçe aynı boyda."""

    @staticmethod
    def _icon(box, light_tl=True):
        from PIL import Image, ImageDraw
        from movix import blender3d as b3
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = box
        d.rectangle(box, fill="#597dce")
        mx, my = (x0 + x1) // 2, (y0 + y1) // 2
        d.rectangle((x0, y0, mx, my) if light_tl else (mx, my, x1, y1), fill="#6dc2ca")
        d.rectangle((mx + 1, my + 1, x1, y1) if light_tl else (x0, y0, mx - 1, my - 1), fill="#30346d")
        return b3.outline(im)

    def test_rules(self):
        from movix.pixel import pixstyle
        good = pixstyle.check_cell(self._icon((4, 4, 11, 11)), icon=True)
        self.assertFalse([m for _l, m in good if "ışık" in m or "kenar" in m or "ortada" in m], good)
        dark = pixstyle.check_cell(self._icon((4, 4, 11, 11), light_tl=False), icon=True)
        self.assertTrue(any("ışık" in m for _l, m in dark), dark)
        edge = pixstyle.check_cell(self._icon((0, 0, 15, 14)), icon=True)
        self.assertTrue(any("kenar" in m for _l, m in edge), edge)
        side = pixstyle.check_cell(self._icon((0, 3, 7, 12)), icon=True)
        self.assertTrue(any("ortada" in m for _l, m in side), side)
        mixed = pixstyle.check_variants([self._icon((2, 2, 13, 13)), self._icon((6, 6, 10, 10))], icon=True)
        self.assertTrue(any("boyları" in m for _l, _w, m in mixed), mixed)
        self.assertIn("menüde", pixstyle.report_text([], "x", icon=True))


class TestBodies(unittest.TestCase):
    """Yeni gövde tipleri ve animasyonlar: tablo, varsayılanlar, yürüme hızı, spec uyarıları, Blender render'ı."""

    def test_tables(self):
        from movix import blender3d as b3
        for a, name in (("shoot", "Bow_Shoot"), ("bite", "Bite"), ("heavy", "Heavy_Attack"), ("summon", "Summon")):
            self.assertEqual(b3.ANIMS[a][0], name)
            self.assertFalse(b3.ANIMS[a][2])
        self.assertIn("bite", b3.default_anims({"body_type": "quadruped"}))
        self.assertIn("heavy", b3.default_anims({"body_type": "big"}))
        self.assertEqual(b3.default_anims({"body_type": "uzayli"}), b3.DEFAULT_ANIMS)
        self.assertGreater(b3.walk_speed({"body_type": "big"}), b3.walk_speed({}))
        self.assertGreater(b3.walk_speed({"body_type": "flyer"}), 0)
        side = (ROOT / "movix" / "blender3d" / "blender_side.py").read_text(encoding="utf-8")
        for fn in ("pose_shoot", "pose_bite", "pose_heavy", "pose_summon", "build_quadruped", "build_flyer", "q_walk",
                   "f_death"):
            self.assertIn("def %s(" % fn, side)

    def test_lint(self):
        from movix.blender3d import qa
        msgs = [m for _l, _w, m in qa.lint_spec({"parts": []}, ["shoot", "heavy"])]
        self.assertTrue(any("yay" in m for m in msgs))
        self.assertTrue(any("ağır vuruş" in m for m in msgs))
        self.assertEqual(qa.lint_spec({"body_type": "quadruped"}, ["attack", "bite"]), [])
        self.assertTrue(qa.lint_spec({"body_type": "robot"}, []))

    def test_render_quadruped_and_flyer(self):
        if not config.find_blender():
            self.skipTest("Blender yok")
        from movix import blender3d as b3
        from movix.blender3d import qa
        for spec, anims, sheet in (({"body_type": "quadruped", "colors": {"fur": "#854c30", "eyes": "#dad45e"}},
                                    ["idle", "bite", "death"], "Bite"),
                                   ({"body_type": "flyer"}, ["idle", "death"], "Death01")):
            with tempfile.TemporaryDirectory() as tmp:
                res = b3.make_character(spec, "test/x", Path(tmp), anims=anims)
                self.assertEqual(len(res), len(anims))
                self.assertTrue((Path(tmp) / (sheet + "_32_three_quarter.png")).exists())
                rep = qa.check_folder(Path(tmp), spec)
                bad = [i for i in rep["issues"] if i[0] in (qa.ERROR, qa.WARN)]
                self.assertEqual(bad, [], (spec["body_type"], bad))



if __name__ == "__main__":
    unittest.main(verbosity=2)
