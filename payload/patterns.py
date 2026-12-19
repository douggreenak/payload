"""Folder naming patterns: render them, and learn them from the external drive.

A pattern is a relative folder path such as "{year}/{device} {n:03}".
Tokens: {device} {n} {n:03} {date} {year} {month} {day}.
"""

import os
import re
from collections import Counter

DEFAULT = "{device} {n}"
MAX_DEPTH = 3
MAX_FOLDERS = 20000
SKIP = {"system volume information", "$recycle.bin", "lost+found", "dcim", "private", "contents"}

TOKEN = re.compile(r"\{(device|date|year|month|day|n)(?::0(\d))?\}")
BAD = re.compile(r'[<>:"\\|?*\x00-\x1f]')
# Year-month-day with one consistent separator (or none), e.g. 2026-05-12 or 20260512.
DATE = re.compile(r"(?<!\d)(20\d\d)([-_. ]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d)")
YEAR_MONTH = re.compile(r"(20\d\d)([-_. ])(0[1-9]|1[0-2])")
YEAR = re.compile(r"20\d\d")
DEFAULT_MARKER = " (INCOMPLETE)"
_markers = [DEFAULT_MARKER]


def marker():
    return _markers[-1]


def set_marker(text):
    """Folders left over from an earlier marker are still recognised."""
    if text not in _markers:
        _markers.append(text)
    _markers.append(_markers.pop(_markers.index(text)))


def strip_marker(name):
    for text in _markers:
        if name.lower().endswith(text.lower()):
            return name[:-len(text)]
    return name


def check(pattern):
    """Return the tidied pattern, or raise ValueError explaining what is wrong."""
    pattern = str(pattern or "").strip().replace("\\", "/").strip("/")
    if not pattern:
        return ""
    plain = TOKEN.sub("", pattern)
    if "{" in plain or "}" in plain:
        raise ValueError("Unknown token. Use {device} {n} {n:03} {date} {year} {month} {day}.")
    if BAD.search(plain):
        raise ValueError('A folder pattern cannot contain < > : " | ? *')
    if any(part.strip(". ") == "" or part != part.strip() or part.endswith(".")
           for part in pattern.split("/")):
        raise ValueError("A folder pattern has an empty part, or ends a part with a dot or space.")
    if not any(m[1] == "n" for m in TOKEN.finditer(pattern.split("/")[-1])):
        raise ValueError("The last folder of the pattern needs {n}, so every copy gets a new folder.")
    return pattern


def render(pattern, device, number, when):
    values = {"device": device, "date": f"{when:%Y-%m-%d}", "year": f"{when:%Y}",
              "month": f"{when:%m}", "day": f"{when:%d}"}

    def value(m):
        return str(number).zfill(int(m[2] or 0)) if m[1] == "n" else values[m[1]]
    return TOKEN.sub(value, pattern)


def numbers(paths, pattern, device):
    """Counter values already used by folders that fit this exact pattern."""
    shapes = {"device": re.escape(device), "date": r"\d{4}-\d\d-\d\d", "year": r"\d{4}",
              "month": r"\d\d", "day": r"\d\d"}
    regex, end = "", 0
    for m in TOKEN.finditer(pattern):
        regex += re.escape(pattern[end:m.start()]) + (r"(\d+)" if m[1] == "n" else shapes[m[1]])
        end = m.end()
    regex = re.compile(regex + re.escape(pattern[end:]), re.IGNORECASE)
    return [int(m[m.lastindex]) for p in paths if (m := regex.fullmatch(strip_marker(p)))]


def folders(root, manifest):
    """Relative folder paths on the drive, a few levels deep."""
    found, queue = [], [("", str(root), 1)]
    while queue and len(found) < MAX_FOLDERS:
        prefix, path, depth = queue.pop(0)
        try:
            with os.scandir(path) as entries:
                children = sorted((e for e in entries if e.is_dir(follow_symlinks=False)),
                                  key=lambda e: e.name)
        except OSError:
            continue
        for child in children:
            if child.name.startswith(".") or child.name.lower() in SKIP:
                continue
            found.append(prefix + child.name)
            # A folder Payload filled holds footage, not more folders to learn from.
            if depth < MAX_DEPTH and not os.path.exists(os.path.join(child.path, manifest)):
                queue.append((prefix + child.name + "/", child.path, depth + 1))
    return found


def _name_regex(name):
    """Match a device name loosely: "DJI Mini 2" also finds "dji_mini-2"."""
    words = [re.escape(w) for w in re.split(r"[ _-]+", name) if w]
    return re.compile(r"(?<![^\W\d_])" + r"[ _-]?".join(words) + r"(?!\d)", re.IGNORECASE)


def _date_tokens(text):
    def token(m):
        if m[2] == "-":
            return "{date}"
        return "{year}" + m[2] + "{month}" + m[2] + "{day}"
    return DATE.sub(token, text)


def _parent_tokens(part, name):
    if YEAR.fullmatch(part):
        return "{year}"
    if m := YEAR_MONTH.fullmatch(part):
        return "{year}" + m[2] + "{month}"
    part = _date_tokens(part)
    if name:
        part = _name_regex(name).sub(lambda m: "{device}" if m[0] == name else m[0], part)
    return part


def _counter(last):
    """Split a last folder name at its counter: (head, {n} token, number, tail)."""
    # Dates and names are already tokens, so any digits outside braces are a counter.
    numbers = [m for m in re.finditer(r"\d+(?![^{}]*\})", last)]
    if not numbers:
        return None
    m = numbers[-1]
    token = f"{{n:0{len(m[0])}}}" if m[0].startswith("0") and 1 < len(m[0]) < 10 else "{n}"
    return last[:m.start()], token, int(m[0]), last[m.end():]


def matches(paths, name, other_names=()):
    """Folders that look like this device's: [(pattern head, tail, number, path)]."""
    regex = _name_regex(name)
    # "FPV Drone 3" belongs to "FPV Drone", not to a device called "Drone".
    longer = [_name_regex(o) for o in other_names if len(o) > len(name) and regex.search(o)]
    found = []
    for path in paths:
        parts = strip_marker(path).split("/")
        if any(r.search(path) for r in longer):
            continue
        last = _date_tokens(parts[-1])
        hit = regex.search(last)
        if hit:
            word = "{device}" if hit[0] == name else hit[0].replace("{", "").replace("}", "")
            # Hide the name's own digits while looking for the counter.
            last = last[:hit.start()] + "{device}" + last[hit.end():]
        elif not any(regex.search(p) for p in parts[:-1]):
            continue
        split = _counter(last)
        if not split:
            continue
        head, token, number, tail = split
        if hit:
            head, tail = head.replace("{device}", word), tail.replace("{device}", word)
        parents = [_parent_tokens(p, name) for p in parts[:-1]]
        found.append(("/".join([*parents, head + token]), tail, number, strip_marker(path)))
    return found


def learn(found):
    """Pick the drive's usual style from matches(): (pattern, an example folder) or None."""
    if not found:
        return None
    # "Canon 007" and "Canon 12" are one style that pads to three digits.
    def shape(head):
        return re.sub(r"\{n:0\d\}", "{n}", head)

    groups = Counter(shape(m[0]) for m in found)
    best = max(groups, key=lambda g: (groups[g], max(m[2] for m in found if shape(m[0]) == g)))
    group = [m for m in found if shape(m[0]) == best]
    newest = max(group, key=lambda m: m[2])
    head = newest[0]
    padded = [m[0] for m in group if m[0] != best]
    if head == best and padded and newest[2] < 10 ** (int(padded[0][-2]) - 1):
        head = padded[0]
    # Keep text after the number only if every folder shares it ("Canon 3 raw"),
    # not a one-off note ("Canon 3 - wedding").
    tails = {m[1] for m in group}
    tail = tails.pop() if len(group) > 1 and len(tails) == 1 else ""
    try:
        return check(head + tail), newest[3]
    except ValueError:
        return None


def borrow(paths, names):
    """For a device with no folders yet, follow the style the others share.

    Only styles made of tokens and punctuation carry over to another device.
    """
    styles = Counter()
    examples = {}
    for name in names:
        learned = learn(matches(paths, name, names))
        if learned and "{device}" in learned[0] and not re.search(r"[^\W\d_]", TOKEN.sub("", learned[0])):
            styles[learned[0]] += 1
            examples[learned[0]] = learned[1]
    if not styles:
        return None
    best = styles.most_common(1)[0][0]
    return best, examples[best]


def styles(paths, limit=8):
    """Numbered folder styles on the drive, to show the user: [(pattern, highest)]."""
    highest, count = {}, Counter()
    for path in paths:
        parts = strip_marker(path).split("/")
        split = _counter(_date_tokens(parts[-1]))
        if not split or not re.search(r"[^\W\d_]", TOKEN.sub("", split[0])):
            continue  # needs words before the number to be a naming style
        head, _, number, _ = split
        style = "/".join([*(_parent_tokens(p, "") for p in parts[:-1]), head + "{n}"])
        count[style] += 1
        highest[style] = max(number, highest.get(style, 0))
    return [(style, highest[style]) for style, _ in count.most_common(limit)]
