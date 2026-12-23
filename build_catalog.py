import base64
import json
import re
import shutil
from pathlib import Path

EXPORT_ROOT = Path(".")
OUT_DIR = Path("studio_data")
VOWEL_RE = re.compile(r"(?:^|[_\-])([aiueo])\d*$", re.IGNORECASE)

DEFAULT_RANDOM_IDLE = [
    "00x_Idle_Random1_L",
    "00x_Idle_Random2_L",
    "00x_Idle_Random3_R",
    "00x_Idle_Random4_Yosomi_D",
    "00x_Idle_Random5_Yosomi_L",
    "00x_Idle_Random6_Yosomi",
]


def find_spine_asset_dir(root: Path) -> Path:
    if root.name.lower() == "spineasset" and root.is_dir():
        return root
    if (root / "SpineAsset").is_dir():
        return root / "SpineAsset"
    for p in root.rglob("SpineAsset"):
        if p.is_dir() and (p / "Common").is_dir():
            return p
    raise FileNotFoundError("Не найдена папка SpineAsset внутри EXPORT_ROOT.")


def load_rows_from_path(path: Path, cache: dict) -> dict:
    key = str(path.resolve())
    if key in cache:
        return cache[key]
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = {}
    if isinstance(data, list) and data and isinstance(data[0], dict):
        rows = data[0].get("Rows") or {}
    elif isinstance(data, dict):
        rows = data.get("Rows") or {}
    cache[key] = rows
    return rows


def ref_to_rel_json(spine_dir: Path, ref) -> Path | None:
    """Переводит '/Game/Record/SpineAsset/Master/MaRin00/DataTable/DT_MaRin00.DT_MaRin00' в путь на диске."""
    if not isinstance(ref, dict):
        return None
    raw = ref.get("AssetPathName") or ref.get("ObjectPath") or ""
    if not raw:
        return None
    clean = raw.split(".")[0].replace("\\", "/")
    marker = "SpineAsset/"
    idx = clean.lower().find(marker.lower())
    if idx == -1:
        return None
    rel = clean[idx + len(marker):]
    cand = spine_dir / (rel + ".json")
    if cand.is_file():
        return cand
    # Фоллбек без учёта регистра
    parts = rel.split("/")
    cur = spine_dir
    for i, part in enumerate(parts):
        target = (part + ".json").lower() if i == len(parts) - 1 else part.lower()
        found = next((c for c in cur.iterdir() if c.name.lower() == target), None)
        if not found:
            return None
        cur = found
    return cur


def find_key(obj, key_low: str):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() == key_low:
                return v
        for v in obj.values():
            r = find_key(v, key_low)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for item in obj:
            r = find_key(item, key_low)
            if r is not None:
                return r
    return None


def asset_stem(asset_ref) -> str | None:
    if not isinstance(asset_ref, dict):
        return None
    obj_path = asset_ref.get("ObjectPath") or ""
    if obj_path:
        return Path(obj_path.split(".")[0]).name
    obj_name = asset_ref.get("ObjectName") or ""
    if "'" in obj_name:
        return obj_name.split("'")[1]
    return None


def clean_type(t: str | None) -> str:
    return (t or "").split("::")[-1]


def index_datatables(char_dir: Path) -> dict[str, Path]:
    dt_dir = char_dir / "DataTable"
    lookup: dict[str, Path] = {}
    if dt_dir.is_dir():
        for p in dt_dir.rglob("*.json"):
            lookup[p.stem.lower()] = p
    return lookup


def build_presets(master_path: Path, lookup: dict[str, Path], cache: dict) -> dict:
    master_rows = load_rows_from_path(master_path, cache)
    parts: dict[str, dict] = {}
    groups: dict[str, dict] = {}

    def load_part_anims(dt_stem: str) -> list[dict]:
        p = lookup.get(dt_stem.lower())
        if not p:
            return []
        return [
            {
                "name": a.get("AnimationName"),
                "track": int(a.get("TrackNumber", 0)),
                "alpha": float(a.get("Alpha", 1.0)),
                "mix": float(a.get("MixDuration", 0.2)),
                "scale": float(a.get("TimeScale", 1.0)),
                "delay": float(a.get("Delay", 0.0)),
                "loop": bool(a.get("bLoop", False)),
            }
            for a in load_rows_from_path(p, cache).values()
            if a.get("AnimationName")
        ]

    for row_name, row in master_rows.items():
        ptype = clean_type(row.get("PresetType"))
        dt_stem = asset_stem(row.get("AnimationDataTableAsset"))
        if not dt_stem:
            continue

        if ptype == "Group":
            g_path = lookup.get(dt_stem.lower())
            if not g_path:
                continue
            slots = {}
            for _, g_row in load_rows_from_path(g_path, cache).items():
                slot_type = clean_type(g_row.get("PresetType"))
                part_stem = asset_stem(g_row.get("PresetDataTableAsset"))
                part_key = g_row.get("PresetRowName") or part_stem
                if not part_key:
                    continue
                if part_stem and part_key not in parts:
                    anims = load_part_anims(part_stem)
                    if anims:
                        parts[part_key] = {"type": slot_type, "anims": anims}
                if part_key in parts:
                    slots[slot_type] = part_key
            groups[row_name] = {
                "randomIdle": bool(row.get("bUseRandomIdle", False)),
                "slots": slots,
            }
        elif row_name not in parts:
            anims = load_part_anims(dt_stem)
            if anims:
                parts[row_name] = {"type": ptype, "anims": anims}

    vowels = {v: [] for v in "aiueo"}
    other_overwrite = []
    for p_name, info in sorted(parts.items()):
        if info["type"] == "Overwrite":
            m = VOWEL_RE.search(p_name)
            if not m and info["anims"]:
                m = VOWEL_RE.search(info["anims"][0]["name"])
            if m:
                vowels[m.group(1).lower()].append(p_name)
            else:
                other_overwrite.append(p_name)

    return {
        "groups": groups,
        "parts": parts,
        "lipSync": {
            "hasOverwrite": any(vowels.values()) or bool(other_overwrite),
            "vowels": vowels,
            "other": other_overwrite,
        },
    }


def extract_model(char_dir: Path, char_id: str, atlas_json: Path, data_json: Path, model_out: Path) -> dict | None:
    if not atlas_json or not data_json or not atlas_json.is_file() or not data_json.is_file():
        return None

    raw_atlas = find_key(json.loads(atlas_json.read_text(encoding="utf-8-sig")), "rawdata")
    raw_data = find_key(json.loads(data_json.read_text(encoding="utf-8-sig")), "rawdata")
    if not isinstance(raw_atlas, str) or not raw_atlas.strip() or raw_data is None:
        print(f"  [WARN] Нет rawData для {char_id}")
        return None

    png_files = sorted(f for f in char_dir.rglob("*.png") if f.is_file())
    png_by_stem = {f.stem.lower(): f for f in png_files}

    model_out.mkdir(parents=True, exist_ok=True)
    copied_pngs = []
    for png in png_files:
        dst = model_out / png.name
        if not dst.exists() or dst.stat().st_size != png.stat().st_size:
            shutil.copy2(png, dst)
        copied_pngs.append(png.name)

    lines = raw_atlas.replace("\r\n", "\n").splitlines()
    page_idx = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.lower().endswith(".png"):
            orig_stem = Path(s).stem.lower()
            if orig_stem in png_by_stem:
                lines[i] = png_by_stem[orig_stem].name
            elif len(png_files) == 1:
                lines[i] = png_files[0].name
            elif page_idx < len(png_files):
                lines[i] = png_files[page_idx].name
            page_idx += 1

    atlas_path = model_out / f"{char_id}.atlas"
    atlas_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if isinstance(raw_data, list):
        skel_bytes = bytes(int(x) & 0xFF for x in raw_data)
    elif isinstance(raw_data, str):
        stripped = raw_data.strip()
        if stripped.startswith("{"):
            skel_bytes = stripped.encode("utf-8")
        else:
            try:
                skel_bytes = base64.b64decode(stripped)
            except Exception:
                skel_bytes = bytes.fromhex(re.sub(r"\s+", "", stripped))
    else:
        return None

    is_json = skel_bytes.lstrip().startswith(b"{")
    skel_path = model_out / f"{char_id}{'.json' if is_json else '.skel'}"
    skel_path.write_bytes(skel_bytes)

    if is_json:
        ver = json.loads(skel_bytes.decode("utf-8")).get("skeleton", {}).get("spine", "?")
    else:
        m = re.search(rb"([34]\.\d+\.\d+)", skel_bytes[:128])
        ver = m.group(1).decode("ascii") if m else "?"

    return {
        "skel": f"./{OUT_DIR.name}/models/{char_id}/{skel_path.name}",
        "atlas": f"./{OUT_DIR.name}/models/{char_id}/{atlas_path.name}",
        "textures": copied_pngs,
        "spineVersion": ver,
    }


def main():
    spine_dir = find_spine_asset_dir(EXPORT_ROOT)
    common_dt = spine_dir / "Common" / "DataTable"
    list_path = common_dt / "DT_CharacterAnimationDataList.json"
    if not list_path.is_file():
        raise FileNotFoundError(f"Не найден {list_path}")

    cache: dict = {}
    blink_path = common_dt / "DT_SpineBlinkAnimationName.json"
    blink_names = sorted(load_rows_from_path(blink_path, cache).keys()) if blink_path.is_file() else []

    presets_dir = OUT_DIR / "presets"
    models_dir = OUT_DIR / "models"
    presets_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)

    rows = load_rows_from_path(list_path, cache)
    written_presets: dict[str, dict] = {}
    manifest_chars = []

    for cid, row in sorted(rows.items()):
        skel_json = ref_to_rel_json(spine_dir, row.get("SkeletonDataAsset"))
        atlas_json = ref_to_rel_json(spine_dir, row.get("AtlasAsset"))
        dt_master = ref_to_rel_json(spine_dir, row.get("AnimationDataTable"))

        if not skel_json or not atlas_json:
            continue

        char_dir = skel_json.parent
        category = char_dir.parent.name  # Master / Servant / Npc
        model_meta = extract_model(char_dir, cid, atlas_json, skel_json, models_dir / cid)
        if not model_meta:
            continue

        preset_rel = None
        group_count = 0
        has_lipsync = False

        if dt_master and dt_master.is_file():
            base_dir = dt_master.parent.parent  # .../MaRin00
            base_lookup = index_datatables(base_dir)
            local_lookup = index_datatables(char_dir) if char_dir != base_dir else {}
            preset_key = cid if local_lookup else base_dir.name

            if preset_key not in written_presets:
                pdata = build_presets(dt_master, {**base_lookup, **local_lookup}, cache)
                (presets_dir / f"{preset_key}.json").write_text(
                    json.dumps(pdata, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                written_presets[preset_key] = {
                    "groups": len(pdata["groups"]),
                    "lipSync": pdata["lipSync"]["hasOverwrite"],
                }

            meta = written_presets[preset_key]
            preset_rel = f"./{OUT_DIR.name}/presets/{preset_key}.json"
            group_count = meta["groups"]
            has_lipsync = meta["lipSync"]

        manifest_chars.append({
            "id": cid,
            "category": category,
            "preset": preset_rel,
            "groups": group_count,
            "hasLipSync": has_lipsync,
            "captureOffset": row.get("CaptureOffset") or {"X": 0, "Y": 0, "Z": 0},
            **model_meta,
        })
        print(f"[OK] {cid:10s} ({category:7s}) | Spine {model_meta['spineVersion']} | PNG: {len(model_meta['textures'])} | Эмоций: {group_count}")

    manifest = {
        "defaults": {
            "randomIdleAnimations": DEFAULT_RANDOM_IDLE,
            "randomIdleMinSec": 10.0,
            "randomIdleMaxSec": 20.0,
            "silenceThresholdDb": -30.0,
            "intervalSec": 0.1,
            "blinkAnimations": blink_names,
        },
        "characters": manifest_chars,
    }
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[DONE] Персонажей: {len(manifest_chars)}, Blink-анимаций: {len(blink_names)}")


if __name__ == "__main__":
    main()