"""Tests for clipboard text classification in magpie.kinds."""

from __future__ import annotations

import os
import random
import time

import pytest

from magpie.kinds import LIMIT, Look, look

PROSE_EXAMPLES: list[tuple[str, str]] = [
    # English paragraphs & chat
    ("en_para_nest", "Magpies build large domed nests from thorny twigs, mud, and soft grass high in tall trees."),
    ("en_para_flock", "By late autumn the birds gather along the hedgerows before returning to their winter roosts."),
    ("en_para_multi", "We watched a pair of robins carry moss to the old shed.\nAfter an hour they had lined the whole cup."),
    ("en_chat_short", "Hey, did you see the blue jay on the feeder this morning?"),
    ("en_chat_link", "Check out https://example.org/birds when you get a quiet minute."),
    ("en_chat_slash", "Honestly not sure what happened there /shrug"),
    ("en_email_plain", "Hi Wren,\n\nThanks for sending the nest survey. Let us meet at nine tomorrow.\n\nBest,\nRobin"),
    (
        "en_email_headers",
        "From: robin@example.org\nTo: wren@example.org\nSubject: Nest box repairs\n\nPlease bring nails and cedar planks.",
    ),
    (
        "en_recipe",
        "Seed Cakes\n\nIngredients:\n- 200 g suet\n- 150 g sunflower hearts\n- 80 g rolled oats\n\n"
        "1. Melt the suet gently.\n2. Stir in the seeds and chill.",
    ),
    ("en_bullet_list", "- refill the birdbath\n- hang the suet feeder\n- sweep the porch"),
    ("en_numbered_list", "1. Open the garden gate quietly.\n2. Count the fledglings.\n3. Write down the total."),
    ("en_backtick_cmd", "Run `git status` before you commit the bird census."),
    ("en_backtick_rm", "Use `rm -rf /tmp/old-nests` if the cache grows too large."),
    ("en_select_from", "Select the red one from the list"),
    ("en_if_then", "if you like, then come"),
    ("en_import_taxes", "import taxes are high"),
    ("en_headline_colon", "Field Note: Three kestrels nested on the barn roof this spring."),
    ("en_todo_colon", "TODO: paint the new birdhouse before the rain starts."),
    ("en_function_word", "The function of the domed roof is to shelter the chicks from wind."),
    ("en_class_word", "Our birdwatching class meets at dawn by the river bridge."),
    ("en_const_word", "There is a constant chatter from the starlings in the oak."),
    ("en_semicolon", "The wren sang softly; a moment later, two sparrows joined in."),
    ("en_parens", "The Eurasian magpie (Pica pica) is known for its long tail and bold call."),
    ("en_markdown", "# Spring Bird Count\n\nWe logged **twelve** species near *Example Pond*.\n\n> Quiet mornings work best."),
    ("en_markdown_link", "See [Nest Guide](https://example.org/guide) for dimensions and mounting tips."),
    # Dates, phone numbers, prices, single words, passwords, hex, tables, LaTeX
    ("date_iso", "2026-12-23"),
    ("date_eu", "23.12.2026"),
    ("date_time", "2026-12-23T09:15:00+01:00"),
    ("phone_de", "+49 30 5550192"),
    ("phone_us", "(555) 234-5678"),
    ("price_usd", "$ 19.99"),
    ("price_eur", "42,50 €"),
    ("single_word", "magpie"),
    ("single_word_de", "Zaunkönig"),
    ("password_symbols", "k9#Xm!2pQ$v7&Rz"),
    ("password_mixed", "Wren!84#Nest$9=2"),
    ("hex_0x", "0xdeadbeef"),
    ("hex_color", "#3584e4"),
    (
        "number_table",
        "2022  145  230  18.5\n2023  160  245  19.2\n2024  172  260  20.1",
    ),
    ("latex_eq", "\\begin{equation}\nE = mc^2\n\\end{equation}"),
    ("latex_frac", "$$ \\frac{a + b}{c} = \\sqrt{x^2 + y^2} $$"),
    ("latex_section", "\\section{Nesting Habits}\nIn this note we observe \\textit{Pica pica}."),
    ("empty_string", ""),
    ("whitespace_only", "   \n\t  "),
    ("tiny_json_obj", "{}"),
    ("tiny_json_arr", "[1]"),
    # German prose (at least 22 entries, >= 1/3 of total)
    ("de_para_elster", "Die Elster baut ein kugeliges Nest aus Zweigen und Lehm hoch oben in den Pappeln."),
    ("de_para_amsel", "Am frühen Morgen singt die Amsel auf dem First, während im Garten noch Nebel liegt."),
    ("de_para_multi", "Wir haben heute drei Rotkehlchen am Teich gesehen.\nSie suchten unter dem Laub nach Käfern."),
    ("de_chat_treffen", "Hallo, hast du um 16:30 Zeit für einen kurzen Spaziergang im Park?"),
    ("de_chat_link", "Schau dir später mal https://example.org/voegel an, da stehen gute Tipps."),
    ("de_email_plain", "Hallo Robin,\n\ndanke für die Liste der Nistkästen. Wir sprechen morgen darüber.\n\nViele Grüße,\nLukas"),
    ("de_email_headers", "Von: robin@example.org\nAn: zaunkoenig@example.org\nBetreff: Futterhaus\n\nBitte bringe Sonnenblumenkerne mit."),
    (
        "de_recipe",
        "Vogelfutter\n\nZutaten:\n- 250 g Haferflocken\n- 150 g Kokosfett\n\n1. Fett erwärmen.\n2. Flocken unterrühren.",
    ),
    ("de_list_dash", "- Meisenknödel aufhängen\n- Vogeltränke reinigen\n- Dach prüfen"),
    ("de_list_num", "1. Fernglas einpacken.\n2. Ruhig am Waldrand warten.\n3. Beobachtungen notieren."),
    ("de_headline_colon", "Wichtiger Hinweis: Während der Brutzeit bitte die Hecke nicht schneiden."),
    ("de_backtick", "Führe `ls -la` im Verzeichnis aus, um alle Dateien zu sehen."),
    ("de_semicolon", "Der Specht klopfte am alten Stamm; kurz darauf flog er weiter."),
    ("de_select_phrase", "Wenn du möchtest, dann komm gerne um fünf vorbei."),
    ("de_import_phrase", "Importzölle auf Holz sind in diesem Jahr gestiegen."),
    ("de_markdown", "## Beobachtungen im März\n\nHeute waren **fünf** Stieglitze an den Disteln zu sehen."),
    ("de_question", "Weißt du noch, wo wir letztes Jahr das kleine Nest gefunden haben?"),
    ("de_date_sentence", "Am 14.05.2026 wurden vier junge Turmfalken auf dem Turm beringt."),
    ("de_price_sentence", "Das neue Bestimmungsbuch kostet 24,90 € im Buchhandel."),
    ("de_parens", "Der Kleiber (Sitta europaea) kann kopfüber am Baumstamm hinunterklettern."),
    ("de_note_colon", "Zusammenfassung: Die Population der Spatzen blieb im Winter stabil."),
    ("de_chat_short", "Alles klar, bis gleich am Nordeingang!"),
]

CODE_EXAMPLES: list[tuple[str, str, str]] = [
    # python (4)
    ("py_def", "def count_eggs(nest):\n    return len(nest.eggs)", "python"),
    ("py_class", "class Birdhouse:\n    def __init__(self, width: int):\n        self.width = width", "python"),
    ("py_imports", "from pathlib import Path\nimport json, os", "python"),
    ("py_shebang", "#!/usr/bin/env python3\nprint('magpie')", "python"),
    # bash (4)
    ("sh_git_flag", 'git commit -m "build dome nest"', "bash"),
    ("sh_pipe", "cat /etc/hosts | grep -i example", "bash"),
    ("sh_prompt_dollar", "$ ls -la /tmp/nests", "bash"),
    ("sh_prompt_chevron", "❯ docker ps -a", "bash"),
    ("sh_for_loop", 'for f in *.txt; do echo "$f"; done', "bash"),
    # json (3)
    ("json_obj", '{"species": "magpie", "eggs": 4}', "json"),
    ("json_arr", '["wren", "robin", "jay"]', "json"),
    ("json_multiline", '{\n  "nest": {\n    "twigs": 42\n  }\n}', "json"),
    # html (3)
    ("html_div", '<div class="nest-card">Magpie</div>', "html"),
    ("html_doc", "<!DOCTYPE html>\n<html><body><h1>Birds</h1><p>Wren</p></body></html>", "html"),
    ("html_link", '<a href="https://example.org">Bird Guide</a>', "html"),
    # css (3)
    ("css_inline", ".nest-card { padding: 8px; color: #3584e4; }", "css"),
    ("css_multiline", "body {\n  margin: 0;\n  font-size: 14px;\n}", "css"),
    ("css_root_var", ":root {\n  --nest-bg: #ffffff;\n  --nest-fg: #222222;\n}", "css"),
    # javascript (4)
    ("js_const", "const birds = ['magpie', 'wren'];", "javascript"),
    ("js_function", "function countEggs(nest) {\n  return nest.eggs;\n}", "javascript"),
    ("js_arrow", "const greet = (bird) => {\n  console.log(bird);\n};", "javascript"),
    ("js_import", "import { Nest } from './nest.js';", "javascript"),
    # sql (3)
    ("sql_select", "SELECT species, count(*) FROM sightings WHERE year >= 2025 GROUP BY species;", "sql"),
    ("sql_insert", "INSERT INTO birds (species, eggs) VALUES ('magpie', 4);", "sql"),
    ("sql_create", "CREATE TABLE nests (id INTEGER PRIMARY KEY, tree TEXT NOT NULL);", "sql"),
    # toml (3)
    ("toml_pkg", '[package]\nname = "magpie"\nversion = "0.1.0"', "toml"),
    ("toml_dotted", '[tool.pytest.ini_options]\ntestpaths = ["tests"]\naddopts = "-q"', "toml"),
    ("toml_bare", 'name = "wren"\ntags = ["bird", "nest"]\nenabled = true', "toml"),
    # yaml (3)
    ("yaml_doc", "---\nspecies: magpie\neggs: 4", "yaml"),
    ("yaml_nested", "bird:\n  species: Pica pica\n  migratory: false\n  colors:\n    - black\n    - white", "yaml"),
    ("yaml_list", "nests:\n  - tree: oak\n    height: 12", "yaml"),
    # ini (3)
    ("ini_systemd", "[Service]\nExecStart = /usr/bin/magpie\nRestart = always", "ini"),
    ("ini_comments", "; nest database\n[database]\nhost = localhost\nport = 5432", "ini"),
    ("ini_desktop", "[Desktop Entry]\nName = Magpie Window\nType = Application", "ini"),
    # diff (3)
    ("diff_unified", "--- a/src/nest.py\n+++ b/src/nest.py\n@@ -1,2 +1,2 @@\n-eggs = 3\n+eggs = 4", "diff"),
    ("diff_git", "diff --git a/bird.py b/bird.py\nindex 1111..2222 100644\n--- a/bird.py\n+++ b/bird.py", "diff"),
    ("diff_hunk", "@@ -10,3 +10,4 @@ def fly():\n     return True\n+    # perched", "diff"),
    # xml (3)
    ("xml_decl", '<?xml version="1.0" encoding="UTF-8"?>\n<nest><eggs>4</eggs></nest>', "xml"),
    ("xml_tags", '<bird species="Pica pica"><weight unit="g">210</weight></bird>', "xml"),
    ("xml_multi", "<flock>\n  <member>magpie</member>\n  <member>jay</member>\n</flock>", "xml"),
    # lua (3)
    ("lua_local", "local egg_count = 4", "lua"),
    ("lua_func", 'local function chirp(bird)\n  return bird .. "!"\nend', "lua"),
    ("lua_loop", "for _, bird in ipairs(flock) do\n  print(bird)\nend", "lua"),
    # c (3)
    ("c_hello", '#include <stdio.h>\nint main(void) {\n    printf("nest\\n");\n    return 0;\n}', "c"),
    ("c_header", '#include "nest.h"\nvoid free_nest(struct nest *n);', "c"),
    ("c_define", "#define MAX_EGGS 6\nstatic int count_twigs(int n) { return n * 2; }", "c"),
    # rust (4)
    ("rust_main", 'fn main() {\n    println!("magpie");\n}', "rust"),
    ("rust_let_mut", "let mut total: usize = 0;", "rust"),
    ("rust_struct", "#[derive(Debug)]\nstruct Nest {\n    eggs: u8,\n}", "rust"),
    ("rust_use_fn", "use std::collections::HashMap;\nfn count_birds() -> usize {\n    let a = 1;\n    let b = 2;\n    a + b\n}", "rust"),
    # unclear-language code (2)
    ("unclear_weak", "a = build_nest(twigs)\nif a == 0;\n  reset_cup(a);", ""),
    ("unclear_calls", "  first_val = read_twig(nest)\n  second_val = count_moss(nest)\n  first_val == second_val", ""),
]

UNCLEAR_ALLOWED = {"unclear_weak", "unclear_calls"}

LINK_CASES: list[tuple[str, str, str, str, str]] = [
    # (name, input, expected_kind, expected_target, expected_title)
    ("https_simple", "https://example.org", "link", "https://example.org", "example.org"),
    ("https_www", "https://www.example.org/birds/nest", "link", "https://www.example.org/birds/nest", "example.org"),
    ("https_padded", "  https://docs.example.org/api?page=2#top  ", "link", "https://docs.example.org/api?page=2#top", "docs.example.org"),
    ("http_simple", "http://example.org:8080/status", "link", "http://example.org:8080/status", "example.org"),
    ("http_localhost", "http://localhost:3000/nests", "link", "http://localhost:3000/nests", "localhost"),
    ("http_ipv4", "http://127.0.0.1:8000/", "link", "http://127.0.0.1:8000/", "127.0.0.1"),
    ("http_ipv6", "http://[::1]:8080/health", "link", "http://[::1]:8080/health", "::1"),
    ("ftp_files", "ftp://files.example.org/pub/birds.csv", "link", "ftp://files.example.org/pub/birds.csv", "files.example.org"),
    ("mailto_simple", "mailto:robin@example.org", "link", "mailto:robin@example.org", "example.org"),
    ("mailto_www_subject", "mailto:wren@www.example.org?subject=Nest", "link", "mailto:wren@www.example.org?subject=Nest", "example.org"),
    ("bare_www", "www.example.org", "link", "https://www.example.org", "example.org"),
    ("bare_www_path", "www.birds.example.org/species/magpie", "link", "https://www.birds.example.org/species/magpie", "birds.example.org"),
    ("https_upper_scheme", "HTTPS://WWW.Example.ORG/path", "link", "HTTPS://WWW.Example.ORG/path", "example.org"),
    ("https_userinfo", "https://bird:seed@example.org/feed", "link", "https://bird:seed@example.org/feed", "example.org"),
    ("https_subdomain", "https://sub.domain.example.org/a/b", "link", "https://sub.domain.example.org/a/b", "sub.domain.example.org"),
    # Near misses that must be sentence
    ("miss_javascript_scheme", "javascript:alert(1)", "sentence", "", ""),
    ("miss_data_scheme", "data:text/plain,magpie", "sentence", "", ""),
    ("miss_file_host", "file://example.org/share/nest.txt", "sentence", "", ""),
    ("miss_www_no_dot_after", "www.example", "sentence", "", ""),
    ("miss_www_only", "www.", "sentence", "", ""),
    ("miss_no_host", "https://", "sentence", "", ""),
    ("miss_single_label_host", "http://example", "sentence", "", ""),
    ("miss_double_dot_host", "https://example..org/test", "sentence", "", ""),
    ("miss_numeric_tld", "http://123.456", "sentence", "", ""),
    ("miss_two_links", "https://example.org https://other.example.org", "sentence", "", ""),
    ("miss_sentence_with_link", "Visit https://example.org for nest plans.", "sentence", "", ""),
    ("miss_bare_email", "robin@example.org", "sentence", "", ""),
    ("miss_mailto_no_at", "mailto:robin", "sentence", "", ""),
    ("miss_bad_port", "https://example.org:99999/bad", "sentence", "", ""),
]

HOME = os.path.expanduser("~")

PATH_CASES: list[tuple[str, str, str, str, str]] = [
    # (name, input, expected_kind, expected_target, expected_title)
    ("abs_etc_hosts", "/etc/hosts", "path", "/etc/hosts", "hosts"),
    ("abs_deep", "/usr/local/bin/magpie", "path", "/usr/local/bin/magpie", "magpie"),
    ("abs_trailing_slash", "/var/log/magpie/", "path", "/var/log/magpie/", "magpie"),
    ("abs_line", "/home/robin/src/nest.py:42", "path", "/home/robin/src/nest.py", "nest.py"),
    ("abs_line_col", "/home/robin/src/nest.py:12:5", "path", "/home/robin/src/nest.py", "nest.py"),
    ("tilde_file", "~/notes/magpie.md", "path", f"{HOME}/notes/magpie.md", "magpie.md"),
    ("tilde_line_col", "~/src/bird.py:12:5", "path", f"{HOME}/src/bird.py", "bird.py"),
    ("file_uri_plain", "file:///home/robin/nests.txt", "path", "/home/robin/nests.txt", "nests.txt"),
    ("file_uri_spaces", "file:///home/robin/My%20Nests/egg%20log.txt", "path", "/home/robin/My Nests/egg log.txt", "egg log.txt"),
    ("file_uri_line", "file:///home/robin/nest.py:18", "path", "/home/robin/nest.py", "nest.py"),
    ("quoted_double", '"/home/robin/Field Notes/wren.txt"', "path", "/home/robin/Field Notes/wren.txt", "wren.txt"),
    ("quoted_single", "'/home/robin/Field Notes/wren.txt:10'", "path", "/home/robin/Field Notes/wren.txt", "wren.txt"),
    ("spaced_with_ext", "/home/robin/Bird Atlas/Blue Jay.png", "path", "/home/robin/Bird Atlas/Blue Jay.png", "Blue Jay.png"),
    ("spaced_with_dash_title", "/home/robin/Birds - 2026/summary.pdf", "path", "/home/robin/Birds - 2026/summary.pdf", "summary.pdf"),
    # Near misses that must be sentence
    ("miss_root_only", "/", "sentence", "", ""),
    ("miss_tilde_only", "~/", "sentence", "", ""),
    ("miss_bare_tilde", "~", "sentence", "", ""),
    ("miss_shrug", "/shrug", "sentence", "", ""),
    ("miss_double_slash_comment", "// comment", "sentence", "", ""),
    ("miss_double_slash_path", "//server/share/file.txt", "sentence", "", ""),
    ("miss_flag_after_path", "/etc/x --flag", "sentence", "", ""),
    ("miss_flag_and_words", "/etc/x --flag more words", "sentence", "", ""),
    ("miss_flag_with_ext_later", "/etc/x --flag /tmp/bird.txt", "sentence", "", ""),
    ("miss_two_paths_and", "/a/b.txt and /c/d.txt", "sentence", "", ""),
    ("miss_spaced_no_ext", "/home/robin/a few words without extension", "sentence", "", ""),
    ("miss_quoted_two_paths", '"/a/b.txt" and "/c/d.txt"', "sentence", "", ""),
    ("miss_multiline", "/etc/hosts\n/etc/passwd", "sentence", "", ""),
    ("miss_too_long", "/" + "nest/" * 250 + "egg.txt", "sentence", "", ""),
    ("miss_file_uri_single_comp", "file:///shrug", "sentence", "", ""),
    ("miss_shell_pipe", "/etc/hosts | grep localhost", "sentence", "", ""),
]


@pytest.mark.parametrize(("name", "text"), PROSE_EXAMPLES, ids=[x[0] for x in PROSE_EXAMPLES])
def test_prose_stays_sentence(name: str, text: str) -> None:
    res = look(text)
    assert res == Look("sentence"), f"{name}: got {res!r}"


@pytest.mark.parametrize(("name", "text", "expected_lang"), CODE_EXAMPLES, ids=[x[0] for x in CODE_EXAMPLES])
def test_code_and_language(name: str, text: str, expected_lang: str) -> None:
    res = look(text)
    assert res.kind == "code", f"{name}: expected code, got {res!r}"
    if name in UNCLEAR_ALLOWED:
        assert res.language in ("", expected_lang)
    else:
        assert res.language == expected_lang, f"{name}: expected {expected_lang!r}, got {res.language!r}"
    assert res.target == ""
    assert res.title == ""


@pytest.mark.parametrize(("name", "text", "kind", "target", "title"), LINK_CASES, ids=[x[0] for x in LINK_CASES])
def test_links_and_near_misses(name: str, text: str, kind: str, target: str, title: str) -> None:
    res = look(text)
    assert res == Look(kind=kind, target=target, title=title), f"{name}: got {res!r}"


@pytest.mark.parametrize(("name", "text", "kind", "target", "title"), PATH_CASES, ids=[x[0] for x in PATH_CASES])
def test_paths_and_near_misses(name: str, text: str, kind: str, target: str, title: str) -> None:
    res = look(text)
    assert res == Look(kind=kind, target=target, title=title), f"{name}: got {res!r}"


def test_existing_spaced_path_without_extension_is_path(tmp_path) -> None:
    folder = tmp_path / "My Bird Folder"
    folder.mkdir()
    target = folder / "README"
    target.write_text("Magpie notes\n", encoding="utf-8")

    res = look(str(target))
    assert res == Look("path", target=str(target), title="README")

    with_line = look(f"{target}:7:2")
    assert with_line == Look("path", target=str(target), title="README")


def test_limit_truncates_beyond_4000_chars() -> None:
    assert LIMIT == 4000
    # Valid URL followed by whitespace after 4000 chars: only first 4000 chars are read.
    long_url = "https://example.org/" + "a" * (LIMIT - 20) + " trailing words"
    res = look(long_url)
    assert res.kind == "link"
    assert len(res.target) == LIMIT


def test_large_input_under_5ms() -> None:
    big_prose = ("Magpies gather twigs and moss for their domed nests. " * 4500)[:225_000]
    big_code = ("def count_eggs(nest):\n    return len(nest)\n" * 6000)[:225_000]
    # Warm up once before timing.
    look(big_prose)
    look(big_code)

    for sample in (big_prose, big_code):
        start = time.perf_counter()
        res = look(sample)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        assert elapsed_ms < 5.0, f"took {elapsed_ms:.2f} ms"
        assert res.kind in ("sentence", "code")


def test_never_raises_on_random_latin1_bytes() -> None:
    rng = random.Random(42)
    for _ in range(100):
        length = rng.randint(0, 5000)
        raw = bytes(rng.randrange(256) for _ in range(length)).decode("latin-1")
        res = look(raw)
        assert isinstance(res, Look)
        assert res.kind in ("link", "code", "path", "sentence")


def test_never_raises_on_200_random_unicode_strings() -> None:
    rng = random.Random(99)
    for _ in range(200):
        length = rng.randint(0, 600)
        chars = []
        for _ in range(length):
            cp = rng.randrange(0, 0x110000)
            if 0xD800 <= cp <= 0xDFFF:
                cp = ord("ä")
            chars.append(chr(cp))
        text = "".join(chars)
        res = look(text)
        assert isinstance(res, Look)
        assert res.kind in ("link", "code", "path", "sentence")


@pytest.mark.parametrize(("text", "language"), [
    ("\U000f08c7 ~ \u276f systemctl --user restart nest-counter", "bash"),
    ("~/nests main \u276f git status", "bash"),
    ("robin@nest:~$ ls -la", "bash"),
    ("for nest in nests:\n    print(nest)\n", "python"),
    ('{"nests": [' + "1, " * 3000 + "2]}", "json"),
])
def test_prompts_loops_and_long_json_are_code(text, language):
    assert (look(text).kind, look(text).language) == ("code", language)


@pytest.mark.parametrize("text", ["kitty \u276f nice", "For the garden:\n    water, soil and patience", "robin@nest.example: call me #1 tomorrow"])
def test_things_near_a_prompt_or_a_loop_stay_sentences(text):
    assert look(text).kind == "sentence"
