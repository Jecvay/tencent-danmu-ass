#!/usr/bin/env python3
"""Download danmaku from Tencent Video and convert to ASS subtitles."""

import re
import sys
import random
import asyncio
import argparse
import aiohttp
import xml.etree.ElementTree as ET
from xml.dom import minidom
from pathlib import Path

try:
    import dmconvert
    HAS_DMCONVERT = True
except ImportError:
    HAS_DMCONVERT = False

SEGMENT_URL = "https://dm.video.qq.com/barrage/segment/{vid}/t/v1/{start}/{end}"
SEGMENT_STEP = 30000
MAX_DURATION = 3600000
MAX_CONSECUTIVE_EMPTY = 5

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://v.qq.com/",
}


# ── download ──────────────────────────────────────────────────────────────────

async def fetch_segment(session, vid, start, end):
    url = SEGMENT_URL.format(vid=vid, start=start, end=end)
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                return []
            data = await resp.json(content_type=None)
            return data.get("barrage_list") or []
    except Exception:
        return []


async def download_episode_danmu(session, ep, vid):
    print(f"  EP{ep} ({vid}): fetching segments...", flush=True)
    all_barrages = []
    consecutive_empty = 0
    start = 0

    while start < MAX_DURATION:
        end = start + SEGMENT_STEP
        barrages = await fetch_segment(session, vid, start, end)
        if barrages:
            all_barrages.extend(barrages)
            consecutive_empty = 0
        else:
            consecutive_empty += 1
            if consecutive_empty >= MAX_CONSECUTIVE_EMPTY:
                break
        start = end
        await asyncio.sleep(0.05)

    print(f"  EP{ep}: {len(all_barrages)} danmaku collected", flush=True)
    return all_barrages


# ── filtering ─────────────────────────────────────────────────────────────────

def _assign_lanes(items, get_time_ms, max_rows=20, scroll_duration_ms=12000, max_delay_ms=2000):
    """
    Lane-based filter inspired by https://github.com/taseikyo/bili-danmaku-ass.
    Assigns items to lanes; drops any item that can't be placed within max_delay_ms.
    """
    timed = sorted(((get_time_ms(item), item) for item in items), key=lambda x: x[0])
    lane_free_at = [0] * max_rows
    kept = []
    for t, item in timed:
        best = min(range(max_rows), key=lambda i: (lane_free_at[i], random.random()))
        delay = max(0, lane_free_at[best] - t)
        if delay <= max_delay_ms:
            kept.append(item)
            lane_free_at[best] = t + delay + scroll_duration_ms
    return kept


def filter_barrages(barrages):
    return _assign_lanes(barrages, lambda b: int(b.get("time_offset", 0)))


# ── XML ───────────────────────────────────────────────────────────────────────

def to_bilibili_xml(barrages):
    root = ET.Element("i")
    ET.SubElement(root, "chatserver").text = "chat.bilibili.com"
    ET.SubElement(root, "chatid").text = "0"
    ET.SubElement(root, "mission").text = "0"
    ET.SubElement(root, "maxlimit").text = "6000"
    ET.SubElement(root, "state").text = "0"
    ET.SubElement(root, "real_name").text = "0"
    ET.SubElement(root, "source").text = "tencent"

    for b in barrages:
        time_sec = int(b.get("time_offset", 0)) / 1000.0
        content = b.get("content", "").strip()
        if not content:
            continue
        create_time = b.get("create_time", 0)
        bid = b.get("id", "0")
        user_hash = abs(hash(bid)) % (10 ** 8)
        p_attr = f"{time_sec:.3f},1,25,16777215,{create_time},0,{user_hash},0"
        d = ET.SubElement(root, "d")
        d.set("p", p_attr)
        d.text = content

    xml_str = ET.tostring(root, encoding="unicode")
    reparsed = minidom.parseString(f'<?xml version="1.0" encoding="utf-8"?>{xml_str}')
    return reparsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


# ── ASS conversion ────────────────────────────────────────────────────────────

def _ass_time_to_ms(t):
    h, m, s = t.split(":")
    sec, cs = s.split(".")
    return (int(h) * 3600 + int(m) * 60 + int(sec)) * 1000 + int(cs) * 10


def _lane_filter(dialogue_lines):
    def start_ms(line):
        return _ass_time_to_ms(line.split(",", 3)[1])
    return _assign_lanes(dialogue_lines, start_ms)


def convert_to_ass(xml_path, ass_path):
    from dmconvert.convert import convert_xml_to_ass

    display_height = 700   # danmaku confined to top N px of a 2160p screen
    font_size = 54
    outline_width = "2.0"
    y_min = font_size // 2
    y_max = display_height - font_size // 2

    # ASS color format: &HBBGGRR
    colors = [
        "&HFFFFFF",  # white
        "&H00FFFF",  # yellow  (RGB 255,255,0)
        "&HFFFF00",  # cyan    (RGB 0,255,255)
        "&H0080FF",  # orange  (RGB 255,128,0)
        "&HFF80FF",  # pink    (RGB 255,128,255)
        "&H80FF80",  # mint    (RGB 128,255,128)
        "&HFFB0B0",  # lavender(RGB 176,176,255)
    ]

    convert_xml_to_ass(
        font_size=font_size,
        sc_font_size=font_size,
        resolution_x=3840,
        resolution_y=2160,
        xml_file=str(xml_path),
        ass_file=str(ass_path),
    )

    text = ass_path.read_text(encoding="utf-8")
    all_lines = text.split("\n")

    header, dialogues = [], []
    for line in all_lines:
        (dialogues if line.startswith("Dialogue:") else header).append(line)

    before = len(dialogues)
    dialogues = _lane_filter(dialogues)
    print(f"    lane filter: {before} → {len(dialogues)} dialogue lines")

    re_move = re.compile(r"(\\(?:move|pos)\()([\d.,\-]+)(\))")
    re_color = re.compile(r"\\c&H[0-9A-Fa-f]+")

    def randomize_y(m):
        prefix = m.group(1)
        coords = m.group(2).split(",")
        y = random.randint(y_min, y_max)
        for i in [1, 3]:
            if i < len(coords):
                try:
                    float(coords[i])
                    coords[i] = str(y)
                except ValueError:
                    pass
        return prefix + ",".join(coords) + ")"

    patched = []
    for line in header:
        if line.startswith("Style:"):
            parts = line.split(",")
            if len(parts) > 16:
                parts[16] = outline_width
            line = ",".join(parts)
        patched.append(line)

    for line in dialogues:
        line = re_move.sub(randomize_y, line)
        line = re_color.sub(rf"\\c{random.choice(colors)}", line)
        patched.append(line)

    ass_path.write_text("\n".join(patched), encoding="utf-8")


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(
        description="Download Tencent Video danmaku and convert to ASS subtitles.",
        epilog=(
            "examples:\n"
            "  # download episodes and convert\n"
            "  %(prog)s --name MyShow 1:abc123vid 2:def456vid\n\n"
            "  # convert existing XML files (auto-discover)\n"
            "  %(prog)s --name MyShow --convert-only\n\n"
            "  # convert specific episodes only\n"
            "  %(prog)s --name MyShow --convert-only 1 3\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--name", required=True,
                        help="Show name used as output file prefix and default directory name")
    parser.add_argument("--out", default=None,
                        help="Output directory (default: <name>)")
    parser.add_argument("--convert-only", action="store_true",
                        help="Skip download; convert existing XML files to ASS")
    parser.add_argument("episodes", nargs="*",
                        help=(
                            "Download mode: EP:VID pairs, e.g. 1:abc123 2:def456. "
                            "Convert-only mode: episode numbers, e.g. 1 2 (omit to process all XMLs)"
                        ))
    return parser.parse_args()


def parse_episode_specs(specs, convert_only):
    """
    Download mode:  '21:l4102rilv70' → {21: 'l4102rilv70'}
    Convert-only:   '21'             → {21: None}
    """
    episodes = {}
    for spec in specs:
        if ":" in spec:
            ep_str, vid = spec.split(":", 1)
            episodes[int(ep_str)] = vid
        elif convert_only:
            episodes[int(spec)] = None
        else:
            print(f"Error: '{spec}' must be EP:VID in download mode (e.g. 21:abc123vid)")
            sys.exit(1)
    return episodes


async def main():
    args = parse_args()
    out_dir = Path(args.out or args.name)
    out_dir.mkdir(parents=True, exist_ok=True)

    prefix = args.name

    if args.episodes:
        episodes = parse_episode_specs(args.episodes, args.convert_only)
    elif args.convert_only:
        # auto-discover all XMLs in the output directory
        xml_files = sorted(out_dir.glob(f"{prefix}_EP*.xml"))
        if not xml_files:
            print(f"No XML files found in {out_dir}/")
            return
        episodes = {}
        for f in xml_files:
            m = re.search(r"_EP(\d+)\.xml$", f.name)
            if m:
                episodes[int(m.group(1))] = None
    else:
        print("Error: provide EP:VID pairs to download, or use --convert-only")
        sys.exit(1)

    def do_convert(ep, xml_path):
        if not HAS_DMCONVERT:
            print(f"  EP{ep}: dmconvert not installed (pip install dmconvert)")
            return
        ass_path = out_dir / f"{prefix}_EP{ep:02d}.ass"
        try:
            convert_to_ass(xml_path, ass_path)
            print(f"  EP{ep}: saved {ass_path}")
        except Exception as e:
            print(f"  EP{ep}: ASS conversion failed: {e}")

    if args.convert_only:
        for ep in sorted(episodes):
            xml_path = out_dir / f"{prefix}_EP{ep:02d}.xml"
            print(f"\n[EP{ep}]", flush=True)
            if not xml_path.exists():
                print(f"  EP{ep}: XML not found, skipping")
                continue
            do_convert(ep, xml_path)
    else:
        async with aiohttp.ClientSession() as session:
            for ep, vid in sorted(episodes.items()):
                print(f"\n[EP{ep}]", flush=True)
                barrages = await download_episode_danmu(session, ep, vid)
                if not barrages:
                    print(f"  EP{ep}: no danmaku found, skipping")
                    continue
                before = len(barrages)
                barrages = filter_barrages(barrages)
                print(f"  EP{ep}: {before} → {len(barrages)} danmaku")
                xml_path = out_dir / f"{prefix}_EP{ep:02d}.xml"
                xml_path.write_text(to_bilibili_xml(barrages), encoding="utf-8")
                print(f"  EP{ep}: saved {xml_path}")
                do_convert(ep, xml_path)

    print("\nDone!")


if __name__ == "__main__":
    asyncio.run(main())
