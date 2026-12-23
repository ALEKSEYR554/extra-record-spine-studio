import json
import re
from collections import Counter
from pathlib import Path

MODELS = Path("studio_data/models")
PRESETS = Path("studio_data/presets")

print("=== ПРОВЕРКА МОДЕЛЕЙ ===")
for d in sorted(p for p in MODELS.iterdir() if p.is_dir()):
    atlas_p = d / f"{d.name}.atlas"
    skel_p = d / f"{d.name}.skel"
    if not atlas_p.is_file():
        print(f"[MISS] {d.name}: нет {atlas_p.name}")
        continue

    text = atlas_p.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    pages = []
    rotates = Counter()
    sizes = []

    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.lower().startswith("size:"):
            sizes.append(s.split(":", 1)[1].strip())
            if i > 0:
                pages.append(lines[i - 1].strip())
        elif s.lower().startswith("rotate:"):
            rotates[s.split(":", 1)[1].strip()] += 1

    missing_png = [p for p in pages if not (d / p).is_file()]
    ver = "?"
    if skel_p.is_file():
        head = skel_p.read_bytes()[:128]
        m = re.search(rb"([34]\.\d+\.\d+)", head)
        ver = m.group(1).decode("ascii") if m else "?"

    # Печатаем все проблемные или многостраничные модели
    if missing_png or len(pages) > 1 or "180" in rotates or "270" in rotates:
        print(
            f"{d.name:10s} | Spine {ver:6s} | pages={len(pages)} {pages} | "
            f"sizes={sizes} | rotate={dict(rotates)} | MISSING={missing_png}"
        )

print("\n=== ПРОВЕРКА SeAlc00 (00_Def00 / 01_Basaku00 / 01_Basaku01) ===")
alc_p = PRESETS / "SeAlc00.json"
if alc_p.is_file():
    data = json.loads(alc_p.read_text(encoding="utf-8-sig"))
    for gname in ("00_Def00", "01_Basaku00", "01_Basaku01"):
        g = data["groups"].get(gname)
        if not g:
            continue
        print(f"\nGroup: {gname}")
        for slot_type, part_name in g["slots"].items():
            anims = data["parts"].get(part_name, {}).get("anims", [])
            print(f"  {slot_type:8s} -> {part_name}")
            for a in anims:
                print(
                    f"     anim={a['name']} | track={a.get('track')} | "
                    f"alpha={a['alpha']} | loop={a['loop']} | mix={a['mix']} | delay={a['delay']}"
                )