import gettext, locale, os, subprocess

APP = "mythicos-locale"
SHARE = "/usr/share/mythicos/mythicos-locale"
locale.bindtextdomain(APP, "/usr/share/locale")
gettext.bindtextdomain(APP, "/usr/share/locale")
gettext.textdomain(APP)
_ = gettext.gettext

def _table(name):
    with open(f"{SHARE}/{name}", encoding="utf-8") as f:
        return dict(l.strip().split("=", 1) for l in f if "=" in l)

LANGUAGES, COUNTRIES = _table("languages"), _table("countries")

def normalize(name):
    return name.replace(".utf8", ".UTF-8")

def split(name):
    base, _sep, modifier = name.partition("@")
    code, _sep, country = base.split(".")[0].partition("_")
    if not modifier and "@" in base:
        modifier = base.split("@")[1]
    return code, country.lower(), modifier

def label(name):
    code, country, modifier = split(name)
    text = LANGUAGES.get(code, code)
    if modifier:
        text += f" (@{modifier})"
    if country:
        text += ", " + COUNTRIES.get(country, country)
    return text

def flag(name):
    code, country, _modifier = split(name)
    special = {"ca": "_catalonia", "cy": "_wales", "eu": "_basque", "gl": "_galicia"}
    path = f"/usr/share/iso-flag-png/{special.get(code, country or code)}.png"
    return path if os.path.exists(path) else "/usr/share/iso-flag-png/_generic.png"

def supported():
    with open("/usr/share/i18n/SUPPORTED", encoding="utf-8") as f:
        return [p[0] for p in (l.split() for l in f)
                if len(p) == 2 and p[1] == "UTF-8" and not p[0].startswith("iw_")]

def installed():
    names = subprocess.check_output(["localedef", "--list-archive"], text=True).split()
    valid = set(supported())
    return sorted({normalize(n) for n in names} & valid, key=label)

def missing_packs(name, cache, only_installed=False):
    """Paquets manquants, ou paquets propres à la langue déjà installés."""
    import apt_pkg
    code, country, _modifier = split(name)
    found = []
    with open(f"{SHARE}/language_packs", encoding="utf-8") as f:
        for line in f:
            cols = line.strip().split(":")
            if len(cols) != 4 or cols[1] not in ("", code):
                continue
            _cat, lang, dep, pkg = cols
            if pkg.endswith("-"):
                variants = [pkg + code, f"{pkg}{code}-{country}"]
            else:
                variants = [pkg.replace("LANG", code).replace("COUNTRY", country)]
            for p in variants:
                if p in found or p not in cache or p in ("hunspell-de-de", "hunspell-de-at", "hunspell-de-ch"):
                    continue
                is_in = cache[p].current_state == apt_pkg.CURSTATE_INSTALLED
                if only_installed:
                    if is_in and (lang or "LANG" in pkg):
                        found.append(p)
                elif not is_in and cache[p].has_versions:
                    if not dep or (dep in cache and cache[dep].current_state == apt_pkg.CURSTATE_INSTALLED):
                        found.append(p)
    return found
