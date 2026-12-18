"""How well a typed query matches a name."""
import re
import unicodedata
from functools import lru_cache

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NOT_WORD = re.compile(r"[\W_]+")


@lru_cache(maxsize=8192)
def fold(text):
    """Lower case without accents, so 'stiri' finds 'Știri'."""
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


@lru_cache(maxsize=8192)
def compact(text):
    """'Wi-Fi' and 'wifi' become the same thing."""
    return _NOT_WORD.sub("", fold(text))


@lru_cache(maxsize=8192)
def words(text):
    """Words of a name, also splitting 'LibreOffice' into 'libre' and 'office'."""
    return [w for w in _NOT_WORD.split(fold(_CAMEL.sub(" ", text))) if w]


def _subsequence(needle, haystack):
    it = iter(haystack)
    return all(c in it for c in needle)


def title_score(query, title):
    """0 to 100, or None when the title does not match."""
    q, t = fold(query).strip(), fold(title)
    if not q:
        return None
    if t == q:
        return 100
    qc, tc = compact(q), compact(t)
    if qc and qc == tc:
        return 98
    if t.startswith(q):
        return 90
    if qc and tc.startswith(qc):
        return 88
    ws = words(title)
    tokens = words(query)
    if any(w.startswith(q) for w in ws):
        return 76
    if len(tokens) > 1 and all(any(w.startswith(tok) for w in ws) for tok in tokens):
        return 74
    if qc and any("".join(ws[i:]).startswith(qc) for i in range(1, len(ws))):
        return 72
    if len(qc) >= 2 and "".join(w[0] for w in ws).startswith(qc):
        return 68
    if len(qc) >= 2 and (q in t or qc in tc):
        return 50
    if len(qc) >= 3 and tc.startswith(qc[0]) and _subsequence(qc, tc):
        return 25
    return None


def score(query, title, keywords=()):
    """Like title_score, but keywords count too (for less than the name)."""
    best = title_score(query, title)
    tokens = words(query)
    if not tokens or (best is not None and best >= 45):
        return best
    q = compact(query)
    folded = [compact(k) for k in keywords if k]
    if any(k.startswith(q) for k in folded):
        return 45
    all_words = words(title) + [w for k in keywords for w in words(k)]
    if all(any(w.startswith(t) for w in all_words) for t in tokens):
        return 40
    if best is None and len(q) >= 3 and any(q in k for k in folded):
        return 28
    return best
