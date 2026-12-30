"""Tests for analyze_common.web module."""

import re

from analyze_common import COMMON_CSS
from analyze_common.web import WEB_DIR


def _specificity(selector):
    """(ids, classes, types) of one compound-and-combinator CSS selector:
    :where() counts nothing and :not() counts its argument."""
    s = re.sub(r":where\([^)]*\)", "", selector)
    s = re.sub(r":not\(([^)]*)\)", r"\1", s)
    ids = len(re.findall(r"#[\w-]+", s))
    classes = len(re.findall(r"\.[\w-]+|\[[^\]]*\]|(?<!:):[\w-]+", s))
    rest = re.sub(r"#[\w-]+|\.[\w-]+|\[[^\]]*\]|::?[\w-]+", "", s)
    types = len(re.findall(r"[a-zA-Z][\w-]*", rest))
    return ids, classes, types


class TestCommonCss:
    def test_specificity_counts_the_selector_parts(self):
        assert _specificity(".input-bar button:hover") == (0, 2, 1)
        assert _specificity(".input-bar button:hover:not(:disabled)") == (0, 3, 1)
        assert _specificity(":where(.input-bar) button:hover:not(:disabled)") == (0, 2, 1)
        assert _specificity("#clear-btn:hover:not(:disabled)") == (1, 2, 0)

    def test_hover_faces_yield_to_a_consumer_that_has_not_adopted_them(self):
        """A consumer whose style.css, loaded after this file, still has its
        own `.input-bar button:hover` keeps that hover face: the shared hover
        rules rank no higher than that selector."""
        css = re.sub(r"/\*.*?\*/", "", COMMON_CSS.read_text(encoding="utf-8"), flags=re.S)
        rule = re.search(r"([^{}]+)\{\s*background:\s*var\(--btn-bg-hover\);\s*\}", css)
        selectors = [s.strip() for s in rule.group(1).split(",")]
        assert any(".input-bar" in s for s in selectors)
        assert any(".compare-bar" in s for s in selectors)
        assert any(".save-btn" in s for s in selectors)
        for selector in selectors:
            consumer = ".save-btn:hover" if ".save-btn" in selector else ".input-bar button:hover"
            assert _specificity(selector) <= _specificity(consumer), selector

    def test_copy_hover_yields_to_a_consumer_that_has_not_adopted_it(self):
        css = re.sub(r"/\*.*?\*/", "", COMMON_CSS.read_text(encoding="utf-8"), flags=re.S)
        rule = re.search(r"([^{}]+)\{\s*background:\s*var\(--copy-bg-hover\);\s*\}", css)
        selector = rule.group(1).strip()
        assert ".copy-btn" in selector
        assert _specificity(selector) <= _specificity(".copy-btn:hover")

    def test_input_bar_wraps_at_900px_over_a_consumer_field_flex(self):
        """At 900 px and narrower the bar wraps and the field takes its own
        row, outranking the field's flex in a consumer's style.css."""
        css = re.sub(r"/\*.*?\*/", "", COMMON_CSS.read_text(encoding="utf-8"), flags=re.S)
        block = re.search(r"@media \(max-width: 900px\)\s*\{(.*?)\n\}", css, re.S).group(1)
        rules = dict((s.strip(), b.strip()) for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", block))
        assert rules[".input-bar"] == "flex-wrap: wrap;"
        field = next(s for s in rules if "url-input" in s)
        assert rules[field] == "flex: 1 1 100%;"
        for consumer in (".input-bar #url-input", ".input-bar input"):
            assert _specificity(field) > _specificity(consumer), consumer

    def test_a_tooltip_is_narrowed_to_the_page_without_its_scrollbar(self):
        """A fixed box's 100% leaves out the vertical scrollbar; 100vw counts it."""
        css = re.sub(r"/\*.*?\*/", "", COMMON_CSS.read_text(encoding="utf-8"), flags=re.S)
        block = re.search(r"^\.tip-popup \{(.*?)^\}", css, re.S | re.M).group(1)
        assert "position: fixed;" in block
        assert "max-width: min(300px, calc(100% - 16px));" in block
        assert "vw" not in block

    def test_file_ships_next_to_module(self):
        assert COMMON_CSS.parent == WEB_DIR
        assert COMMON_CSS.is_file()

    def test_braces_balanced(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        assert css.count("{") == css.count("}")

    def test_defines_shared_variables_for_both_themes(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        root = re.search(r":root\s*\{([^}]*)\}", css).group(1)
        dark = re.search(r'\[data-theme="dark"\]\s*\{([^}]*)\}', css).group(1)
        names = lambda body: sorted(re.findall(r"(--[\w-]+)\s*:", body))
        assert names(root) == names(dark)
        assert "--text" in names(root)

    def test_controls_take_the_page_font(self):
        css = re.sub(r"/\*.*?\*/", "", COMMON_CSS.read_text(encoding="utf-8"), flags=re.S)
        rule = re.search(r"([^{}]+)\{\s*font-family:\s*inherit;\s*\}", css)
        assert [s.strip() for s in rule.group(1).split(",")] == ["button", "input", "select", "textarea"]
        names_a_font = re.findall(r"([^{}]+)\{[^{}]*font-family:", css)
        assert sorted(" ".join(selector.split()) for selector in names_a_font) == [
            "body", "body .uplot", "button, input, select, textarea"]

    def test_status_rule_comes_before_its_states(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        assert 0 <= css.index("#status {") < css.index("#status.loading") < css.index("#status.error")
        assert "min-height: 20px;" in re.search(r"#status \{([^}]*)\}", css).group(1)

    def test_input_bar_and_queue_rules_are_in_common_css(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        for selector in ("#submit-btn", "#load-btn", "#add-btn", "#browse-btn", "#clear-btn",
                         ".compare-bar button", ".track-item", ".track-tag", ".track-btn"):
            assert selector in css
        root = re.search(r":root\s*\{([^}]*)\}", css).group(1)
        for name in ("--add-bg", "--add-bg-hover", "--add-fg",
                     "--neutral-bg", "--neutral-bg-hover", "--neutral-fg"):
            assert name + ":" in root


    def test_result_title_and_button_rules_are_in_common_css(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        for selector in (".title-row", ".result-title", ".meta-info", ".save-btn", ".copy-btn"):
            assert selector + " {" in css or selector + ",\n" in css, selector
        root = re.search(r":root\s*\{([^}]*)\}", css).group(1)
        for name in ("--error-bg", "--copy-bg", "--copy-bg-hover", "--copy-border", "--copy-fg"):
            assert name + ":" in root


class TestChartFontFamily:
    @staticmethod
    def _families(text):
        return [family.strip().strip("'\"") for family in text.split(",")]

    def test_ui_js_defines_it_as_a_global_of_the_page(self):
        from analyze_common import UI_JS
        assert re.search(r"^const CHART_FONT_FAMILY = \"[^\"]+\";$", UI_JS.read_text(encoding="utf-8"), re.MULTILINE)

    def test_it_names_the_families_of_the_page_font_in_the_same_order(self):
        from analyze_common import COMMON_CSS, UI_JS
        constant = re.search(r"^const CHART_FONT_FAMILY = \"([^\"]+)\";$", UI_JS.read_text(encoding="utf-8"), re.MULTILINE)
        page = re.search(r"^body \{\n  font-family: ([^;]+);", COMMON_CSS.read_text(encoding="utf-8"), re.MULTILINE)
        assert self._families(constant.group(1)) == self._families(page.group(1))

    def test_uplots_legend_takes_the_page_font(self):
        from analyze_common import COMMON_CSS
        assert re.search(r"^body \.uplot \{ font-family: inherit; \}$", COMMON_CSS.read_text(encoding="utf-8"), re.MULTILINE)

    def test_the_axis_fonts_are_uplots_sizes_in_that_family(self):
        from analyze_common import UI_JS
        assert ('const CHART_AXIS_FONTS = { font: "12px " + CHART_FONT_FAMILY, '
                'labelFont: "bold 12px " + CHART_FONT_FAMILY };') in UI_JS.read_text(encoding="utf-8")


class TestMaxTracks:
    def test_ui_js_mirrors_the_python_value_as_a_global_of_the_page(self):
        from analyze_common import MAX_TRACKS, UI_JS
        found = re.search(r"^window\.MAX_TRACKS = (\d+);$", UI_JS.read_text(encoding="utf-8"), re.MULTILINE)
        assert found and int(found.group(1)) == MAX_TRACKS

    def test_ui_js_leaves_a_consumer_free_to_declare_the_name(self):
        from analyze_common import UI_JS
        assert not re.search(r"^(const|let|var|function) MAX_TRACKS\b", UI_JS.read_text(encoding="utf-8"), re.MULTILINE)


class TestSettingsJs:
    def test_file_ships_next_to_module(self):
        from analyze_common import SETTINGS_JS
        assert SETTINGS_JS.parent == WEB_DIR
        assert SETTINGS_JS.is_file()


class TestUpdateJs:
    def test_file_ships_next_to_module(self):
        from analyze_common import UPDATE_JS
        assert UPDATE_JS.parent == WEB_DIR
        assert UPDATE_JS.is_file()

    def test_both_languages_have_the_same_strings(self):
        from analyze_common import UPDATE_JS
        js = UPDATE_JS.read_text(encoding="utf-8")
        en = re.search(r"\ben: \{(.*?)\n    \},", js, re.S).group(1)
        ja = re.search(r"\bja: \{(.*?)\n    \},", js, re.S).group(1)
        keys = lambda body: sorted(re.findall(r'^\s*"([\w.]+)":', body, re.M))
        assert keys(en) == keys(ja)
        assert "confirm" in keys(en)

    def test_dialog_rules_are_in_common_css(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        for selector in (".settings-toggle", ".settings-scrim", ".settings-box", ".settings-btn"):
            assert selector in css


class TestTitlesMode:
    """What ui.js and common.css agree on; the consumers' browser tests run it."""

    def test_names_and_the_url_field_are_covered_by_the_attribute_ui_js_sets(self):
        from analyze_common import UI_JS
        css, js = COMMON_CSS.read_text(encoding="utf-8"), UI_JS.read_text(encoding="utf-8")
        assert '[data-titles="hide"] #url-input:not(.revealed):not(:placeholder-shown) { -webkit-text-security: disc; }' in css
        assert '[data-titles="hide"] .status-name { display: none; }' in css
        assert 'setAttribute("data-titles", _titlesMode)' in js
        assert 'named.className = "status-name";' in js
        assert js.count('classList.add("revealed")') == 1 and js.count('classList.remove("revealed")') == 2

    def test_the_button_looks_like_the_other_toolbar_buttons(self):
        css = COMMON_CSS.read_text(encoding="utf-8")
        for theme, titles in ((".theme-toggle,", ".titles-toggle,"), (".theme-toggle:hover,", ".titles-toggle:hover,"),
                              (".theme-toggle svg,", ".titles-toggle svg,")):
            assert css.count(theme) == css.count(titles) == 1


class TestSharedScripts:
    def test_files_ship_next_to_module(self):
        from analyze_common import BOOT_JS, I18N_JS, UI_JS
        for path in (BOOT_JS, I18N_JS, UI_JS):
            assert path.parent == WEB_DIR
            assert path.is_file()

    def test_a_tooltip_ends_inside_the_page_clear_of_its_scrollbars(self):
        from analyze_common import UI_JS
        body = re.search(r"^function _showTip\(anchor, text\) \{\n(.*?)^\}$",
                         UI_JS.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL).group(1)
        assert "innerWidth" not in body and "innerHeight" not in body
        # Placed by its drawn size, and its left edge is kept last, so a popup
        # wider than the page ends past the right edge rather than the left.
        assert "var tw = _tipEl.offsetWidth, th = _tipEl.offsetHeight;" in body
        assert re.search(r"var right = document\.documentElement\.clientWidth;\n\s*"
                         r"var bottom = document\.documentElement\.clientHeight;\n\s*"
                         r"if \(left \+ tw > right - 4\) left = right - tw - 4;\n\s*"
                         r"if \(left < 4\) left = 4;\n\s*"
                         r"if \(top \+ th > bottom - 4\) top = r\.top - th - 6;\n", body)

    def test_a_redraw_puts_the_page_back_at_the_scroll_position_it_read_before(self):
        from analyze_common import UI_JS
        body = re.search(r"^function _redrawKeepingFocus\(container, redraw\) \{\n(.*?)^\}$",
                         UI_JS.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL).group(1)
        order = [body.index(text) for text in ("window.scrollX", "window.scrollY", "redraw();", "queueMicrotask(() => window.scrollTo(scrollX, scrollY));")]
        assert order == sorted(order)

    def test_a_redraw_after_a_resize_goes_back_to_the_position_at_the_first_resize_with_a_field_focused(self):
        from analyze_common import UI_JS
        js = UI_JS.read_text(encoding="utf-8")
        function = lambda signature: re.search(r"^function " + re.escape(signature) + r" \{\n(.*?)^\}$", js, re.MULTILINE | re.DOTALL).group(1)
        after, redraw = function("_afterResize(then)"), function("_redrawKeepingFocus(container, redraw)")
        first = re.search(r"if \(_afterResizeTimer === null\) \{\n(.*?)\n  \}\n", after, re.DOTALL).group(1)
        assert re.search(r'active\.tagName === "INPUT" \|\| active\.tagName === "TEXTAREA"\)\) _scrollAtResize = \[window\.scrollX, window\.scrollY\];$', first)
        assert after.count("_scrollAtResize = [") == 1
        run = re.search(r"_afterResizeTimer = setTimeout\(function \(\) \{\n(.*?)\n  \}, 200\);\n$", after, re.DOTALL).group(1)
        assert re.fullmatch(r"\s*_afterResizeTimer = null;\n\s*try \{\n\s*then\(\);\n\s*\} finally \{\n\s*_scrollAtResize = null;\n\s*\}", run)
        assert redraw.index("_scrollAtResize ? _scrollAtResize[0] : window.scrollX") < redraw.index("_scrollAtResize ? _scrollAtResize[1] : window.scrollY") < redraw.index("redraw();")
        listener = re.search(r'^window\.addEventListener\("scroll", function \(\) \{\n(.*?)\n\}\);$', js, re.MULTILINE | re.DOTALL).group(1)
        assert listener.strip() == "if (_scrollAtResize && (window.scrollX !== _scrollAtResize[0] || window.scrollY !== _scrollAtResize[1])) window.scrollTo(_scrollAtResize[0], _scrollAtResize[1]);"
