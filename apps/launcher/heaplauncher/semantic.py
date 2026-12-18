"""Finding things by what they are for, not only by what they are called.

"edit photos" finds the image editor, "browse the internet" the browser, "turn on dark mode" the appearance
settings. Every app and every setting is indexed from its name, its short description, its keywords and its
categories, and a query is matched against all of that by meaning.

There is no neural model behind this, on purpose: one would need hundreds of megabytes of memory in a search
panel that stays resident. Instead each word is reduced to its stem and mapped to a few concepts through a
word list (CONCEPTS), and a weighted vector of stems and concepts is kept for each item, a few hundred bytes
each. Matching is a cosine similarity over those vectors: microseconds per item, nothing to load, nothing
to download. The word list is plain data, so it is easy to extend.
"""
import math
import re
from functools import lru_cache

from .ranking import fold

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an and the of to for in on at with my me i is it this that or by from as be do how what "
                  "open show start get make use new your you can want need please app apps application program "
                  "software tool".split())

# Words that mean the same thing for our purposes: any of them in an item, or in a query, stands for the concept.
CONCEPTS = {
    "web": "browser browsing browse web internet website surf online www chromium firefox chrome safari explore "
           "webpage",
    "mail": "mail email e-mail inbox message messages outlook thunderbird compose letter",
    "chat": "chat messenger messaging whatsapp discord telegram signal talk conversation voip call calls",
    "video-call": "video call meeting zoom conference webcam facetime teams",
    "text": "text editor edit notepad write writing code coding programming ide source script textedit",
    "notes": "note notes memo jot journal diary notebook reminder reminders todo task tasks checklist list",
    "office": "office document documents word spreadsheet spreadsheets presentation slides slideshow excel powerpoint "
              "writer calc impress libreoffice letter report",
    "pdf": "pdf reader viewer ebook epub book books reading read kindle",
    "image": "image images picture pictures photo photos photograph gallery png jpeg jpg screenshot snapshot",
    "image-edit": "gimp paint drawing draw sketch retouch edit-photo photoshop inkscape vector illustrate illustration "
                  "krita design graphics",
    "video": "video videos movie movies film films player vlc mpv media clip stream streaming youtube",
    "music": "music song songs audio listen playlist spotify itunes album podcast radio player sound-player",
    "audio-edit": "record recording microphone voice audacity podcast mix recorder",
    "files": "file files folder folders manager nautilus explorer finder documents downloads directory disk",
    "archive": "archive zip unzip extract compress compressed rar tar gz 7z",
    "terminal": "terminal console shell command commandline cmd bash zsh prompt ptyxis konsole tty ssh",
    "calc": "calculator calculate math maths arithmetic sum compute number numbers",
    "clock": "clock time alarm timer stopwatch world-clock date calendar schedule agenda event events",
    "contacts": "contact contacts address-book people friends phonebook",
    "maps": "map maps navigation directions gps location route places",
    "weather": "weather forecast temperature rain climate",
    "store": "store install uninstall remove software package packages apps download flathub flatpak catalog",
    "system-monitor": "monitor task-manager processes process cpu memory ram performance usage activity kill resource "
                      "htop top resources",
    "disk": "disk drive partition partitions usb format storage space clean cleanup cleaner usage",
    "backup": "backup restore sync snapshot recover recovery history",
    "game": "game games play gaming steam arcade puzzle chess",
    "print": "print printer printing scan scanner scanning fax",
    "screenshot": "screenshot screenshots capture screen-capture snip snipping record-screen screencast",
    "clipboard": "clipboard copy paste copied cut",
    "security": "security privacy password passwords lock secure safe firewall encryption vpn protect private "
                "keyring secrets",
    "network": "wifi wi-fi wireless network networks internet ethernet connection connect online hotspot router "
               "lan broadband",
    "bluetooth": "bluetooth pair pairing headphones earbuds airpods speaker wireless-device",
    "sound": "sound audio volume speakers speaker microphone mic output input loud quiet mute",
    "display": "display displays screen screens monitor monitors resolution scale scaling brightness rotate external "
               "projector mirror",
    "appearance": "appearance theme themes dark light dark-mode light-mode night colour color colors colours accent "
                  "wallpaper background look style icons",
    "keyboard": "keyboard keyboards layout language typing keys shortcut shortcuts input repeat",
    "mouse": "mouse trackpad touchpad pointer cursor click tap scroll scrolling gestures swipe",
    "power": "battery power energy sleep suspend hibernate shutdown restart reboot lock lid charge charging saver",
    "updates": "update updates upgrade upgrades patch patches latest version outdated software-update newest "
               "security-update",
    "about": "about info information version specs hardware system model serial processor cpu memory ram storage "
             "computer details",
    "accessibility": "accessibility accessible a11y zoom magnifier larger text-size contrast screen-reader voiceover "
                     "cursor-size reduce-motion vision hearing",
    "notifications": "notification notifications alert alerts banner banners do-not-disturb dnd focus quiet silence",
    "region": "language region locale timezone time-zone clock-format country keyboard-layout units format",
    "users": "user users account accounts login sign-in autologin password profile",
    "sharing": "sharing ssh remote remote-login share sharing server network-login vnc",
    "windows": "window windows animation animations gaps corners rounded blur shadow shadows transparency effects "
               "motion",
    "development": "develop developer development programming code git compile build debug ide devtools",
    "ai": "ai assistant claude chatgpt gemini copilot llm gpt bot intelligence",
    "social": "social instagram facebook twitter x mastodon reddit tiktok feed",
    "shopping": "shop shopping cart buy store amazon ebay",
    "finance": "money finance bank budget accounting invoice tax expenses",
    "learning": "learn learning study course language-learning flashcards education school",
    "science": "science chemistry biology physics molecule molecules math lab",
    "3d": "3d cad model modeling modelling blender fusion onshape print-3d render mesh",
    "photo-manage": "photo-library album albums import camera",
    "fonts": "font fonts typeface typography text-style",
    "emoji": "emoji emojis smiley symbols characters special-characters",
}

_CONCEPT_OF = {}
for _name, _words in CONCEPTS.items():
    for _word in _words.split():
        _CONCEPT_OF.setdefault(_word, []).append(_name)

_SUFFIXES = ("ations", "ation", "ings", "ing", "ers", "er", "ies", "ied", "ed", "es", "s", "ly")


@lru_cache(maxsize=8192)
def stem(word):
    """A crude stem: enough that 'photos', 'photographing' and 'photo' meet."""
    for suffix in _SUFFIXES:
        if len(word) - len(suffix) >= 3 and word.endswith(suffix):
            word = word[:-len(suffix)]
            break
    return word


@lru_cache(maxsize=4096)
def tokens(text):
    """The meaningful stems of a text, and the concept names its words stand for."""
    found, concepts = [], []
    folded = fold(text)
    # hyphenated and run-together forms (wi-fi, dark-mode) count whole as well as in parts
    for whole in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)+", folded):
        concepts += _CONCEPT_OF.get(whole, [])
    for word in _WORD.findall(folded):
        if word in _STOP:
            continue
        found.append(stem(word))
        concepts += _CONCEPT_OF.get(word, []) + _CONCEPT_OF.get(stem(word), [])
    return tuple(found), tuple(dict.fromkeys(concepts))


def _vector(fields):
    """{term: weight} from (text, weight) pairs. Concept names are terms of their own, written '@name'."""
    vector = {}
    for text, weight in fields:
        if not text:
            continue
        words, concepts = tokens(text)
        for word in words:
            vector[word] = vector.get(word, 0.0) + weight
        for concept in concepts:
            vector["@" + concept] = vector.get("@" + concept, 0.0) + weight * 1.5
    return vector


class Index:
    """Every app and setting as a vector; search(query) gives (key, similarity 0..1), best first."""

    def __init__(self):
        self.vectors = {}
        self.idf = {}
        self.norms = {}

    def build(self, items):
        """items: (key, name, generic, keywords, comment, categories)."""
        self.vectors = {}
        for key, name, generic, keywords, comment, categories in items:
            self.vectors[key] = _vector(((name, 3.0), (generic, 2.0), (" ".join(keywords or ()), 2.0),
                                         (comment, 1.0), (" ".join(categories or ()), 1.0)))
        count = max(len(self.vectors), 1)
        seen = {}
        for vector in self.vectors.values():
            for term in vector:
                seen[term] = seen.get(term, 0) + 1
        self.idf = {term: math.log(1 + count / n) for term, n in seen.items()}
        self.norms = {key: math.sqrt(sum((w * self.idf[t]) ** 2 for t, w in vector.items())) or 1.0
                      for key, vector in self.vectors.items()}

    def search(self, query, limit=6, floor=0.22):
        words, concepts = tokens(query)
        if not words:
            return []
        question = {}
        for word in words:
            question[word] = question.get(word, 0.0) + 1.0
        for concept in concepts:
            question["@" + concept] = question.get("@" + concept, 0.0) + 1.5
        length = math.sqrt(sum((w * self.idf.get(t, 1.0)) ** 2 for t, w in question.items())) or 1.0
        scored = []
        for key, vector in self.vectors.items():
            dot = 0.0
            for term, weight in question.items():
                other = vector.get(term)
                if other:
                    dot += weight * other * self.idf.get(term, 1.0) ** 2
            if dot:
                similarity = dot / (length * self.norms[key])
                if similarity >= floor:
                    scored.append((key, min(similarity, 1.0)))
        scored.sort(key=lambda pair: -pair[1])
        return scored[:limit]
