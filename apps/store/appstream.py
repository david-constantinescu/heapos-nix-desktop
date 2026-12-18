"""Long descriptions from the Flathub data flatpak already keeps on disk. No GTK here."""
import gzip
import os
import xml.etree.ElementTree as ElementTree

LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def icon_path(directory, app_id):
    for size in ("128x128", "64x64"):
        path = os.path.join(directory, "icons", size, app_id + ".png")
        if os.path.isfile(path):
            return path
    return None


def _text(element):
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def _plain(element):
    """The first child without a translation tag."""
    return next((child for child in element if LANG not in child.attrib), None)


def _children(element, tag):
    return [child for child in element.findall(tag) if LANG not in child.attrib]


def _description(component):
    blocks = []
    for description in _children(component, "description"):
        for node in description:
            if LANG in node.attrib:
                continue
            if node.tag == "p":
                blocks.append(_text(node))
            elif node.tag in ("ul", "ol"):
                blocks.append("\n".join("• " + _text(li) for li in _children(node, "li")))
    return "\n\n".join(block for block in blocks if block)


def _license(value):
    if not value:
        return ""
    return "Proprietary" if value.startswith("LicenseRef-proprietary") else value


def parse_component(component):
    developer = component.find("developer")
    name = ""
    if developer is not None:
        names = _children(developer, "name")
        name = _text(names[0]) if names else ""
    if not name:
        names = _children(component, "developer_name")
        name = _text(names[0]) if names else ""
    homepage = next((_text(url) for url in component.findall("url")
                     if url.get("type") == "homepage"), "")
    licenses = component.findall("project_license")
    return {
        "description": _description(component),
        "developer": name,
        "license": _license(_text(licenses[0])) if licenses else "",
        "homepage": homepage if homepage.startswith(("http://", "https://")) else "",
    }


def lookup(directory, app_id):
    """Details for one app, or None if the data isn't there."""
    plain = os.path.join(directory, "appstream.xml")
    packed = plain + ".gz"
    if os.path.isfile(plain):
        opener, path = open, plain
    elif os.path.isfile(packed):
        opener, path = gzip.open, packed
    else:
        return None
    wanted = (app_id, app_id + ".desktop")
    try:
        with opener(path, "rb") as handle:
            for _, element in ElementTree.iterparse(handle, events=("end",)):
                if element.tag != "component":
                    continue
                if (element.findtext("id") or "").strip() in wanted:
                    return parse_component(element)
                element.clear()  # thousands of apps: don't keep them all
    except (OSError, EOFError, ElementTree.ParseError):
        return None
    return None
