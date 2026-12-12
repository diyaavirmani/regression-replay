"""Which repository versions a report calls bad or good, read clause by clause.

Report text is untrusted and only parsed. Each version mention is mapped to the repository's real tag (``0.15.0``
and ``v0.15.0`` both find the tag ``v0.15.0``), attributed to a product (``Python 3.12.0`` or ``Kestra 2.0.8`` is
another product even when the repository has a tag with that number), and classified by the cue words in its own
clause, with negation ("doesn't work", "no longer fails", "not fixed"), transitions ("upgrading from X to Y",
"downgrading to X"), "since X", comparator ranges (">= X", "before X", "X and later") and explicit corrections
("I meant X, not Y"). A version called both bad and good is a conflict, never silently resolved. The only
inference is the definition of a regression: a report that names exactly two versions, says it regressed and does
not say which is which, has the later one as bad; such facts are ``inferred`` and the issue needs clarification.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .models import Fact

NUMBER = r"\d+\.\d+(?:\.\d+)?(?:(?:a|b|rc|\.post|\.dev)\d+)?"
TAG_FORM = re.compile(rf"^(?:(?:release|version|rel)[-_/]?)?[vV]?({NUMBER})$")
MENTION = re.compile(rf"(?<![\w.\-/:@#])(?P<raw>[vV]?(?P<num>{NUMBER}))(?![\w]|\.\d|-[A-Za-z])")
FENCE = re.compile(r"```.*?(?:```|$)", re.S)
URL = re.compile(r"https?://\S+")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)

# A version right after one of these words belongs to that product, not to the repository under investigation.
RUNTIMES = {"python", "py", "python3", "cpython", "pypy", "node", "nodejs", "npm", "java", "jdk", "jre", "openjdk", "go",
            "golang", "ruby", "rust", "rustc", "gcc", "clang", "windows", "win", "macos", "osx", "ubuntu", "debian",
            "fedora", "centos", "alpine", "linux", "kernel", "ios", "android", "docker", "kubernetes", "k8s", "pip",
            "setuptools", "poetry", "uv", "conda", "mongodb", "mongo", "postgres", "postgresql", "mysql", "redis",
            "kafka", "chrome", "firefox", "safari", "gradle", "maven", "pytest", "django", "flask", "werkzeug"}
# Ordinary words before a version: the version is the repository's own.
STOP = {"a", "an", "the", "on", "in", "with", "from", "to", "since", "and", "or", "of", "at", "for", "by", "as", "is",
        "was", "are", "were", "be", "been", "it", "this", "that", "these", "those", "than", "after", "before", "until",
        "till", "up", "upgrade", "upgrading", "upgraded", "downgrade", "downgrading", "downgraded", "version", "versions",
        "release", "releases", "released", "tag", "tagged", "rel", "v", "using", "use", "used", "via", "into", "onto",
        "between", "both", "either", "also", "still", "but", "not", "no", "yes", "latest", "current", "new", "old",
        "older", "newer", "previous", "prior", "last", "first", "next", "same", "like", "even", "only", "about", "around",
        "above", "below", "under", "over", "back", "when", "where", "while", "if", "then", "so", "because", "however",
        "though", "although", "fixed", "broken", "works", "work", "worked", "fails", "failed", "here", "there", "i", "we",
        "you", "they", "my", "our", "your", "install", "installed", "pin", "pinned", "pinning", "bump", "bumped",
        "tested", "test", "testing", "tried", "try", "run", "running", "ran", "see", "seen", "saw", "against", "per",
        "through", "unreleased", "branch", "main", "master", "stable", "lts", "patch", "minor", "major"}

NEGATOR = re.compile(r"(?i)(?:\b(?:not|no|never|cannot|without|nor|neither|no longer)\b|n't\b|n’t\b)")
GOOD = re.compile(r"(?i)\b(works?|worked|working|fine|ok|okay|correct(?:ly)?|as expected|"
                  r"succeed(?:s|ed)?|unaffected|resolved|fixed|fixes|solves|solved|helps|helped|good|"
                  r"(?:contains?|includes?|has) (?:the |that |this )?fix)\b")
BAD = re.compile(r"(?i)\b(fails?|failed|failing|failure|broken|breaks?|broke|errors?|raises|raised|crash(?:es|ed)?|"
                 r"regress\w*|bug(?:gy)?|wrong|incorrect(?:ly)?|affected|reproduces?|throws?|thrown|bad|"
                 r"still (?:happens|occurs|present|there)|stopped working|causes? (?:issues|problems|errors)|"
                 r"no longer (?!fails?\b|crash\w*|errors?\b|breaks?\b|raises?\b|throws?\b|happens\b|occurs\b|reproduces?\b)\w+)\b")
DIRECTIONAL = re.compile(r"(?i)\b(regress\w*|upgrad\w*|no longer|any ?more|used to|stopped working|since|breaking change|"
                         r"was working|previously|now (?:produces|returns|gives|is|shows|prints)|is producing|not fixed|"
                         r"still|changed (?:in|with|since)|but (?:in|on|with|for) (?:[a-z]+ )?(?:version )?v?\d)\b")
SEGMENT = re.compile(r"(?i)\s*[,;:]\s*(?:(?:but|while|whereas|however|although|though|and|instead|yet)\b)?\s*|"
                     r"\s+(?:but|while|whereas|however|although|though|yet)\s+|"
                     r"(?<![\d.])\s+and\s+|\s+and\s+(?!v?\d)")  # "X and Y" between two versions stays one clause
PAIR = re.compile(rf"(?i)\bbetween\s+(?:version\s+)?v?({NUMBER})\s+and\s+(?:version\s+)?v?({NUMBER})")
LATTER = re.compile(r"(?i)\b(?:the latter|the last one|the newer one|the second one)\b")
FORMER = re.compile(r"(?i)\b(?:the former|the first one|the older one)\b")
V = rf"(?:[A-Za-z][\w.\-]*[ \t]+)?(?:version\s+)?v?({NUMBER})"  # "from click 7.1.2", "to version 8.0.1"
TRANSITIONS = [  # (pattern, kind, from group, to group)
    (re.compile(rf"(?i)\b(?:upgrad\w*|updat\w*|mov\w*|bump\w*|switch\w*|go(?:ing)?|went)\b(?:\s+\S+){{0,3}}?\s+from\s+{V}\s+to\s+{V}"),
     "upgrade", 1, 2),
    (re.compile(rf"(?i)\b(?:upgrad\w*|updat\w*|mov\w*|bump\w*|switch\w*)\b(?:\s+\S+){{0,3}}?\s+to\s+{V}\s+from\s+{V}"),
     "upgrade", 2, 1),
    (re.compile(rf"(?i)\b(?:upgrad\w*|updat\w*|bump\w*)\b(?:\s+\S+){{0,3}}?\s+to\s+{V}()"), "upgrade", 2, 1),
    (re.compile(rf"(?i)\bdowngrad\w*\b(?:\s+\S+){{0,3}}?\s+from\s+{V}\s+to\s+{V}"), "downgrade", 1, 2),
    (re.compile(rf"(?i)\bdowngrad\w*\b(?:\s+\S+){{0,3}}?\s+to\s+{V}()"), "downgrade", 2, 1),
    (re.compile(rf"(?<![\w.])v?({NUMBER})\s*(?:->|→|=>)\s*v?({NUMBER})"), "upgrade", 1, 2),
]
INCLUSIVE_BEFORE = re.compile(r"(?i)(?:>=|=>|≥|<=|=<|≤|==|~=|\bsince|\bup to|\bstarting (?:with|from|at|in)|\bas of)\s*(?:version\s+)?$")
EXCLUSIVE_BEFORE = re.compile(r"(?i)(?:(?<![<>=])>(?!=)|(?<![<>=])<(?!=)|\bbefore|\bprior to|\bafter|\buntil|\btill|\bolder than|"
                              r"\bnewer than|\blater than|\bearlier than|\bbelow|\babove)\s*(?:version\s+)?$")
INCLUSIVE_AFTER = re.compile(r"(?i)^\s*(?:\+|and (?:later|above|newer|up|onwards?|higher|beyond|below|older|lower|earlier)|or "
                             r"(?:later|above|newer|higher|below|older|lower|earlier))")
# "8.2.0 with PR #2829 undone": a modified build, not the release itself
MODIFIED = re.compile(r"(?i)^\s*(?:with|plus|\+|without)\s+(?:the\s+)?(?:pr\b|pull request|commit|patch|fix\b|change\b|#\d)")
CORRECTION = re.compile(r"(?i)\b(?:i meant|meant to (?:say|write)|correction|typo|should (?:have )?(?:said|read|been|be)|"
                        r"actually|sorry)\b")
CORRECT_PAIR = re.compile(rf"(?i)v?({NUMBER})\s*,?\s*(?:not|instead of|rather than)\s+v?({NUMBER})")
SHOULD_BE = re.compile(rf"(?i)v?({NUMBER})\s+should (?:have )?(?:be|been|read|said)\s+v?({NUMBER})")


class TagIndex:
    """The repository's tags, looked up by version number. Keeps the real tag (``v0.15.0``) for every normalised
    number (``0.15.0``) so a version can always be resolved back to the tag, and from the tag to its commit."""

    def __init__(self, tags: Iterable[str] = ()):
        self.tags = set(tags)
        self.by_number: dict[str, list[str]] = {}
        for t in sorted(self.tags):
            m = TAG_FORM.match(t)
            if m:
                self.by_number.setdefault(m.group(1), []).append(t)

    def tag(self, number: str) -> str | None:
        found = self.by_number.get(number)
        if not found:
            return None
        return number if number in found else found[0]

    @staticmethod
    def number(tag: str) -> str | None:
        m = TAG_FORM.match(tag or "")
        return m.group(1) if m else None

    def __contains__(self, tag: str) -> bool:
        return tag in self.tags

    def __iter__(self):
        return iter(self.tags)

    def __len__(self) -> int:
        return len(self.tags)


def index(tags) -> TagIndex:
    return tags if isinstance(tags, TagIndex) else TagIndex(tags or ())


@dataclass
class Mention:
    tag: str | None          # the repository tag, None when the number is not a tag
    raw: str                 # as written
    start: int
    end: int
    foreign: str | None      # the other product this version belongs to
    comparator: str | None   # ">=", "<", "since", "and later", ... as written
    inclusive: bool = True   # whether the bound itself is part of the stated range


def vkey(v: str) -> tuple:
    num = TagIndex.number(v) or v
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.]", re.sub(r"(?:a|b|rc|\.post|\.dev)\d+$", "", num)))


def blank(text: str) -> str:
    """The text with code fences, quoted lines, URLs and HTML comments replaced by spaces of the same length, so
    character offsets still point into the original text."""
    out = text or ""

    def spaces(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    out = FENCE.sub(spaces, out)
    out = HTML_COMMENT.sub(spaces, out)
    out = URL.sub(spaces, out)
    out = re.sub(r"(?m)^[ \t]*>.*$", spaces, out)
    return out


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+|\n{2,}|\n(?=\s*[-*#|])|\n(?=\S)", text):
        if text[start:m.start()].strip():
            spans.append((start, m.start()))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def _product(before: str, own: set[str], at_start: bool) -> str | None:
    pin = re.search(r"([A-Za-z][\w.\-]*)\s*(?:==|>=|<=|~=|!=|@)\s*$", before)
    if pin:
        name = pin.group(1).lower()
        return None if name in own or name in STOP else name
    m = re.search(r"([A-Za-z][\w.+\-]*)[ \t:]*(?:(?:version|release|v)[ \t:]*)?$", before, re.I)
    if not m:
        return None
    word = m.group(1)
    low = word.lower().rstrip(".-")
    if low in own or low.replace("_", "-") in own or low.replace("-", "_") in own:
        return None
    if low in RUNTIMES:
        return low
    if low in STOP or BAD.fullmatch(word) or GOOD.fullmatch(word):
        return None
    first_of_clause = at_start and not before[:m.start()].strip(" \t-*•")
    if re.search(r"[a-z][A-Z]", word) or re.search(r"[\-_]", word):
        return low
    if word[0].isupper() and not first_of_clause:
        return low
    return None


def mentions(text: str, tags, own: Iterable[str] = ()) -> list[Mention]:
    """Every version-like number in ``text``, with the repository tag it names (or None) and its product."""
    idx, own_set = index(tags), {o.lower() for o in own}
    out: list[Mention] = []
    prev_end, prev_foreign = None, None
    for m in MENTION.finditer(text or ""):
        line_start = text.rfind("\n", 0, m.start()) + 1
        before = text[max(line_start, m.start() - 60):m.start()]
        at_start = max(line_start, m.start() - 60) == line_start
        foreign = _product(before, own_set, at_start)
        between = text[prev_end:m.start()] if prev_end is not None else None
        if foreign is None and between is not None and re.fullmatch(r"\s*(?:,|/|&|and|or)?\s*(?:and|or)?\s*", between):
            foreign = prev_foreign  # "Kestra 1.3.45 and 2.0.8": the list continues the product
        prev_end, prev_foreign = m.end(), foreign
        comparator, inclusive = None, True
        tail = text[max(line_start, m.start() - 24):m.start()]
        after = text[m.end():m.end() + 24]
        if c := INCLUSIVE_BEFORE.search(tail):
            comparator = c.group(0).strip()
        elif c := EXCLUSIVE_BEFORE.search(tail):
            comparator, inclusive = c.group(0).strip(), False
        elif c := INCLUSIVE_AFTER.match(after):
            comparator = c.group(0).strip()
        if MODIFIED.match(text[m.end():m.end() + 40]):
            foreign = "modified build"
        out.append(Mention(idx.tag(m.group("num")), m.group("raw"), m.start(), m.end(), foreign, comparator, inclusive))
    return out


def versions_in(text: str, tags, own: Iterable[str] = ()) -> list[str]:
    """The repository tags a text names (each once, in order), excluding other products' versions."""
    return list(dict.fromkeys(m.tag for m in mentions(text, tags, own) if m.tag and not m.foreign))


PHRASE_BREAK = re.compile(r"(?i)[,;:()\[\]]|\b(?:but|and|so|although|though|while|whereas|because)\b")


def _polarity(segment: str) -> int:
    """+1 good, -1 bad, 0 none or mixed. A cue preceded by a negation within four words of the same phrase flips
    ("does not work"), but not one across punctuation or a conjunction ("a string, not a bool), this causes issues")."""
    score = {1: 0, -1: 0}
    for rx, sign in ((GOOD, 1), (BAD, -1)):
        for m in rx.finditer(segment):
            before = segment[:m.start()]
            cut = max((b.end() for b in PHRASE_BREAK.finditer(before)), default=0)
            window = " ".join(before[cut:].split()[-4:])
            negated = bool(NEGATOR.search(window))
            score[-sign if negated else sign] += 1
    if score[1] and score[-1]:
        return 0
    return 1 if score[1] else -1 if score[-1] else 0


def _segments(text: str, start: int, end: int) -> list[tuple[int, int]]:
    out, s = [], start
    for m in SEGMENT.finditer(text, start, end):
        if text[s:m.start()].strip():
            out.append((s, m.start()))
        s = m.end()
    if text[s:end].strip():
        out.append((s, end))
    return out


def classify(text: str, tags, url: str, own: Iterable[str] = (), role: str | None = None,
             created_at: str | None = None) -> tuple[list[str], list[str], list[Fact], dict]:
    """Bad and good versions with one fact per decision, and a summary ``evidence`` dict:
    ``status`` reported | partly_inferred | inferred_only | conflicting | none, ``needs_clarification``,
    ``conflicts``, ``ranges``, ``corrections`` and ``foreign`` (versions of other products that were ignored)."""
    original = text or ""
    clean = blank(original)
    idx = index(tags)
    found = [m for m in mentions(clean, idx, own) if m.tag]
    own_mentions = [m for m in found if not m.foreign]
    foreign = sorted({f"{m.foreign} {m.raw}" for m in found if m.foreign})
    decided: dict[int, tuple[str, Fact]] = {}  # mention start -> (side, fact)

    def fact(side: str, m: Mention, basis: str, span: tuple[int, int], interpretation: str, uncertainty=None) -> Fact:
        return Fact(field=f"{side}_version", value=m.tag, basis=basis, source_url=url,
                    quote=original[span[0]:span[1]].strip()[:300], role=role, created_at=created_at, span=list(span),
                    interpretation=interpretation, version=m.tag, uncertainty=uncertainty)

    ranges: list[dict] = []
    for s, e in sentence_spans(clean):
        sentence = clean[s:e]
        in_sentence = [m for m in own_mentions if s <= m.start < e]
        if not in_sentence:
            continue
        sentence_pol = _polarity(sentence)
        # "between X and Y" names a pair without saying which side is which
        paired = {m.start for p in PAIR.finditer(sentence) for m in in_sentence if m.end in (s + p.end(1), s + p.end(2))}
        # transitions: "upgrading from X to Y", "to Y from X", "downgrading to X", "X -> Y"
        for rx, kind, gf, gt in TRANSITIONS:
            for t in rx.finditer(sentence):
                src = next((m for m in in_sentence if t.group(gf) and m.end == s + t.end(gf)), None)
                dst = next((m for m in in_sentence if t.group(gt) and m.end == s + t.end(gt)), None)
                pol = sentence_pol
                if kind == "upgrade":
                    new_bad = pol <= 0
                    pairs = [(dst, "bad" if new_bad else "good"), (src, "good" if new_bad else "bad")]
                else:  # downgrade: the target is where it works (unless the sentence says it does not help)
                    pairs = [(dst, "bad" if pol < 0 else "good"), (src, "good" if pol < 0 else "bad")]
                basis = "reported" if pol != 0 else "inferred"
                for m, side in pairs:
                    if m is None or m.start in decided:
                        continue
                    how = f"{kind} from {src.tag if src else 'an unstated version'} to {dst.tag if dst else '?'}: {side} here"
                    decided[m.start] = (side, fact(side, m, basis, (s, e), how,
                                                   None if basis == "reported" else "the sentence names the change but no "
                                                   "symptom word; the direction is the usual reading of an upgrade report"))
        # clause by clause
        segs = _segments(clean, s, e)
        pols = [_polarity(clean[a:b]) for a, b in segs]
        has_version = [any(a <= m.start < b for m in in_sentence) for a, b in segs]
        for i, (a, b) in enumerate(segs):
            pol = pols[i]
            if pol == 0 and NEGATOR.search(clean[a:b]) and i and pols[i - 1]:
                pol = -pols[i - 1]  # "works on 8.2.1 but not on 8.3.0"
            if pol == 0 and i + 1 < len(segs) and pols[i + 1] and not has_version[i + 1]:
                pol = pols[i + 1]   # "On 8.3.0, it fails"
            if pol == 0 and i and pols[i - 1] and not has_version[i - 1]:
                pol = pols[i - 1]   # "It fails, on 8.3.0"
            here = [m for m in in_sentence if a <= m.start < b and m.start not in decided and m.start not in paired]
            if not pol or not here:
                continue
            if len(here) > 1 and (LATTER.search(clean[a:b]) or FORMER.search(clean[a:b])):
                here = [here[-1]] if LATTER.search(clean[a:b]) else [here[0]]
            side = "good" if pol > 0 else "bad"
            for m in here:
                if not m.inclusive:
                    ranges.append({"side": side, "comparator": m.comparator, "version": m.tag, "quote": original[a:b].strip()[:200]})
                    continue
                how = f"the clause says the version is {side}"
                if m.comparator:
                    how += f" ({m.comparator} {m.raw}: the stated range includes it)"
                    ranges.append({"side": side, "comparator": m.comparator, "version": m.tag, "quote": original[a:b].strip()[:200]})
                    if re.match(r"(?i)since|as of|starting", m.comparator) and side == "bad":
                        how = "the clause says the problem appears from this version on (first affected version)"
                decided[m.start] = (side, fact(side, m, "reported", (a, b), how))
    # corrections: "I meant 8.2.2, not 8.2.1" / "8.2.1 should be 8.2.2"
    corrections: dict[str, str] = {}
    for s, e in sentence_spans(clean):
        sentence = clean[s:e]
        if not CORRECTION.search(sentence):
            continue
        for rx, right_g, wrong_g in ((CORRECT_PAIR, 1, 2), (SHOULD_BE, 2, 1)):
            for m in rx.finditer(sentence):
                right, wrong = idx.tag(m.group(right_g)), idx.tag(m.group(wrong_g))
                if right and wrong and right != wrong:
                    corrections[wrong] = right
    facts_by_side: dict[str, list[Fact]] = {"bad": [], "good": []}
    for _, (side, f) in sorted(decided.items()):
        if f.value in corrections:
            f = f.model_copy(update={"value": corrections[f.value], "version": corrections[f.value],
                                     "interpretation": (f.interpretation or "") + f"; corrected by the author from {f.value}"})
        facts_by_side[side].append(f)
    bad = list(dict.fromkeys(f.value for f in facts_by_side["bad"]))
    good = list(dict.fromkeys(f.value for f in facts_by_side["good"]))
    conflicts = [v for v in bad if v in good]
    facts = facts_by_side["bad"] + facts_by_side["good"]
    for v in conflicts:
        facts.append(Fact(field="conflicting_version", value=v, basis="reported", source_url=url, role=role,
                          created_at=created_at, version=v, quote="; ".join(f.quote for f in facts if f.value == v)[:400],
                          interpretation="the text calls this version both bad and good",
                          uncertainty="mixed evidence; a person must say which applies"))
    bad = [v for v in bad if v not in conflicts]
    good = [v for v in good if v not in conflicts]
    reported_any = any(f.basis == "reported" for f in facts if f.field in ("bad_version", "good_version"))
    inferred_any = any(f.basis == "inferred" for f in facts if f.field in ("bad_version", "good_version"))
    # the definition of a regression, only when the text itself says it regressed
    named = list(dict.fromkeys(m.tag for m in own_mentions if m.inclusive and m.tag not in corrections))
    named = [corrections.get(v, v) for v in named]
    named = list(dict.fromkeys(named))
    inferred: list[Fact] = []
    if len(named) == 2 and not conflicts:
        older, newer = sorted(named, key=vkey)
        rule = None
        if not bad and not good and DIRECTIONAL.search(clean):
            rule = "rule: a report that says it regressed and names two versions; the later one is taken as bad"
            sides = [(newer, "bad"), (older, "good")]
        elif bad == [newer] and not good and BAD.search(clean):
            rule = "rule: the other version a regression report names is taken as the one that worked"
            sides = [(older, "good")]
        elif good == [older] and not bad and DIRECTIONAL.search(clean):
            rule = "rule: the other version a regression report names is taken as the one that shows the problem"
            sides = [(newer, "bad")]
        if rule:
            for v, side in sides:
                (bad if side == "bad" else good).append(v)
                inferred.append(Fact(field=f"{side}_version", value=v, basis="inferred", source_url=url, quote=rule,
                                     role="agent", created_at=created_at, version=v, interpretation=rule,
                                     uncertainty="the text does not say which version is which"))
    facts += inferred
    if conflicts:
        status = "conflicting"
    elif (inferred or inferred_any) and not reported_any:
        status = "inferred_only"
    elif inferred or inferred_any:
        status = "partly_inferred"
    elif reported_any:
        status = "reported"
    else:
        status = "none"
    evidence = {"status": status, "needs_clarification": status in ("conflicting", "inferred_only"),
                "conflicts": conflicts, "ranges": ranges, "corrections": corrections, "foreign": foreign[:10]}
    return bad, good, facts, evidence


def merge_evidence(parts: list[dict]) -> dict:
    """One summary for a scenario whose versions come from several documents."""
    parts = [p for p in parts if p]
    if not parts:
        return {"status": "none", "needs_clarification": False, "conflicts": [], "ranges": [], "corrections": {}, "foreign": []}
    order = ["conflicting", "inferred_only", "partly_inferred", "reported", "none"]
    statuses = {p["status"] for p in parts}
    status = next(s for s in order if s in statuses)
    if status == "inferred_only" and "reported" in statuses:
        status = "partly_inferred"
    return {"status": status, "needs_clarification": status in ("conflicting", "inferred_only"),
            "conflicts": sorted({c for p in parts for c in p["conflicts"]}),
            "ranges": [r for p in parts for r in p["ranges"]][:10],
            "corrections": {k: v for p in parts for k, v in p["corrections"].items()},
            "foreign": sorted({f for p in parts for f in p["foreign"]})[:10]}


ENV_LINE = re.compile(rf"(?im)^[ \t]*[-*•]?[ \t]*(?P<name>[A-Za-z][\w.\-]*)[ \t]+(?:version|release)[ \t]*[:=]?[ \t]*v?(?P<num>{NUMBER})\b")


def environment_versions(text: str, tags, own: Iterable[str]) -> list[tuple[str, str, list[int]]]:
    """``- Click version: 8.3.0`` lines (an issue template's environment section) naming the repository's own
    product: (tag, quote, span)."""
    idx, own_set = index(tags), {o.lower() for o in own}
    clean = blank(text or "")
    out = []
    for m in ENV_LINE.finditer(clean):
        name = m.group("name").lower()
        tag = idx.tag(m.group("num"))
        if tag and (name in own_set or name.replace("_", "-") in own_set or name.replace("-", "_") in own_set):
            out.append((tag, (text or "")[m.start():m.end()].strip(), [m.start(), m.end()]))
    return out
