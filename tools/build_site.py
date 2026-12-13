"""Builds the files the published page reads: site/index.html plus site/data/*.json.

The page loads its picks, outfits and settings from these files. Picks come in load
groups of under 900 (data/items/<group>.json, listed in data/items.json); shirts and
coats always have groups of their own. Each group's listing photos sit in
data/photos/<group>.json, fetched only when a card from that group scrolls into view. The shared shortlist, thumbs and "his wardrobe"
marks still live in the artifact's database.

    python3 tools/build_site.py [--out site]
"""
import argparse, glob, json, os, re, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROFILE = {
    "sizes": [
        {"k": "Tops and knits", "v": "L"},
        {"k": "Shirts", "v": "L, or a 15.5 to 16in collar"},
        {"k": "Jackets", "v": "L"},
        {"k": "Trousers", "v": "34W 32L, regular, relaxed or wide fit"},
        {"k": "Shoes", "v": "UK 11, wide fit"},
        {"k": "Safety boots", "v": "UK 11, 4E or 6E"},
    ],
    "bycat": {
        "knit": "L", "polo": "L", "coat": "L", "shirt": "L, or 15.5 to 16in collar",
        "trouser": "34W 32L, regular or wide fit", "swim": "34W or L", "shoe": "UK 11 (wide)", "lounge": "L",
        "sport": "L", "basics": "L", "tailor": "40R jacket, 34W trousers",
    },
    "notes": [
        "UK sizes only. US trouser and shoe sizes run differently, so check the size chart.",
        "No short-leg trousers: regular (32L) or long only.",
        "Trousers that do not grip: regular, straight, relaxed or wide fits. Nothing slim, skinny or tapered.",
        "Workwear: high cotton, black or charcoal, relaxed or regular fit (no slim, skinny or tapered).",
        "Safety boots in extra wide fittings (4E or 6E).",
    ],
}


def load(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return json.load(f)


GROUP_MAX = 899
PHOTO_CHUNK = 150
OWN_GROUP = ("shirt", "coat")


def load_groups(items):
    """Splits the picks into groups of at most GROUP_MAX, one kind of thing per group where
    it is big enough. Shirts and coats always get their own; small kinds share a group."""
    bycat = {}
    for k in sorted(items, key=lambda k: (items[k].get("rank", 9999), k)):
        bycat.setdefault(items[k].get("cat") or "other", []).append(k)
    groups, small = {}, []
    for cat in sorted(bycat):
        ids = bycat[cat]
        if cat in OWN_GROUP or len(ids) >= 300:
            n = -(-len(ids) // GROUP_MAX)
            for i in range(n):
                groups[cat if n == 1 else "%s-%d" % (cat, i + 1)] = ids[i::n]
        else:
            small.append(cat)
    cur, name = [], []
    for cat in small:
        if cur and len(cur) + len(bycat[cat]) > GROUP_MAX:
            groups["-".join(name)] = cur
            cur, name = [], []
        cur = cur + bycat[cat]
        name.append(cat)
    if cur:
        groups["-".join(name)] = cur
    return groups


FIX_FIELDS = ("col", "col2", "pat", "per", "duty", "front", "decal", "swatch", "named", "slv", "place", "crown", "strip", "print", "at", "back", "hood")


def check_fix_fields(k, fx, bad):
    """The look fields of one correction (or of one shape's part of it)."""
    for f in ("col", "col2", "slv"):
        if f in fx and (fx[f] != "" or f == "slv") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(fx[f])):
            bad.append(f"{k}: {f} must be #rrggbb")
    if "pat" in fx and fx["pat"] not in ("plain", "hstripe", "vstripe", "check", "print", "argyle"):
        bad.append(f"{k}: pat must be plain, hstripe, vstripe, check, print or argyle")
    for f in ("per", "duty"):
        if f in fx and not (isinstance(fx[f], (int, float)) and 0 < fx[f] < 1):
            bad.append(f"{k}: {f} must be a share between 0 and 1")
    if "hood" in fx and fx["hood"] not in (True, False):
        bad.append(f"{k}: hood must be true or false")
    if "front" in fx and fx["front"] not in (True, False):
        bad.append(f"{k}: front must be true or false")
    for f in ("decal", "named", "back"):
        if f in fx and fx[f] is not False:
            bad.append(f"{k}: {f} can only be false")
    if "swatch" in fx and not (isinstance(fx["swatch"], str) and re.match(r"data:image/(jpeg|png);base64,", fx["swatch"])
                               and len(fx["swatch"]) <= 16000):
        bad.append(f"{k}: swatch must be a small data:image/jpeg or png (a square of the cloth, under 16,000 characters)")
    if "place" in fx and not (isinstance(fx["place"], str) and re.match(r"data:image/(jpeg|png);base64,", fx["place"])
                              and len(fx["place"]) <= 24000):
        bad.append(f"{k}: place must be a small data:image/jpeg or png (the front panel, under 24,000 characters)")
    if "crown" in fx and not (isinstance(fx["crown"], str) and re.match(r"data:image/(jpeg|png);base64,", fx["crown"])
                              and len(fx["crown"]) <= 24000):
        bad.append(f"{k}: crown must be a small data:image/jpeg or png (a cap's crown seen from the front, under 24,000 characters)")
    if "strip" in fx and not (isinstance(fx["strip"], str) and re.match(r"data:image/(jpeg|png);base64,", fx["strip"])
                              and len(fx["strip"]) <= 24000):
        bad.append(f"{k}: strip must be a small data:image/jpeg or png (a scarf's end, straightened, under 24,000 characters)")
    if "print" in fx and not (isinstance(fx["print"], str) and re.match(r"data:image/(jpeg|png);base64,", fx["print"])
                              and len(fx["print"]) <= 24000):
        bad.append(f"{k}: print must be a small data:image/jpeg or png (a chest print, under 24,000 characters)")
    if ("print" in fx) != ("at" in fx):
        bad.append(f"{k}: print and at go together (the print, and where it sits)")
    if "at" in fx and not (isinstance(fx["at"], list) and len(fx["at"]) == 3
                           and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1 for v in fx["at"])):
        bad.append(f"{k}: at must be [x, y, w], each a share between 0 and 1")
    if "back" in fx and "place" not in fx:
        bad.append(f"{k}: back:false goes with place (a placed design on the front only)")


CUT_KINDS = ("skinny", "slim", "tapered", "regular", "straight", "relaxed", "wide", "baggy", "barrel")
CUT_FLAGS = ("cuff", "open", "flare", "bootcut", "long")


def check_cuts(cuts, items):
    """What is wrong in data/cuts.json: an unknown item, or a value that is not a cut followed by known flags."""
    bad = []
    for k, v in cuts.items():
        if k.startswith("_"):
            continue
        if k not in items:
            bad.append(f"{k}: no such item")
        w = v.split() if isinstance(v, str) else []
        if not w or w[0] not in CUT_KINDS:
            bad.append(f"{k}: start with the cut ({', '.join(CUT_KINDS)})")
        elif [f for f in w[1:] if f not in CUT_FLAGS]:
            bad.append(f"{k}: unknown flag in {v!r} (known: {', '.join(CUT_FLAGS)})")
    return bad


def check_fixes(fixes, items):
    """What is wrong in data/fixes.json: an unknown item, a colour that is not #rrggbb, an unknown pattern, a share
    out of range, or a fix with no reason ("why") or date ("checked"). "shapes" holds corrections for one garment
    shape only, for a listing that is a set worn as two pieces (a tee and shorts sold together, one photo)."""
    bad = []
    for k, fx in fixes.items():
        if k.startswith("_"):
            continue
        if k not in items:
            bad.append(f"{k}: no such item")
        check_fix_fields(k, fx, bad)
        for sh, sub in (fx.get("shapes") or {}).items():
            if sh not in SHAPE_CATS:
                bad.append(f"{k}: shapes: {sh} is not a garment shape")
            if not isinstance(sub, dict):
                bad.append(f"{k}: shapes: {sh} must hold fields"); continue
            check_fix_fields(f"{k} ({sh})", sub, bad)
            extra = [f for f in sub if f not in FIX_FIELDS]
            if extra:
                bad.append(f"{k} ({sh}): unknown field {', '.join(extra)}")
        if not fx.get("why") or not fx.get("checked"):
            bad.append(f"{k}: say why (what the shop photo shows) and when it was checked")
        extra = [f for f in fx if f not in FIX_FIELDS + ("why", "checked", "shapes")]
        if extra:
            bad.append(f"{k}: unknown field {', '.join(extra)}")
    return bad


VOCAB = {
    "occ": ("everyday", "party", "smart", "lounge", "event"),
    "style": ("quiet", "casual", "work", "minimal", "street", "lounge", "outdoor", "summer", "rave", "mod", "job", "sport"),
    "wx": ("mild", "warm", "cold", "wet"),
}
# Which kinds of pick (an item's "cat") each shape is drawn from. A pairing outside this is not an error, but it is
# usually a slip (a shoe drawn as trousers), so the build names it.
SHAPE_CATS = {
    "coat": "coat", "jacket": "coat knit", "blazer": "tailor coat", "gilet": "coat", "gown": "lounge",
    "waistcoat": "tailor coat knit", "cardigan": "knit", "hoodie": "knit lounge basics sport", "jumper": "knit lounge basics",
    "rollneck": "knit basics", "halfzip": "knit sport", "shirt": "shirt coat lounge", "sshirt": "shirt",
    "polo": "polo knit", "tee": "polo lounge basics sport", "vest": "polo sport basics",
    "trousers": "trouser lounge sport tailor", "shorts": "trouser swim shirt lounge sport",
    "boots": "shoe", "shoes": "shoe", "trainers": "shoe", "slippers": "shoe lounge",
}


# What a listing is, from its garment noun: the last one in the name before the colourway ("Chino Jacket" is a
# jacket, "Jogger Shorts" are shorts, "Tommy Jeans T-shirt" a T-shirt). Sets, pyjamas, suits and multipacks are left
# out, since they name more than one thing.
GARMENT_NOUNS = [
    ("shorts", r"shorts|short(?![- ]?sleeve)|jorts?|boardshorts|swim trunks|trunks"),
    ("trousers", r"trousers?|joggers?|jeans|chinos?|pants|cargos|sweatpants|leggings|bottoms|slacks"),
    ("top", r"t-shirts?|tees?|shirts?|polos?|jumpers?|sweatshirts?|sweaters?|hoodies?|hoody|jackets?|coats?|gilets?|"
            r"blazers?|cardigans?|overshirts?|shackets?|parkas?|anoraks?|cagoules?|windbreakers?|bombers?|harringtons?|"
            r"waistcoats?|vests?|blousons?|knit|crew|half[- ]zip|quarter[- ]zip|1/4 zip|roll ?neck|turtle ?neck|henley|tank top|"
            r"dressing gown|robe|fleece|smock"),
    ("feet", r"trainers?|sneakers?|shoes?|boots?|slippers?|sandals?|loafers?|brogues?|derbys?|mules?|sliders?|slides|"
             r"espadrilles|plimsolls|moccasins?|chukkas?"),
    ("acc", r"belts?|caps?|hats?|beanies?|scarf|scarves|snood|gloves|bags?|backpacks?|rucksacks?|sunglasses|watch|"
            r"ties?|chains?|necklace|bracelet|pocket square|socks|kneepads?|knee pads|braces|tie bar"),
]
GARMENT_RX = re.compile(r"\b(%s)\b" % "|".join("(?P<%s>%s)" % kv for kv in GARMENT_NOUNS), re.I)


def garment_kind(name):
    """shorts, trousers, top, feet or acc, from the listing's name; None when it does not say (or names a set)."""
    n = (name or "").lower()
    if re.search(r"\bset\b|pyjamas?\b|\bsuit\b|two[- ]piece|\bco-?ord\b|\b\d-pack\b|multipack", n):
        return None
    for part in (re.split(r",\s| - | with ", n)[0], n):
        last = None
        for m in GARMENT_RX.finditer(part):
            last = m
        if last:
            return next(k for k, _ in GARMENT_NOUNS if last.group(k))
    return None


HAT_WORDS = {"cap": "flat cap", "bcap": "baseball cap", "beanie": "beanie", "bucket": "bucket hat"}


def hat_kind(name):
    """The hat shape a listing's name says: a flat cap ("cap"), a beanie or watch cap, a bucket hat, or any other cap (a
    baseball, trucker, 5-panel or tech cap: "bcap"). None for a name that is not a hat."""
    n = (name or "").lower()
    if re.search(r"\bsocks?\b", n):   # ("Club Cap Football Socks")
        return None
    if re.search(r"flat cap|tweed cap|baker boy|newsboy|peaky|ivy cap|driving cap", n):
        return "cap"
    if re.search(r"beanie|watch cap|swimming cap|swim cap|bobble", n):
        return "beanie"
    if re.search(r"bucket|\bhats?\b(?!-)", n):   # (a hat with no other word for its shape is drawn as a bucket hat)
        return "bucket"
    if re.search(r"\bcap\b|snapback|trucker|9forty|9fifty", n):
        return "bcap"
    return None


# How dressed-up a piece is, from 0 (lounge) to 4 (tailored). The builder's suggestions (page.html, which gets this
# table in meta.json) and the outfit maker (make_outfits.py) keep an outfit's clothes and shoes within SPREAD of each
# other, so a hoodie never comes with suit trousers, or running trainers with a blazer. The first name rule that
# matches decides; otherwise the shape does. Accessories are left out. The rules are plain regexes that read the same
# in Python and JavaScript (no inline flags or lookbehinds); both match them case-insensitively.
FORMALITY = {
    "names": [
        [r"pyjama|lounge|jogger|sweatpant|track ?(pant|bottom|top|suit)|tricot|slider|\bslides?\b|slipper|flip[- ]?flop|"
         r"onesie|dressing gown|\brobe\b", 0],
        [r"hoodie|hoody|sweatshirt|graphic|slogan|printed t|tank|basketball|sweat ?short|swim|running|\brunners?\b|\bgym\b|"
         r"football|tie[- ]dye|festival|\bshorts?\b(?![- ]?sleeve)|water shoe|aqua shoe|sandal", 1],
        [r"\bsuit\b|suit trouser|tuxedo|dinner jacket|double[- ]cuff|tailored|dress (shirt|trouser|shoe)|formal|"
         r"wool[- ]?(blend )?trouser|pleated trouser|waistcoat|oxford shoe|derby|derbies|brogue|monk strap|blazer|sport ?coat", 4],
        [r"overshirt|shacket|flannel|lumberjack|denim|chambray|western|cord(uroy)? shirt|work ?shirt|utility|cargo|carpenter|"
         r"parka|puffer|padded|quilted|anorak|cagoule|waterproof|\brain|fleece|hiking|walking|work boot|safety|chore|bomber|"
         r"varsity|coach jacket|windbreaker|track jacket", 2],
        [r"oxford|chino|knit(ted)? polo|roll ?neck|turtle ?neck|merino|cashmere|lambswool|harrington|loafer|chelsea|"
         r"desert boot|chukka|overcoat|wool coat|crombie|trench|\bmac\b|pea ?coat|car coat|linen trouser", 3],
    ],
    "shapes": {"slippers": 0, "gown": 0, "hoodie": 1, "vest": 1, "shorts": 1, "tee": 2, "polo": 2, "sshirt": 2,
               "jumper": 2, "halfzip": 2, "cardigan": 2, "jacket": 2, "gilet": 2, "trainers": 2, "boots": 2,
               "trousers": 2, "coat": 3, "shirt": 3, "rollneck": 3, "shoes": 3, "blazer": 4, "waistcoat": 4},
    "spread": 2,
    # Rave and Lounge mix on purpose (a knitted polo with joggers and slippers, a studded shirt with tailored trousers)
    "styles": {"rave": 3, "lounge": 3},
}
FORMALITY_RX = [(re.compile(r, re.I), lv) for r, lv in FORMALITY["names"]]


def formality(name, shape):
    """0 (lounge) to 4 (tailored) for a piece worn as shape; None for accessories and unknown shapes."""
    if shape not in FORMALITY["shapes"]:
        return None
    for rx, lv in FORMALITY_RX:
        if rx.search(name or ""):
            return lv
    return FORMALITY["shapes"][shape]


def formality_spread(pieces):
    """How far apart the most and least dressed-up pieces are; pieces are (name, shape) pairs. An outfit is fine when
    this is at most FORMALITY["styles"].get(style, FORMALITY["spread"]) for one of its styles."""
    lv = [x for x in (formality(n, sh) for n, sh in pieces) if x is not None]
    return max(lv) - min(lv) if lv else 0


def check_sizecharts(sc):
    """What is wrong in data/sizecharts.json (tools/size_charts.py): each shop's M, L and XL a [low, high] chest in
    inches, "kind" body or garment, and the page it was read from."""
    bad = []
    for shop, c in sc.items():
        if shop.startswith("_"):
            continue
        for k in ("M", "L", "XL"):
            v = c.get(k)
            if v is None:
                continue
            if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v) and 30 <= v[0] <= v[1] <= 64):
                bad.append(f"{shop}: {k} must be [low, high] inches")
        if "L" not in c:
            bad.append(f"{shop}: no L")
        if c.get("kind") not in ("body", "garment"):
            bad.append(f"{shop}: kind must be body or garment")
        if not str(c.get("src", "")).startswith("https://"):
            bad.append(f"{shop}: no source page")
    return bad


# Sunglasses frames the 3D model has a shape for (page.html: sgKind picks one from the listing's words, SGF draws it),
# and frame shapes it has none for. A listing naming one of those stops the build until the model draws it: a
# Wellington pair was once drawn as two flat rectangles, as an unknown name fell through to the default.
FRAME_WORDS = ("wrap", "shield", "sport", "visor", "aviator", "pilot", "teardrop", "clubmaster", "browline", "wellington",
               "keyhole", "panto", "wayfarer", "round", "circle", "lennon", "oval", "square", "rectangle", "rectangular",
               "chunky", "navigator", "slim", "narrow")
FRAME_OTHER = r"cat[- ]?eye|hexagon\w*|octagon\w*|geometric|butterfly|flat[- ]?top|\bmask\b|pentagon\w*"


# A women's listing (the wardrobe is Dave's): Jack Wolfskin's "... T W", "Women" in a brand's title, a cinch-back
# shirt. The shop sweeps filter these out (tools/sweep_filter.py), but 37 came in by other routes once.
WOMENS = re.compile(r"\bwomen'?s?\b|\bwomens\b|\bladies'?\b|\bwmns\b|\sW$|\bcinch[- ]back\b|\bskorts?\b|\bblouse\b|"
                    r"\bbralette\b|\bleggings\b|\bmaternity\b|^adidas japan w\b", re.I)


def is_hat(name):
    """A listing that is a hat by its name, with no garment noun of its own ("Denim Bucket OverDye Choc"); a trucker
    jacket ("Borg Lined Trucker") is not one."""
    n = (name or "").lower()
    hk = hat_kind(n)
    if not hk or garment_kind(n) not in (None, "acc"):
        return False
    return not (hk == "bcap" and "trucker" in n and not re.search(r"\bcap\b|snapback|9forty|9fifty", n))


def frame_unknown(name):
    """A frame shape the listing names that the 3D model cannot draw, or None."""
    m = re.search(FRAME_OTHER, (name or "").lower())
    return m.group(0) if m else None


def page_tables():
    """The shapes and palette the page knows, read from page.html so the checks never fall out of step with it."""
    with open(os.path.join(ROOT, "page.html"), encoding="utf-8") as f:
        src = f.read()

    def keys(name):
        m = re.search(r"var %s=\{(.*?)\}" % name, src, re.S)
        return set(re.findall(r"(\w+):", m.group(1))) if m else set()
    col = re.search(r"var COL=\{(.*?)\};", src, re.S)
    sg = re.search(r"function sgKind\(n\)\{(.*?)\}", src, re.S)
    return {
        "upper": keys("UPPER"), "lower": keys("LOWER"), "feet": keys("FEET"), "accs": keys("ACCS"),
        "col": set(re.findall(r"(\w+):\[\"#", col.group(1))) if col else set(),
        "sgkind": sg.group(1) if sg else "",
    }


def check_outfits(outfits, items):
    """What is wrong in the outfits (errors stop the build) and what looks odd (warnings are printed).
    Errors: a piece whose item is not a pick (unless it is marked "own"), an unknown shape, a piece drawn as a
    different kind of garment from the one its name says (shorts drawn as a jumper, a cap as trousers), a colour not in
    the page's palette (COL), a piece with no "what", an outfit with no top or no legwear (he is never drawn
    shirtless), two pairs of legwear or shoes, occasion, style or weather words the page does not use, and sunglasses
    whose name says a frame shape the 3D model cannot draw."""
    tb = page_tables()
    shapes = tb["upper"] | tb["lower"] | tb["feet"] | tb["accs"]
    bad, odd = [], []
    for k, v in items.items():   # (picks are men's clothes)
        if isinstance(v, dict) and WOMENS.search((v.get("name") or "").strip()):
            bad.append(f"{k} ({v.get('name')}) is a women's listing: take it out of data/items*.json")
    for k, v in items.items():   # (a hat filed under another kind of clothing shows in the wrong place in the catalogue)
        if isinstance(v, dict) and v.get("cat") not in (None, "acc") and is_hat(v.get("name")):
            bad.append(f"{k} ({v.get('name')}) is a hat by its name but filed under '{v.get('cat')}': set its cat to 'acc'")
    gone = [w for w in FRAME_WORDS if w not in tb["sgkind"]]
    if gone:   # (the page and these checks must agree on the frames the 3D model can draw)
        bad.append("page.html sgKind no longer knows the frame words " + ", ".join(gone) + " (FRAME_WORDS in tools/build_site.py)")
    for oid, o in outfits.items():
        for f in ("name", "note", "pieces", "occ", "style", "wx"):
            if not o.get(f):
                bad.append(f"{oid}: no {f}")
        for f, ok in VOCAB.items():
            vals = o.get(f) or []
            for v in vals if isinstance(vals, list) else [vals]:
                if v not in ok:
                    bad.append(f"{oid}: {f} '{v}' is not one of {', '.join(ok)}")
        ps = o.get("pieces") or []
        for p in ps:
            it, sh = p.get("item"), p.get("shape")
            if it not in items and not p.get("own"):
                bad.append(f"{oid}: {it} is not a pick")
            if sh not in shapes:
                bad.append(f"{oid}: {it} has unknown shape '{sh}'")
            if p.get("col") not in tb["col"]:
                bad.append(f"{oid}: {it} colour '{p.get('col')}' is not in the palette ({', '.join(sorted(tb['col']))})")
            if not p.get("what"):
                bad.append(f"{oid}: {it} has no 'what'")
            cat = (items.get(it) or {}).get("cat")
            if cat and sh in SHAPE_CATS and cat not in SHAPE_CATS[sh].split():
                odd.append(f"{oid}: {it} is a '{cat}' pick drawn as '{sh}'")
            gk = garment_kind((items.get(it) or {}).get("name"))
            fits = {"shorts": {"shorts"}, "trousers": {"trousers"}, "top": tb["upper"], "feet": tb["feet"], "acc": tb["accs"]}
            if gk and sh in shapes and sh not in fits[gk]:
                bad.append(f"{oid}: {it} ({(items.get(it) or {}).get('name')}) is {gk} by its name but drawn as '{sh}'")
            if sh == "sunglasses" and frame_unknown((items.get(it) or {}).get("name")):
                bad.append(f"{oid}: {it} ({(items.get(it) or {}).get('name')}) has "
                           f"{frame_unknown((items.get(it) or {}).get('name'))} frames by its name, which the 3D model has no "
                           "shape for: add it to SGF and sgKind in page.html (and FRAME_WORDS here)")
            hk = hat_kind((items.get(it) or {}).get("name"))
            if sh in ("cap", "bcap", "beanie", "bucket") and hk and sh != hk:
                bad.append(f"{oid}: {it} ({(items.get(it) or {}).get('name')}) is a {HAT_WORDS[hk]} by its name but drawn as '{sh}'")
            # (a hat drawn as something else: a denim bucket hat filed under trousers was once worn as an outfit's trousers)
            if sh in shapes and sh not in ("cap", "bcap", "beanie", "bucket") and not gk and is_hat((items.get(it) or {}).get("name")):
                bad.append(f"{oid}: {it} ({(items.get(it) or {}).get('name')}) is a {HAT_WORDS[hk]} by its name but drawn as '{sh}'")
        sh = [p.get("shape") for p in ps]
        if not any(s in tb["upper"] for s in sh):
            bad.append(f"{oid}: no top")
        if sum(s in tb["lower"] for s in sh) != 1:
            bad.append(f"{oid}: needs exactly one pair of trousers or shorts")
        if sum(s in tb["feet"] for s in sh) > 1:
            bad.append(f"{oid}: two pairs of shoes")
        if not any(s in tb["feet"] for s in sh) and o.get("occ") != "lounge":
            odd.append(f"{oid}: no shoes")
        worn = [((items.get(p.get("item")) or {}).get("name") or p.get("what", ""), p.get("shape")) for p in ps]
        spread, lim = formality_spread(worn), max(FORMALITY["styles"].get(st, FORMALITY["spread"]) for st in (o.get("style") or [""]))
        if spread > lim:
            lv = ", ".join("%s %s" % (sh, formality(n, sh)) for n, sh in worn if formality(n, sh) is not None)
            odd.append(f"{oid}: pieces {spread} apart in formality ({lv}); the builder and make_outfits.py keep to {lim}")
    return bad, odd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "site"))
    a = ap.parse_args()
    out = a.out
    os.makedirs(os.path.join(out, "data", "photos"), exist_ok=True)

    items = load("data/items.json")
    for extra in sorted(glob.glob(os.path.join(ROOT, "data", "items-*.json"))):
        for k, v in load(os.path.relpath(extra, ROOT)).items():
            items.setdefault(k, v)
    outfits = load("data/outfits.json")
    for extra in sorted(glob.glob(os.path.join(ROOT, "data", "outfits-*.json"))):
        for k, v in load(os.path.relpath(extra, ROOT)).items():
            outfits.setdefault(k, v)
    tags = load("data/styletags.json")
    checked = max((v.get("checked", "") for v in items.values()), default="")
    sp = os.path.join(ROOT, "data", "status.json")
    prev = load("data/status.json").get("prev", "") if os.path.exists(sp) else ""
    meta = {
        "status": {"checked": checked, "prev": prev, "cadence": "Prices are checked weekly"},
        "profile": PROFILE,
        "shops": {},
        "styletags": tags,
        "formality": FORMALITY,
    }

    photos = {}
    for p in sorted(glob.glob(os.path.join(ROOT, "photos", "*-[0-9][0-9].json"))):
        with open(p, encoding="utf-8") as f:
            photos.update(json.load(f))
    bycat = {}
    # Tidy before publishing: an old price more than six times the current one is a data error,
    # not a sale, and a few feeds leave a trademark sign at the start of a name.
    for v in items.values():
        if v.get("was") and v.get("price") and v["was"] > v["price"] * 6:
            v.pop("was")
        v["name"] = re.sub(r"\s{2,}", " ", re.sub(r"^[^\w(]+", "", v.get("name", ""))).strip()
    # Corrections to how an item looks on Dave (data/fixes.json), for photos the page reads wrongly. Each is checked
    # here and rides on the item as "fix", which the page applies over the photo reading (pieceLook in page.html).
    fixes = load("data/fixes.json") if os.path.exists(os.path.join(ROOT, "data", "fixes.json")) else {}
    bad = check_fixes(fixes, items)
    if bad:
        raise SystemExit("data/fixes.json: " + "; ".join(bad))
    for k, fx in fixes.items():
        if not k.startswith("_"):
            items[k]["fix"] = {f: v for f, v in fx.items() if f in FIX_FIELDS}
            if fx.get("shapes"):
                items[k]["fix"]["shapes"] = {sh: {f: v for f, v in sub.items() if f in FIX_FIELDS} for sh, sub in fx["shapes"].items()}
    # How trousers and shorts are cut, read from the shop photo (data/cuts.json), where the name reads it wrongly.
    # It rides on the item as "cut", which the page uses over its reading of the name (bottomCut in page.html).
    cuts = load("data/cuts.json") if os.path.exists(os.path.join(ROOT, "data", "cuts.json")) else {}
    bad = check_cuts(cuts, items)
    if bad:
        raise SystemExit("data/cuts.json: " + "; ".join(bad))
    for k, v in cuts.items():
        if not k.startswith("_"):
            items[k]["cut"] = v
    # The shop photos' readings, made by tools/specs.js for each item and the shape it is worn as (data/looks.json).
    # They ride on the item as "rd", which the page takes as read rather than fetching a photo pack to read the photo
    # on the device (trueFor in page.html); false for a shape still read on the device. A reading for an item no longer
    # listed is left out.
    looks = load("data/looks.json") if os.path.exists(os.path.join(ROOT, "data", "looks.json")) else {}
    for key, rd in looks.items():
        k, _, sh = key.rpartition("|")
        if k in items and sh and (isinstance(rd, dict) or rd is False):
            items[k].setdefault("rd", {})[sh] = rd
    # What M, L and XL mean at each shop (data/sizecharts.json, read from the shops' own size guides by
    # tools/size_charts.py), for the size check on the cards
    if os.path.exists(os.path.join(ROOT, "data", "sizecharts.json")):
        sc = load("data/sizecharts.json")
        bad = check_sizecharts(sc)
        if bad:
            raise SystemExit("data/sizecharts.json: " + "; ".join(bad))
        meta["sizes"] = {k: {f: v[f] for f in ("M", "L", "XL", "kind", "collar") if f in v} for k, v in sc.items() if not k.startswith("_")}
    bad, odd = check_outfits(outfits, items)
    for w in odd:
        print("note:", w)
    if bad:
        raise SystemExit("outfits: " + "; ".join(bad))
    groups = load_groups(items)
    for g, ids in groups.items():
        for k in ids:
            items[k]["pg"] = g
            items[k].pop("img_src", None)
    # Photos go in files of at most PHOTO_CHUNK per load group, so opening one category on a phone
    # fetches about a megabyte rather than the whole group's photos. "pg" names an item's photo file.
    for g, ids in groups.items():
        have = [k for k in ids if isinstance(photos.get(k), str) and photos[k].startswith("data:image/")]
        for n in range(0, len(have), PHOTO_CHUNK):
            name = "%s-p%d" % (g, n // PHOTO_CHUNK + 1)
            for k in have[n:n + PHOTO_CHUNK]:
                bycat.setdefault(name, {})[k] = photos[k]
                items[k]["pg"] = name
                items[k]["ph"] = True
    for g, m in bycat.items():
        with open(os.path.join(out, "data", "photos", g + ".json"), "w", encoding="utf-8") as f:
            json.dump(m, f, separators=(",", ":"))
    meta["photos"] = {"cats": sorted(bycat), "count": sum(len(m) for m in bycat.values())}

    os.makedirs(os.path.join(out, "data", "items"), exist_ok=True)
    for g, ids in groups.items():
        with open(os.path.join(out, "data", "items", g + ".json"), "w", encoding="utf-8") as f:
            json.dump({k: items[k] for k in ids}, f, separators=(",", ":"), ensure_ascii=False)
    index = {"_groups": ["data/items/%s.json" % g for g in groups]}
    for name, obj in (("items", index), ("outfits", outfits), ("meta", meta)):
        with open(os.path.join(out, "data", name + ".json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    shutil.copyfile(os.path.join(ROOT, "page.html"), os.path.join(out, "index.html"))
    # the app icon and web manifest, for the tab and for a phone's home screen
    shutil.copyfile(os.path.join(ROOT, "manifest.webmanifest"), os.path.join(out, "manifest.webmanifest"))
    os.makedirs(os.path.join(out, "icons"), exist_ok=True)
    for g in sorted(os.listdir(os.path.join(ROOT, "icons"))):
        shutil.copyfile(os.path.join(ROOT, "icons", g), os.path.join(out, "icons", g))
    # Dave's 3D body (tools/build_body.py); without it the page falls back to the hand-built body
    body = os.path.join(ROOT, "data", "body.json")
    if os.path.exists(body):
        shutil.copyfile(body, os.path.join(out, "data", "body.json"))
    # the draped garment templates (tools/build_garments.py), read by the page with the body (window.__drape)
    gdir = os.path.join(ROOT, "data", "garments")
    if os.path.isdir(gdir):
        os.makedirs(os.path.join(out, "data", "garments"), exist_ok=True)
        for g in sorted(os.listdir(gdir)):
            if g.endswith(".json"): shutil.copyfile(os.path.join(gdir, g), os.path.join(out, "data", "garments", g))
    print(f"{len(items)} picks in {len(groups)} load groups (largest {max(len(v) for v in groups.values())}), "
          f"{len(outfits)} outfits, {meta['photos']['count']} photos -> {out}")


if __name__ == "__main__":
    main()
