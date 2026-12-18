"""Web addresses and the web search fallback."""
import re
from urllib.parse import quote_plus

SEARCH_URL = "https://www.google.com/search?q="

_COMMON_ENDINGS = set(
    "com org net edu gov int io dev app ai co me ro uk de fr it es nl eu us ca ch at be pl se "
    "no dk fi jp cn in au br info biz tv xyz tech online site shop blog wiki management md "
    "cloud art gg ly to fm page pro".split())
# also file endings, so "main.py" or "notes.md" are files, not sites
_FILE_ENDINGS = set(
    "txt py md sh so rs zip mov pdf jpg jpeg png gif svg doc docx odt xls xlsx ods ppt pptx csv "
    "js ts json html htm css c h cpp go java nix lua conf cfg ini log mp3 mp4 mkv wav iso img "
    "deb rpm gz xz tar desktop service toml yaml yml xml".split())


def search_url(query):
    return SEARCH_URL + quote_plus(query.strip())


def detect_url(query):
    """(address to open, whether it is clearly an address) or None."""
    text = query.strip()
    if not text or any(c.isspace() for c in text):
        return None
    if re.match(r"(?i)^(https?|ftp)://[^/]", text):
        return text, True
    m = re.match(r"^([^/?#@]+?)(:\d{1,5})?([/?#].*)?$", text)
    if not m:
        return None
    host, port, rest = m.group(1).lower(), m.group(2), m.group(3)
    if host == "localhost":
        return "http://" + text, True
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
        if all(int(part) <= 255 for part in host.split(".")):
            return "http://" + text, True
        return None
    labels = host.split(".")
    if len(labels) < 2 or not all(re.fullmatch(r"(?!-)[\w-]{1,63}(?<!-)", x) for x in labels):
        return None
    ending = labels[-1]
    if not (ending.isalpha() and 2 <= len(ending) <= 24):
        return None
    address = "https://" + text
    if labels[0] == "www":
        return address, True
    if ending in _FILE_ENDINGS and ending not in _COMMON_ENDINGS:
        return None
    if ending == "md" and not rest:
        return None
    if ending in _COMMON_ENDINGS or rest or port:
        return address, False
    return None
