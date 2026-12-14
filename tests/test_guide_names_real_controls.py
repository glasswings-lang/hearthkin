# SPDX-License-Identifier: CC0-1.0
"""The user guide names only controls that exist (14 Dec 2026).

The person using Hearthkin is blind and follows the guide literally: a
window, a tab, a box's label, an Alt key. On 14 Dec 2026 it followed the
guide to a single "Share with desktop" box that had been split into two on
20 Nov; a review on 22 Nov had found that and 36 other places, and 27 were
never fixed. Nothing checked the guide against the windows. This does.

What's checked, in docs/user-guide.html:
  * every bold phrase shaped like a control name (short, not a sentence)
    is text the program actually shows somewhere (a label, a menu item, a
    button, a choice), or is on NOT_CONTROLS below, a reviewed list of
    bold phrases that are emphasis, headings or other programs' words;
  * every step of a bold path ("Kin settings -> Tools -> ...") is real;
  * a bold control followed by its Alt key has that key: the label in the
    code carries "&" before that letter.

What it can't check: whether the guide describes what a control DOES
correctly. That still needs a read against the code.

Text the program shows is every string in its code that isn't a
docstring, plus the installer script. A label left only in a comment or a
docstring doesn't count.

Run: python tests/test_guide_names_real_controls.py
"""

import ast
import html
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


# Bold phrases that look like names but aren't controls: emphasis, the
# guide's own headings, other programs' words, values the program fills in.
# Adding one here is a decision: it means "this is not a control name".
NOT_CONTROLS = {
    "as a file", "as a photo", "continuing a turn", "couldn't be delivered",
    "ctrl+b", "date line", "going forward", "group commands",
    "heads-up: this box is not hidden", "hearthkin is closed",
    "hearthkin is open, and the tick-box is off",
    "hearthkin is open, and the tick-box is on",
    "if the machine isn't on your home network", "if the name matches nothing",
    "images, links and web lookups", "jpg, png, gif, or webp",
    "nothing is installed on this computer for it", "on windows or linux",
    "on a mac", "one image per turn", "other online services you add",
    "part 1 is all most people need", "part 1 — start here",
    "part 2 — for the person who set this up", "part 3 — reference & help",
    "per-kin enable", "per-user tool bucket", "per-user webcam permission",
    "real clock times", "speech and sound", "telegram groups and discord channels",
    "text documents", "the export also carries claude's own memory of you",
    "the first time only", "the install-wide copy", "the kin's own copy",
    "the tone is the signal to start speaking", "this is the first place to look",
    "turns already present are left alone", "unknown sender",
    "what it does there stays in its history",
    "when a reply comes from a different model", "at tending time",
    "desktop notification", "forward from where distillation left off",
    "nightly journal", "on by default and independent of the reply chime",
    "only if you install from source", "pauses rather than dying",
    "per person, when you add them", "re-grounding", "reasoning trace",
    "still tripped", "three or four turns", "to that reply",
    "unbroken stretch from the very beginning of the prompt", "village",
    "warns you before quitting", "weekly self-check", "windows' own copy",
    "openrouter (remote)",
    # Built from a service's name in Preferences (frame/prefs_mixin.py:
    # f"Edit {label}...", f"Test {label}"), checked by hand 14 Dec 2026.
    "edit openrouter api key", "test openrouter api key",
    # Other programs' menus.
    "claude.ai", "settings", "privacy", "export data",
}


def _ui_text():
    """Every string the program can show: string constants that aren't
    docstrings, in the app's own code, and the installer script."""
    files = (list(ROOT.glob("*.py")) + [ROOT / "hearthkin.pyw"]
             + list((ROOT / "dialogs").glob("*.py"))
             + list((ROOT / "frame").glob("*.py"))
             + list((ROOT / "tools").glob("*.py"))
             + list((ROOT / "importers").glob("*.py")))
    out = []
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        docs = set()
        for n in ast.walk(tree):
            if (isinstance(n, (ast.Module, ast.FunctionDef,
                               ast.AsyncFunctionDef, ast.ClassDef))
                    and n.body and isinstance(n.body[0], ast.Expr)
                    and isinstance(getattr(n.body[0], "value", None),
                                   ast.Constant)):
                docs.add(id(n.body[0].value))
        for n in ast.walk(tree):
            if id(n) in docs:
                continue
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                out.append(n.value)
            elif isinstance(n, ast.JoinedStr):
                out.append("".join(v.value if isinstance(v, ast.Constant)
                                   else "\x00" for v in n.values))
    iss = ROOT / "installer" / "Hearthkin.iss"
    if iss.is_file():
        out.extend(iss.read_text(encoding="utf-8", errors="ignore").splitlines())
    return out


def _code_norm(s):
    """A label as it's read out: "&" marks the Alt key ("&&" is a real
    ampersand), a tab starts the shortcut, "..." and a closing ":" aren't
    read as part of the name."""
    s = s.replace("&&", "\x01").replace("&", "").replace("\x01", "&")
    s = s.split("\t")[0]
    return _tidy(s)


def _tidy(s):
    s = s.replace("…", "...").replace("’", "'")
    s = s.strip().rstrip(":").replace("...", "").strip().strip('"').strip()
    return re.sub(r"\s+", " ", s).casefold()


def _looks_like_a_name(s):
    s = s.strip()
    if not s or s.endswith((".", ":", "?", "!", ";", ",")):
        return False
    if s.startswith('"') and not s.endswith('"'):
        return False
    if len(s.split()) > 9:
        return False
    if any(c.isdigit() for c in s) and len(s) < 25 and "…" not in s:
        return False   # a number, a price, a size
    return True


strings = _ui_text()
blob = "\n".join(_code_norm(s) for s in strings)
guide = (ROOT / "docs" / "user-guide.html").read_text(encoding="utf-8")
bolds = [html.unescape(b) for b in
         re.findall(r"<strong>([^<]{2,200})</strong>", guide)]


# A label built from a name ("Edit {provider}...") is a pattern: the
# filled-in part can be anything.
patterns = []
for s in strings:
    if "\x00" in s:
        bits = [re.escape(_code_norm(b)) for b in s.split("\x00")]
        if sum(len(b) for b in bits) >= 4:
            patterns.append(re.compile(r"\s*.+?\s*".join(bits)))


def _fits_pattern(t):
    """True if `t` is a built label: it fits a pattern AND most of it is
    the pattern's fixed words, so "{a} {b}" can't swallow any phrase."""
    for p in patterns:
        m = p.fullmatch(t)
        if m is None:
            continue
        fixed = len(re.sub(r"\\s\*\.\+\?\\s\*", "", p.pattern)
                    .replace("\\", ""))
        if fixed >= 0.6 * len(t):
            return True
    return False


def known(phrase):
    t = _tidy(phrase)
    return ((not t) or t in NOT_CONTROLS or t in blob or _fits_pattern(t))


# 1. Names.
missing = []
for b in sorted(set(bolds)):
    if "→" in b:
        continue
    if _looks_like_a_name(b) and not known(b):
        missing.append(b)
check("every control the guide names in bold is one the program shows",
      not missing, "\n".join(missing))

# 2. Paths.
bad_steps = []
for b in sorted(set(bolds)):
    if "→" not in b:
        continue
    for step in b.split("→"):
        step = step.strip()
        if step.lower().startswith("the easy way"):
            step = step.split(" is ", 1)[-1]
        if not known(step):
            bad_steps.append(f"{b}  (step: {step})")
check("every step of every bold path is a real menu, tab or button",
      not bad_steps, "\n".join(bad_steps))

# 3. Alt keys.
labels = {}
for s in strings:
    if "&" in s.replace("&&", ""):
        labels.setdefault(_code_norm(s), set()).add(s)
wrong_keys = []
for lab, key in re.findall(
        r"<strong>([^<]{2,160})</strong>\s*\(?\s*<kbd>Alt</kbd>\s*\+\s*"
        r"<kbd>([A-Za-z0-9])</kbd>(?!\s*then)", guide):
    # "Alt+T then W" is a menu, then its item: not this control's own key.
    name = _tidy(html.unescape(lab).split("→")[-1])
    hits = [raw for norm, raws in labels.items()
            if norm == name or norm.startswith(name) for raw in raws]
    if not hits:
        continue      # not a labelled control (check 1 covers the name)
    if not any(re.search(r"(?<!&)&" + re.escape(key), raw, re.I)
               for raw in hits):
        wrong_keys.append(f"{lab}: guide says Alt+{key}, code has "
                          + "; ".join(sorted(hits))[:200])
check("every Alt key the guide gives for a control is that control's key",
      not wrong_keys, "\n".join(wrong_keys))

# 4. Every editable prompt is in the guide's list of them.
sys.path.insert(0, str(ROOT))
try:
    import kin_persistence as _kp
    _s = guide.index('id="prompt-list"')
    _seg = guide[_s:guide.index("<h2", _s)]
    unlisted = [k for k in _kp.APP_PROMPT_REGISTRY
                if f"<code>{k}</code>" not in _seg]
except Exception as e:
    unlisted = [f"couldn't check: {e}"]
check("every editable prompt is in the guide's list of them",
      not unlisted, ", ".join(unlisted))

# 5. Links inside the guide go somewhere.
ids = set(re.findall(r'id="([^"]+)"', guide))
broken = sorted(set(re.findall(r'href="#([^"]+)"', guide)) - ids)
check("every link inside the guide goes to a section that exists",
      not broken, ", ".join(broken))

if _fails:
    print(f"\n{len(_fails)} check(s) failed")
    sys.exit(1)
print("\ntest_guide_names_real_controls: all checks passed")
