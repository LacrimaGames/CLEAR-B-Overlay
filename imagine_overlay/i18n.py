"""Languages (Settings, Language): the app's texts in Spanish or Portuguese.

The code keeps its English texts. A text is translated where it is shown: a window's or an
overlay's text (any Tk widget's text or label, a canvas's text, a window title, a message box, the
tray icon's menu). Everything else still sees the English: the error popups (problems.py) find
what went wrong by the English stop messages, and settings, logs and debug reports stay English.

The translations are in assets/lang/<language>.json, {English text: its translation}, made from
the translators' CSV by tools/import_translations.py. assets/lang/keep.json lists every text the
app has (without parts filled in): one without a translation (a name from the glossary, or a text
not translated yet) is shown as it is, and never taken for a text with a part filled in ("Item
Lookup" for "Item {number}", or a whole sentence for "Open {x}"). A text with parts the app fills in ("{name}
is logged in") is a template: the shown text is matched against it and the parts carried over,
wherever the translation puts them. A text with no translation (or a game name: those stay as the
game shows them) is shown in English, so a language that is only partly translated still works.

The language is chosen before the window is built (App.__init__: use()); changing it restarts the
app (Settings, Language), so every window is built in the new one.
"""
import json
import logging
import os
import re

from . import storage

log = logging.getLogger("i18n")

SETTING = "language"
DEFAULT = "en"
LANGS = (("en", "English"), ("es", "Español"), ("pt", "Português"))
NAMES = dict(LANGS)
ALIASES = {"pt-BR": "pt", "pt-PT": "pt"}     # (a choice kept by a try-out that had them apart)
FOLDER = storage.asset("lang")
CACHE_MOST = 4000                 # texts remembered translated (or not); then it starts over
FIELD = re.compile(r"\{[^{}]+\}")     # a part the app fills in, as the English text writes it
WORDS = re.compile(r"[A-Za-z]{2}")    # (a text without two letters together is never translated)

_state = {"lang": DEFAULT, "table": {}, "exact": {}, "templates": [], "cache": {}, "installed": False}


def current():
    return _state["lang"]


def normal(lang):
    """`lang` as one of LANGS' codes (an older or unknown one: its language, or English)."""
    lang = ALIASES.get(lang, lang)
    return lang if lang in NAMES else DEFAULT


def path_of(lang):
    return os.path.join(FOLDER, f"{lang}.json")


KEEP = "keep"                     # assets/lang/keep.json: [the app's texts]


def load_keep():
    """The app's own texts: one without a translation is shown as it is ([] without the file)."""
    try:
        with open(path_of(KEEP), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [t for t in data if isinstance(t, str)] if isinstance(data, list) else []


def available():
    """[(code, name)] of the languages there are: English, and those with a translation file."""
    return [(code, name) for code, name in LANGS if code == DEFAULT or os.path.isfile(path_of(code))]


def load(lang):
    """{English: translation} of `lang` ({} for English, a missing or unreadable file)."""
    if lang == DEFAULT:
        return {}
    try:
        with open(path_of(lang), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        log.warning("no %s translation: %s", lang, e)
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and v.strip() and v != k}


def _template(english, translated):
    """(longest literal part, compiled pattern, [field per group], translated) of a text with fields; None
    if it says too little of its own to be matched safely ("{a} · {b}")."""
    fields = FIELD.findall(english)
    literal = FIELD.split(english)
    words = sum(len(re.findall(r"[A-Za-z]{3,}", part)) for part in literal)
    if words < 1:
        return None
    pattern, names, seen = [], [], {}
    for i, part in enumerate(literal):
        pattern.append(re.escape(part))
        if i < len(fields):
            f = fields[i]
            if f in seen:
                pattern.append(f"(?P={seen[f]})")
            else:
                seen[f] = f"g{len(seen)}"
                names.append(f)
                pattern.append(f"(?P<{seen[f]}>.+?)")
    # (one word of its own, "Store {stacks}": its parts may only be numbers or the app's own
    # texts, or it would take over any text starting that way - "Store in Tank is running")
    return (max(literal, key=len), re.compile("".join(pattern) + r"\Z", re.S), names, translated, words < 2)


def use(lang, table=None, keep=None):
    """Show the app in `lang` from now on (the hooks go in once, for any language but English).
    `keep`: texts shown as they are (default: keep.json, when `table` is read from the files)."""
    lang = normal(lang)
    if keep is None:
        keep = load_keep() if table is None and lang != DEFAULT else []
    table = load(lang) if table is None else dict(table)
    exact = {k: v for k, v in table.items() if not FIELD.search(k)}
    for text in keep:
        exact.setdefault(text, text)              # (found first: no template takes it)
    templates = [t for t in (_template(k, v) for k, v in table.items() if FIELD.search(k)) if t]
    templates.sort(key=lambda t: len(t[0]), reverse=True)        # the most specific first
    _state.update(lang=lang, table=table, exact=exact, templates=templates, cache={})
    if lang != DEFAULT:
        log.info("language: %s (%d texts, %d with parts filled in)", NAMES[lang], len(exact), len(templates))
        install()


def tr(text):
    """`text` as shown in the language in use (as it is, without a translation)."""
    if not isinstance(text, str) or _state["lang"] == DEFAULT or not WORDS.search(text):
        return text
    cache = _state["cache"]
    done = cache.get(text)
    if done is not None:
        return done
    done = _translate(text)
    if len(cache) >= CACHE_MOST:
        cache.clear()
    cache[text] = done
    return done


def filled(english, part):
    """`english` ("{name} is down") in the language in use, with `part` filled in as it is. For a text that
    says too little of its own for tr() once a name is in it: a player's name could be anything."""
    field = FIELD.search(english).group(0)
    return _state["table"].get(english, english).replace(field, part)


NUMBER = re.compile(r"[\d\s.,:%+\-−×x/()]+")      # a part that's only a number (a count, a time, ...)


def _translate(text):
    exact = _state["exact"]
    found = exact.get(text)
    if found is not None:
        return found
    for literal, pattern, names, translated, loose in _state["templates"]:
        if literal not in text:
            continue
        m = pattern.match(text)
        if m and loose and not all(NUMBER.fullmatch(v) or v in exact for v in m.groups()):
            continue
        if m:
            values = {f: exact.get(m.group(f"g{i}"), m.group(f"g{i}")) for i, f in enumerate(names)}
            return FIELD.sub(lambda f: values.get(f.group(0), f.group(0)), translated)
    if "\n" in text:                       # several texts put together, a line each
        lines = text.split("\n")
        out = [_translate(line) if WORDS.search(line) else line for line in lines]
        if out != lines:
            return "\n".join(out)
    return text


# ------------------------------------------------------------------ where texts are shown

TEXT_OPTIONS = ("text", "label")       # widgets' and canvas items' text; menus' entries


def _options(opts):
    if not isinstance(opts, dict) or not any(isinstance(opts.get(k), str) for k in TEXT_OPTIONS):
        return opts
    opts = dict(opts)
    for k in TEXT_OPTIONS:
        if isinstance(opts.get(k), str):
            opts[k] = tr(opts[k])
    return opts


def install():
    """Translate texts on their way to the screen (once; for any language but English)."""
    if _state["installed"]:
        return
    _state["installed"] = True
    import tkinter as tk
    import tkinter.messagebox as mb
    import tkinter.ttk as ttk

    options = tk.Misc._options

    def _tk_options(self, cnf, kw=None):
        return options(self, _options(cnf), _options(kw))
    tk.Misc._options = _tk_options

    format_optdict = ttk._format_optdict

    def _ttk_format_optdict(optdict, script=False, ignore=None):
        return format_optdict(_options(optdict), script, ignore)
    ttk._format_optdict = _ttk_format_optdict

    wm_title = tk.Wm.wm_title

    def _title(self, string=None):
        return wm_title(self, tr(string) if string is not None else None)
    tk.Wm.wm_title = tk.Wm.title = _title

    show = mb._show

    def _show(title=None, message=None, _icon=None, _type=None, **options):
        if isinstance(options.get("detail"), str):
            options["detail"] = tr(options["detail"])
        return show(tr(title), tr(message), _icon, _type, **options)
    mb._show = _show
