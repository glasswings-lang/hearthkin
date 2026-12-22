# SPDX-License-Identifier: CC0-1.0
"""No two controls in one window share an Alt letter (14 Dec 2026).

When two controls in a window both mark the same letter with "&", pressing
Alt and that letter doesn't do what either label says: Windows moves between
them and presses neither. For someone using NVDA, a key that works only
sometimes is worse than none. A fresh read of the user guide found about
forty of these across the program; tests/test_mnemonics.py only ever
checked the main window against the menu bar.

Checked here, from the code (no windows are built):
  * every window class in dialogs/ and model_browser.py;
  * each tab of Kin settings (dialogs/edit_kin.py), a tab at a time, since
    only the tab in front takes Alt keys;
  * each tab of Preferences (frame/prefs_mixin.py), a tab at a time;
  * each menu in frame/menus_mixin.py, and the tray menu (tray.py);
  * the main window's header and room buttons (frame/menus_mixin.py,
    frame/rooms_mixin.py).

Two labels count as one control when they're the same text up to and
including the word with the "&" in it: a button that changes its own label
("&Filters..." and "&Filters... (2 active)") isn't a clash with itself.
Labels that can never be on screen together are listed in NEVER_TOGETHER,
each with its reason.

Run: python tests/test_shortcut_letters_unique.py
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_fails = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        if detail:
            print("     " + str(detail).replace("\n", "\n     "))
        _fails.append(label)


# (scope, letter, {label prefixes}) that are never on screen together.
NEVER_TOGETHER = {
    # The kin header shows in kin mode, the room header in room mode
    # (menus_mixin: kin_header_panel.Show(is_kin), room_header_panel the
    # opposite).
    ("main window", "e"): {"Kin s&ettings", "Room s&ettings"},
    # Take photo hides in a room (input_attach_mixin); Auto-continue shows
    # only in a room (rooms_mixin).
    ("main window", "a"): {"T&ake", "&Auto-continue"},
}


def _strings(node):
    """(line, text) of every string literal under `node`, an f-string as one
    piece with "\\x00" where a value goes (its fixed parts aren't counted
    again on their own)."""
    inner = set()
    for n in ast.walk(node):
        if isinstance(n, ast.JoinedStr):
            for v in n.values:
                inner.add(id(v))
    out = []
    for n in ast.walk(node):
        if id(n) in inner:
            continue
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append((n.lineno, n.value))
        elif isinstance(n, ast.JoinedStr):
            out.append((n.lineno, "".join(
                v.value if isinstance(v, ast.Constant) else "\x00"
                for v in n.values)))
    return out


def _key(text):
    """(letter, the label up to the end of its &-word), or None."""
    if (len(text) > 220 or "://" in text or "&amp;" in text
            or "<" in text):
        return None
    t = text.replace("&&", "\x01")
    m = re.search(r"&([A-Za-z0-9])", t)
    if not m:
        return None
    end = m.end()
    while end < len(t) and (t[end].isalnum() or t[end] in "'-"):
        end += 1
    return m.group(1).lower(), t[:end].replace("\x01", "&&")


def clashes(items):
    by = {}
    for line, text in items:
        k = _key(text.split("\t")[0])
        if k:
            by.setdefault(k[0], {}).setdefault(k[1], line)
    return {letter: labels for letter, labels in by.items()
            if len(labels) > 1}


def _scope_report(scope, items, found):
    for letter, labels in clashes(items).items():
        ok = NEVER_TOGETHER.get((scope, letter))
        if ok and set(labels) <= ok:
            continue
        found.append(f"{scope}: Alt+{letter.upper()} is "
                     + ", ".join(f'"{l}" (line {n})'
                                 for l, n in sorted(labels.items(),
                                                    key=lambda x: x[1])))


found = []

# Window classes.
for f in sorted(list((ROOT / "dialogs").glob("*.py"))
                + [ROOT / "model_browser.py"]):
    tree = ast.parse(f.read_text(encoding="utf-8"))
    for c in tree.body:
        if isinstance(c, ast.ClassDef) and c.name != "EditKinDialog":
            _scope_report(f"{f.name} {c.name}", _strings(c), found)

# Kin settings, a tab at a time.
src = (ROOT / "dialogs" / "edit_kin.py").read_text(encoding="utf-8")
tree = ast.parse(src)
cls = next(n for n in tree.body
           if isinstance(n, ast.ClassDef) and n.name == "EditKinDialog")
init = next(n for n in cls.body
            if isinstance(n, ast.FunctionDef) and n.name == "__init__")
page, items, tabs = None, [], 0
for st in init.body:
    items += _strings(st)
    seg = ast.get_source_segment(src, st) or ""
    if "AddPage(" in seg:
        m = re.search(r'AddPage\([^,]+,\s*"([^"]+)"', seg)
        _scope_report(f"Kin settings, {m.group(1) if m else '?'} tab",
                      items, found)
        items, tabs = [], tabs + 1
check("Kin settings' tabs were found (the check can see them)", tabs >= 9,
      tabs)

# Preferences, a tab at a time (tabs since 19 Dec 2026: as one page it had
# more controls than letters). A control's tab is the page it's placed on:
# the first thing passed to it (sound, chat, run, conn). The key rows and
# the semantic search box are built by helpers and sit on Connections.
# The window's Close button ("&Close", the shared dialog builder) is there
# whichever tab is in front, so it counts on every tab.
PREF_TABS = {"sound": "Speech and sound", "chat": "Chatting",
             "run": "Running Hearthkin",
             "conn": "Connections and memory search"}
psrc = (ROOT / "frame" / "prefs_mixin.py").read_text(encoding="utf-8")
ptree = ast.parse(psrc)
per_tab = {t: [] for t in PREF_TABS}
for node in ast.walk(ptree):
    if not isinstance(node, ast.Call):
        continue
    func = getattr(node.func, "attr", "") or getattr(node.func, "id", "")
    first = node.args[0] if node.args else None
    tab = None
    if isinstance(first, ast.Name) and first.id in PREF_TABS:
        tab = first.id
    elif func == "_build_provider_key_row" or (
            isinstance(first, ast.Name) and first.id == "box"):
        tab = "conn"
    if tab and func != "lay_out":
        per_tab[tab] += _strings(node)
for tab, name in PREF_TABS.items():
    check(f"Preferences' {name} tab was found (the check can see it)",
          bool(per_tab[tab]))
    _scope_report(f"Preferences, {name} tab",
                  per_tab[tab] + [(0, "&Close")], found)

# Menus, each menu on its own, and the tray menu.
for fn, scope_name in (("frame/menus_mixin.py", "menu"),
                       ("tray.py", "tray menu")):
    msrc = (ROOT / fn).read_text(encoding="utf-8")
    menus = {}
    for m in re.finditer(
            r'(\w+)\.(?:Append|AppendCheckItem|AppendRadioItem)\(\s*'
            r'[\w.]+,\s*((?:[fr]?"[^"]*"\s*)+)', msrc):
        lab = "".join(re.findall(r'"([^"]*)"', m.group(2)))
        menus.setdefault(m.group(1), []).append((0, lab))
    for var, its in menus.items():
        _scope_report(f"{scope_name} {var}", its, found)
    if fn == "tray.py":
        check("the tray menu was found", bool(menus), menus)
    else:
        check("the main menus were found", len(menus) >= 5, list(menus))

# The main window's header and room buttons, shown together in room mode.
main = []
for fn in ("menus_mixin.py", "rooms_mixin.py"):
    t = (ROOT / "frame" / fn).read_text(encoding="utf-8")
    for m in re.finditer(r'wx\.(?:Button|CheckBox|RadioButton)\(\s*[\w.]+,\s*'
                         r'(?:[\w.]+,\s*)?(?:label=)?((?:"[^"]*"\s*)+)', t):
        main.append((0, "".join(re.findall(r'"([^"]*)"', m.group(1)))))
    for m in re.finditer(r'SetLabel\(\s*((?:"[^"]*"\s*)+)\)', t):
        main.append((0, "".join(re.findall(r'"([^"]*)"', m.group(1)))))
_scope_report("main window", [x for x in main
                              if "New kin" not in x[1]], found)

check("no window has two controls on one Alt letter",
      not found, "\n".join(found))

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_shortcut_letters_unique: all checks passed")
