# tencent-danmu-ass — 开发指南

## 项目结构

```
danmaku.py          主脚本（下载 + 过滤 + 转换）
requirements.txt    依赖
README.md           用户文档
AGENTS.md           本文件（开发文档）
CLAUDE.md           @AGENTS.md
```

## 快速运行

```bash
pip install -r requirements.txt

# 下载并转换
python danmaku.py --name "剑来第二季" 21:l4102rilv70 22:q4102t8vcjh

# 仅转换已有 XML（调参后重新生成 ASS）
python danmaku.py --name "剑来第二季" --out danmu_jianlaijs2 --convert-only
```

---

## 腾讯视频弹幕 API

```
GET https://dm.video.qq.com/barrage/segment/{vid}/t/v1/{start_ms}/{end_ms}
```

- `vid`：集的唯一 ID，从播放页 URL 提取（见 README）
- 时间单位：毫秒，每段 30000ms（30 秒）
- 无需 Cookie / Token，只需 `Referer: https://v.qq.com/`
- 返回 JSON：`{"barrage_list": [{...}, ...]}`

每条弹幕字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | str | 弹幕唯一 ID |
| `time_offset` | str | 出现时间（毫秒，字符串，需 int 转换） |
| `content` | str | 弹幕文本 |
| `create_time` | int | 发布时间戳（秒） |
| `content_style` | str | 样式 JSON（颜色等，目前未使用） |

终止条件：连续 5 个空 segment 视为视频结束，上限 1 小时。

---

## 代码结构

### 下载层

- `fetch_segment(session, vid, start, end)` — 获取单个 30s 片段
- `download_episode_danmu(session, ep, vid)` — 循环拉取所有片段

### 过滤层

- `_assign_lanes(items, get_time_ms, ...)` — 核心算法：车道式过滤，给每条弹幕分配一个"车道"，超出容量的丢弃。灵感来自 [tiansh/us-danmaku](https://github.com/tiansh/us-danmaku)
- `filter_barrages(barrages)` — 对原始 barrage dict 列表应用车道过滤（下载阶段预过滤，减少 XML 体积）
- `_lane_filter(dialogue_lines)` — 对 ASS Dialogue 行应用车道过滤（转换阶段精确过滤）

两次过滤的原因：`filter_barrages` 在 XML 写入前运行，减少 dmconvert 处理量；`_lane_filter` 在 ASS 生成后运行，基于精确的时间戳再次过滤。

关键参数（在 `_assign_lanes` 默认值里调整）：
- `max_rows=20`：任意时刻最多同屏条数
- `scroll_duration_ms=12000`：每条弹幕在屏时长（需与 dmconvert 生成的实际时长一致）
- `max_delay_ms=2000`：等待超过此值则丢弃

### 转换层

`convert_to_ass(xml_path, ass_path)` 流程：

1. 调用 `dmconvert` 生成标准 ASS（4K, 全屏）
2. `_lane_filter` 过滤 Dialogue 行
3. 对每行：随机化 Y 坐标到 `[display_height/2, display_height - font_size/2]`，随机分配颜色
4. Style 行：将 `Outline` 字段改为 `2.0` 加边框

关键参数（在 `convert_to_ass` 里调整）：
- `display_height=700`：弹幕区域高度（px，针对 2160p 屏）
- `font_size=54`：字号（px，2160p）
- `colors`：随机颜色池（ASS `&HBBGGRR` 格式）

### XML 格式

输出 Bilibili 弹幕 XML，兼容 dmconvert、mpv-danmaku、弹弹play 等：

```xml
<d p="时间秒,1,25,16777215,时间戳,0,用户hash,0">弹幕内容</d>
```

---

## 已知局限

- `content_style` 字段（原始颜色）未解析，统一随机分配颜色
- 下载串行，多集时较慢（可改为 `asyncio.gather` 并发，但需注意服务端限速）
- `display_height` 和字号针对 4K（2160p）硬编码，非 4K 需手动调整
