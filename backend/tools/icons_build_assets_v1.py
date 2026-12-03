"""Erzeugt die Datendateien fuer sys_icons aus den Quellen (Spezifikation docs/specs/PDVM_ICONS_SPEC_V1.md, Phase 1).

Ausgabe (backend/config/icons/, wird eingecheckt; das Seed-Werkzeug liest nur diese Dateien):
  color_schemes_v1.json    Farbschemen aus den CREATE_VARIANT-Zeilen von PDVM_Icons.bat (+ Glyphfarben je Modus)
  app_master_v1.json       Master-Layouts FULL/MINI mit Platzhaltern (Texte als Pfade)
  app_letters_v1.json      Buchstaben A-Z0-9 als Pfade (Inter Bold, OFL-1.1)
  glyphs_lucide_v1.json    kuratierte Lucide-Glyphen (Quelle: icon_catalog_v1.txt, ISC-Lizenz)

Quellen liegen ausserhalb des Repositorys und werden als Parameter uebergeben. Entwicklungswerkzeug: benoetigt `fonttools`
(pip install fonttools) und die npm-Pakete lucide-static (Knoten, Tags) sowie lucide-react (Aliase).

Aufruf aus backend/:
  ..\\.venv\\Scripts\\python.exe tools\\icons_build_assets_v1.py ^
      --bat <...>\\icons\\Projekt\\PDVM_Icons.bat ^
      --font-bold C:\\Windows\\Fonts\\Inter-Bold-slnt=0.ttf --font-regular C:\\Windows\\Fonts\\Inter-Regular-slnt=0.ttf ^
      --lucide-static <...>\\lucide-static\\package --lucide-react <...>\\frontend\\node_modules\\lucide-react
  Optional: --preview <Ordner> schreibt Beispiel-SVGs der App-Icons zur Sichtpruefung.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.icon_compose import compose_app_svg, resolve_colors  # noqa: E402

CONFIG_DIR = BACKEND_DIR / "config" / "icons"
CATALOG_FILE = CONFIG_DIR / "icon_catalog_v1.txt"

PDVM_DUNKEL, PDVM_HELL = "#424242", "#FFFFFF"
BUCH_DUNKEL, BUCH_HELL = "#212121", "#F1F1F1"
ROLE_REFS = {"PDVM_DUNKEL": PDVM_DUNKEL, "PDVM_HELL": PDVM_HELL, "BUCH_DUNKEL": BUCH_DUNKEL, "BUCH_HELL": BUCH_HELL}

# Anzeigenamen (DE, EN) der Grundfarben aus dem Generator
COLOR_LABELS = {
    "blau": ("Blau", "Blue"), "hellblau": ("Hellblau", "Light blue"), "cyan": ("Cyan", "Cyan"),
    "teal": ("Blaugrün", "Teal"), "grau": ("Grau", "Grey"), "blaugrau": ("Blaugrau", "Blue grey"),
    "rot": ("Rot", "Red"), "gelb": ("Gelb", "Yellow"), "amber": ("Bernstein", "Amber"),
    "orange": ("Orange", "Orange"), "deep_orange": ("Dunkelorange", "Deep orange"), "gruen": ("Grün", "Green"),
    "hellgruen": ("Hellgrün", "Light green"), "lime": ("Limette", "Lime"), "pink": ("Pink", "Pink"),
    "lila": ("Lila", "Purple"), "indigo": ("Indigo", "Indigo"), "deep_purple": ("Dunkellila", "Deep purple"),
    "braun": ("Braun", "Brown"),
}
# App-Sonderschemen aus dem Generator: kein Hell/Dunkel-Paar, Dunkelvariante vom Akzent-Verwandten
SPECIAL_SCHEMES = {
    "Yellow_System": ("system", ("System (Gelb)", "System (yellow)"), "gelb_a"),
    "Green_Kasse": ("kasse", ("Kasse (Grün)", "Register (green)"), "gruen_a"),
}
GLYPH_BG = {"LIGHT": "#FFFFFF", "DARK": "#1E1E1E"}
GLYPH_MIN_CONTRAST = 3.0

VARIANT_RE = re.compile(
    r'^\s*(?:REM\s+)?call\s+:CREATE_VARIANT\s+"(?P<name>[^"]+)"\s+"(?P<hell>#[0-9A-Fa-f]{6})"\s+"(?P<dunkel>#[0-9A-Fa-f]{6})"'
    r'\s+"(?P<letter>[^"]*)"\s+"%(?P<pdvm>[A-Z_]+)%"\s+"%(?P<buch>[A-Z_]+)%"',
    re.IGNORECASE,
)


def luminance(color: str) -> float:
    channels = []
    for i in (1, 3, 5):
        c = int(color[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(color: str, target: str, amount: float) -> str:
    out = "#"
    for i in (1, 3, 5):
        c, t = int(color[i:i + 2], 16), int(target[i:i + 2], 16)
        out += f"{round(c + (t - c) * amount):02X}"
    return out


def glyph_colors(light: dict, dark: dict) -> dict:
    """Standard-Glyphfarben je Modus: erste Rollenfarbe mit >= 3:1 gegen den Referenzhintergrund (WCAG 1.4.11)."""
    result = {}
    for mode, target, candidates in (
        ("LIGHT", "#000000", [light["DUNKEL"], dark["HELL"], dark["DUNKEL"]]),
        ("DARK", "#FFFFFF", [light["DUNKEL"], light["HELL"]]),
    ):
        bg = GLYPH_BG[mode]
        pick = next((c for c in candidates if contrast(c, bg) >= GLYPH_MIN_CONTRAST), None)
        if pick is None:
            pick, step = candidates[-1], 0.0
            while contrast(pick, bg) < GLYPH_MIN_CONTRAST and step < 1.0:
                step += 0.05
                pick = mix(candidates[-1], target, step)
        result[mode] = pick.upper()
    return result


def scheme_key(name: str) -> tuple[str, str]:
    """('Deep_Orange_A_Light') -> ('deep_orange_a', 'LIGHT')"""
    base, _, mode = name.rpartition("_")
    key = base.lower().replace("ü", "ue").replace("red_a", "rot_a")
    if key == "red":
        key = "rot"
    return key, mode.upper()


def build_schemes(bat_file: Path) -> list[dict]:
    raw: dict[str, dict] = {}
    specials: dict[str, dict] = {}
    data = bat_file.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    for line in text.splitlines():
        m = VARIANT_RE.match(line)
        if not m:
            continue
        roles = {
            "HELL": m["hell"].upper(), "DUNKEL": m["dunkel"].upper(),
            "PDVM": ROLE_REFS[m["pdvm"].upper()], "BUCH": ROLE_REFS[m["buch"].upper()],
        }
        if m["name"] in SPECIAL_SCHEMES:
            specials[m["name"]] = roles
            continue
        key, mode = scheme_key(m["name"])
        if mode not in {"LIGHT", "DARK"}:
            raise SystemExit(f"Variante ohne Light/Dark-Endung: {m['name']}")
        raw.setdefault(key, {})[mode] = roles

    for name, (key, _labels, dark_from) in SPECIAL_SCHEMES.items():
        if name not in specials:
            raise SystemExit(f"Sonderschema {name} fehlt im Generator")
        raw[key] = {"LIGHT": specials[name], "DARK": dict(raw[dark_from]["DARK"])}

    schemes = []
    for key, modes in sorted(raw.items()):
        if set(modes) != {"LIGHT", "DARK"}:
            raise SystemExit(f"Schema {key} hat nicht beide Modi: {sorted(modes)}")
        if key in {v[0] for v in SPECIAL_SCHEMES.values()}:
            labels = next(v[1] for v in SPECIAL_SCHEMES.values() if v[0] == key)
        else:
            accent = key.endswith("_a")
            de, en = COLOR_LABELS[key[:-2] if accent else key]
            labels = (de + (" (Akzent)" if accent else ""), en + (" (accent)" if accent else ""))
        schemes.append({
            "key": key,
            "label": {"DE-DE": labels[0], "EN-US": labels[1]},
            "LIGHT": modes["LIGHT"],
            "DARK": modes["DARK"],
            "GLYPH": glyph_colors(modes["LIGHT"], modes["DARK"]),
        })
    return schemes


def _outline(font, glyph_name: str, xoff: float = 0.0):
    """Pfad (y nach unten, Grundlinie bei y=0), Begrenzungsrahmen und Vorschub eines Zeichens."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen

    glyphs = font.getGlyphSet()
    path_pen = SVGPathPen(glyphs, ntos=lambda v: str(int(round(v))))
    bounds_pen = BoundsPen(glyphs)
    flip = (1, 0, 0, -1, xoff, 0)
    glyphs[glyph_name].draw(TransformPen(path_pen, flip))
    glyphs[glyph_name].draw(TransformPen(bounds_pen, flip))
    return path_pen.getCommands(), bounds_pen.bounds, glyphs[glyph_name].width


def cap_height(font) -> int:
    """Versalhoehe aus dem Zeichen H (der OS/2-Wert ist in manchen Instanzen der Schrift unbrauchbar)."""
    _, bounds, _ = _outline(font, font.getBestCmap()[ord("H")])
    return int(round(-bounds[1]))


def build_letters(font_file: Path) -> dict:
    from fontTools.ttLib import TTFont

    font = TTFont(str(font_file))
    cmap = font.getBestCmap()
    names = {nr.nameID: nr.toUnicode() for nr in font["name"].names if nr.platformID == 3}
    glyphs = {}
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
        d, bounds, width = _outline(font, cmap[ord(ch)])
        glyphs[ch] = {"D": d, "W": width, "BBOX": [int(round(b)) for b in bounds]}
    return {
        "FONT": names.get(4, "Inter Bold"), "LICENSE": "OFL-1.1", "COPYRIGHT": names.get(0, ""),
        "UNITS_PER_EM": font["head"].unitsPerEm, "CAP_HEIGHT": cap_height(font), "GLYPHS": glyphs,
    }


def build_master(regular_font_file: Path) -> dict:
    """Master-Layouts (Koordinaten im 1024er Raster der bisherigen Icons)."""
    from fontTools.ttLib import TTFont

    font = TTFont(str(regular_font_file))
    cmap = font.getBestCmap()
    cap = cap_height(font)
    parts, xoff = [], 0
    xmin = xmax = None
    for ch in "PDVM":
        d, bounds, width = _outline(font, cmap[ord(ch)], xoff)
        parts.append(d)
        xmin = bounds[0] if xmin is None else xmin
        xmax = bounds[2]
        xoff += width
    wordmark_cap_px, wordmark_baseline, center = 130.0, 262.0, 512.0
    scale = wordmark_cap_px / cap
    tx = center - scale * (xmin + xmax) / 2
    wordmark = (f'<path transform="translate({tx:.3f} {wordmark_baseline:.0f}) scale({scale:.5f})" '
                f'd="{"".join(parts)}" fill="{{{{PDVM}}}}"/>')
    background = '<rect width="1024" height="1024" rx="238" fill="{{HELL}}"/>'
    return {
        "VIEWBOX": "0 0 1024 1024",
        "FULL": (background + wordmark
                 + '<rect x="82" y="337" width="865" height="6" fill="{{DUNKEL}}"/>'
                 + '<path d="M300 604H373V777H725V860H300Z" fill="{{DUNKEL}}"/>{{LETTER}}'),
        "MINI": background + '<path d="M120 130H206V794H904V880H120Z" fill="{{DUNKEL}}"/>{{LETTER}}',
        "MINI_BELOW_PX": 48,
        "LETTER_BOX": {
            "FULL": {"X": 330, "Y": 392, "W": 400, "H": 365},
            "MINI": {"X": 246, "Y": 130, "W": 620, "H": 640},
        },
        "NOTE": "Texte sind Pfade (Inter Regular fuer PDVM). Platzhalter: HELL, DUNKEL, PDVM, BUCH, LETTER.",
    }


def parse_catalog(path: Path) -> list[dict]:
    entries, seen = [], set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        cells = [c.strip() for c in text.split("|")]
        if len(cells) != 5:
            raise SystemExit(f"{path.name}:{number}: erwartet 5 Spalten, gefunden {len(cells)}")
        icon_id, category, de, en, tags = cells
        if icon_id in seen:
            raise SystemExit(f"{path.name}:{number}: doppelte Icon-ID {icon_id}")
        seen.add(icon_id)
        entries.append({"id": icon_id, "category": category, "de": de, "en": en,
                        "tags_de": [t.strip() for t in tags.split(",") if t.strip()]})
    return entries


def pascal(icon_id: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in icon_id.split("-"))


def load_aliases(lucide_react_dir: Path) -> dict[str, list[str]]:
    index = (lucide_react_dir / "dist" / "esm" / "lucide-react.js").read_text(encoding="utf-8")
    by_file: dict[str, list[str]] = {}
    for m in re.finditer(r"export \{ (.*?) \} from '\./icons/([a-z0-9-]+)\.js';", index):
        names = [part.split(" as ")[1].strip() for part in m[1].split(",")]
        by_file.setdefault(m[2], []).extend(names)
    return by_file


def build_glyphs(lucide_static: Path, lucide_react: Path) -> list[dict]:
    nodes = json.loads((lucide_static / "icon-nodes.json").read_text(encoding="utf-8"))
    tags = json.loads((lucide_static / "tags.json").read_text(encoding="utf-8"))
    names_by_file = load_aliases(lucide_react)
    glyphs, missing = [], []
    for entry in parse_catalog(CATALOG_FILE):
        icon_id = entry["id"]
        if icon_id not in nodes:
            missing.append(icon_id)
            continue
        key = pascal(icon_id)
        names = names_by_file.get(icon_id, [])
        aliases = sorted(
            n for n in names
            if n != key and not n.startswith("Lucide") and not (n.endswith("Icon") and n[:-4] in names)
        )
        glyphs.append({
            "key": key, "id": icon_id, "aliases": aliases, "category": entry["category"],
            "de": {"label": entry["de"], "tags": entry["tags_de"]},
            "en": {"label": entry["en"], "tags": [t.lower() for t in (tags.get(icon_id) or [])[:6]]},
            "nodes": nodes[icon_id],
        })
    if missing:
        raise SystemExit(f"Nicht in lucide-static vorhanden: {', '.join(missing)}")
    return glyphs


def write_json(name: str, payload: dict, compact: bool) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    text = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) if compact
            else json.dumps(payload, ensure_ascii=False, indent=2))
    (CONFIG_DIR / name).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"  {name}: {len(text) / 1024:.1f} KB")


def write_preview(folder: Path, schemes: list[dict], master: dict, letters: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    by_key = {s["key"]: s for s in schemes}
    samples = [("system", "S"), ("kasse", "K"), ("blau", "A"), ("rot", "W"), ("braun", "0"), ("gelb_a", "M")]
    for key, letter in samples:
        for mode in ("light", "dark"):
            colors = resolve_colors(by_key[key], mode)
            for layout in ("full", "mini"):
                svg = compose_app_svg(master, letters, letter=letter, colors=colors, layout=layout)
                (folder / f"{key}_{letter}_{mode}_{layout}.svg").write_text(svg, encoding="utf-8")
    print(f"  Vorschau: {len(samples) * 4} SVG in {folder}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bat", type=Path, required=True)
    ap.add_argument("--font-bold", type=Path, required=True)
    ap.add_argument("--font-regular", type=Path, required=True)
    ap.add_argument("--lucide-static", type=Path, required=True)
    ap.add_argument("--lucide-react", type=Path, required=True)
    ap.add_argument("--preview", type=Path)
    args = ap.parse_args()

    schemes = build_schemes(args.bat)
    master = build_master(args.font_regular)
    letters = build_letters(args.font_bold)
    glyphs = build_glyphs(args.lucide_static, args.lucide_react)
    print(f"{len(schemes)} Schemen, {len(glyphs)} Glyphen, {len(letters['GLYPHS'])} Buchstaben")
    write_json("color_schemes_v1.json", {"version": 1, "schemes": schemes}, compact=False)
    write_json("app_master_v1.json", {"version": 1, "master": master}, compact=False)
    write_json("app_letters_v1.json", {"version": 1, "letters": letters}, compact=True)
    write_json("glyphs_lucide_v1.json", {"version": 1, "source": "lucide-static 0.482.0", "glyphs": glyphs}, compact=True)
    if args.preview:
        write_preview(args.preview, schemes, master, letters)


if __name__ == "__main__":
    main()
