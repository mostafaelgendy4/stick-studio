"""The page is read before it is used: contrast, links that look like links.

Both faults here were found by a person looking at a screenshot, not by a test, so
these rules exist to make the next one impossible. Contrast is computed from the
palette the stylesheet actually uses, not from a number typed into the test.
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import server  # noqa: E402


def _lum(hex_color):
    h = hex_color.lstrip('#')
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    r, g, b = lin(r), lin(g), lin(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg, bg):
    a, b = _lum(fg), _lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def test_the_field_label_is_comfortably_readable_on_a_card():
    """the label column is what a reader scans; it was 5.02:1 at 11px, which passes
    AA on paper and fails in the eye"""
    r = ratio(server.LABEL, server.CARD_BG)
    assert r >= 7.0, 'label contrast %.2f:1' % r


def test_body_text_on_a_card_is_bright():
    assert ratio('#d6d9e2', server.CARD_BG) >= 7.0


def test_muted_body_text_still_passes_aa():
    assert ratio(server.MUTED, server.PAGE_BG) >= 4.5


def test_links_use_the_accent_and_are_underlined():
    r_page = ratio(server.ACCENT, server.PAGE_BG)
    r_card = ratio(server.ACCENT, server.CARD_BG)
    assert r_page >= 4.5, r_page
    assert r_card >= 4.5, r_card
    assert 'a{color:%s;text-decoration:underline' % server.ACCENT in server.CSS, 'links lost the accent'


def test_links_have_a_visible_focus_state():
    assert 'a:focus-visible' in server.CSS, 'no focus state on links'
    assert 'button:focus-visible' in server.CSS, 'no focus state on buttons'
    assert 'outline:2px solid %s' % server.ACCENT in server.CSS, server.CSS[:200]


def test_the_stylesheet_uses_the_palette_and_not_a_stray_grey():
    assert 'dt{color:%s' % server.LABEL in server.CSS, 'the label colour is not the palette one'
    greys = re.findall(r'color:(#[0-9a-fA-F]{6})', server.CSS)
    known = {server.LABEL, server.MUTED, server.ACCENT, server.BADGE, server.BADGE_EDGE,
             '#d6d9e2', '#c9ccd6', '#ffb3b3', '#b6e6a8', '#e9e9ee', '#12141b', '#5d6270',
             '#9aa0b0', '#7e8496'}
    stray = [g for g in greys if g.lower() not in known]
    assert not stray, 'colours outside the palette: %s' % stray


def test_the_no_engine_badge_is_readable_too():
    assert ratio(server.BADGE, server.CARD_BG) >= 4.5, ratio(server.BADGE, server.CARD_BG)


def test_labels_are_not_microscopic():
    rule = re.search(r'dt\{[^}]*\}', server.CSS).group(0)
    size = float(re.search(r'font-size:([\d.]+)px', rule).group(1))
    assert size >= 11.5, rule
    assert 'font-weight:600' in rule, rule


def test_no_link_is_painted_as_disabled_text():
    pages = {
        'stage one': server.stage_one(server.settings_store.load()),
        'stage two': server.stage_two(server.stage.topics(seed='2026-12-09')[0]),
        'settings': server.settings_page(server.settings_store.load()),
    }
    for name, html in pages.items():
        assert 'class="muted" href' not in html, '%s still has a grey link' % name
        for anchor in re.findall(r'<a [^>]*>', html):
            assert 'class="muted"' not in anchor, (name, anchor)


if __name__ == '__main__':
    failed, total = 0, 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            total += 1
            try:
                fn()
                print('  ok   %s' % name)
            except Exception as e:                      # noqa: BLE001
                failed += 1
                print('  FAIL %s: %s' % (name, e))
    print('%d/%d page rules proved' % (total - failed, total))
    sys.exit(1 if failed else 0)
