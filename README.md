# tencent-danmu-ass

Download danmaku (bullet comments) from Tencent Video and convert them to ASS subtitle files, optimized for 4K displays with PotPlayer.

## Features

- Downloads danmaku from any Tencent Video episode via its VID
- Converts to ASS with lane-based density control (no more wall-to-wall text)
- Confines danmaku to the top portion of the screen (configurable)
- Randomizes Y position and color per line for a natural look
- Adds font outline for readability on any background

## Installation

```bash
pip install aiohttp dmconvert
```

## How to get the VID

Every Tencent Video episode has a unique VID in its URL. Open the episode page in a browser and look at the address bar:

```
https://v.qq.com/x/cover/mzc00200p5310i3/q4102t8vcjh.html
                                           ^^^^^^^^^^^
                                              VID
```

The VID is the last path segment before `.html`. Copy it for each episode you want to download.

If the URL looks different (e.g. a redirect or mobile URL), the VID is always the 11-character alphanumeric string that identifies the specific episode — not the longer `cover` ID before it.

## Usage

### Download and convert

```bash
python danmaku.py --name "ShowName" 1:VID1 2:VID2 3:VID3
```

This downloads danmaku for each episode, saves `ShowName/ShowName_EP01.xml` and `ShowName/ShowName_EP01.ass`, and so on.

### Convert existing XML files

If you already have the XML files and only want to re-generate the ASS (e.g. after tuning parameters):

```bash
# all episodes in the output directory
python danmaku.py --name "ShowName" --convert-only

# specific episodes only
python danmaku.py --name "ShowName" --convert-only 1 3
```

### Custom output directory

```bash
python danmaku.py --name "ShowName" --out /path/to/output 1:VID1 2:VID2
```

## PotPlayer setup

Load the `.ass` file as a secondary subtitle in PotPlayer. Two settings are required for the ASS positioning to work correctly:

1. **F5 → Subtitle → ASS/SSA Subtitle Style** → set to **"Use styles contained in subtitle"**
2. **F5 → Subtitle → Language/Sync/Other → Secondary subtitle position** → set to **0%**

Without these, PotPlayer ignores the `\move` coordinates and stacks all danmaku at the bottom.

## Parameters (edit in source)

| Variable | Location | Default | Effect |
|---|---|---|---|
| `display_height` | `convert_to_ass()` | `700` | Danmaku confined to top N px of 2160p screen |
| `font_size` | `convert_to_ass()` | `54` | Font size in pixels at 2160p |
| `max_rows` | `_assign_lanes()` | `20` | Max concurrent danmaku on screen |
| `scroll_duration_ms` | `_assign_lanes()` | `12000` | How long each danmaku scrolls (ms) |
| `max_delay_ms` | `_assign_lanes()` | `2000` | Drop danmaku that can't be placed within this delay |

## Acknowledgements

- Lane-based collision avoidance inspired by [tiansh/us-danmaku](https://github.com/tiansh/us-danmaku) (MPL 2.0 / CC BY-SA 4.0)
- XML→ASS conversion via [DanmakuConvert](https://github.com/timerring/DanmakuConvert)
