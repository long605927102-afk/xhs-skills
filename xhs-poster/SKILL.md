---
name: xhs-poster
description: 小红书数据驱动发帖工具。先搜爆款数据，再根据爆款规律生成封面+6张步骤图+文案。触发词：发帖、小红书发帖、一键发帖、发小红书、小红书帖子。
---

# 小红书数据驱动发帖

先搜爆款数据，再根据数据做内容，不盲做。

## 触发器

用户说「发帖 XX」或「小红书发帖 XX」时触发。

## 完整工作流（三步）

### Step 0：研究 — 搜爆款数据（并行跑两个来源）

```bash
# 来源1：热门搜索（redfox，按关键词+时间范围）
python3 ~/.claude/skills/xiaohongshu-search/scripts/fetch_xhs_hot_articles.py \
  --keyword "<主题关键词>" --start-date <7天前>

# 来源2：低粉爆款（redfox，不限关键词，按内容类型匹配）
python3 ~/.claude/skills/xiaohongshu-lowtop/scripts/fetch_explosive_articles.py \
  --keyword "<主题关键词>" --top_n 20
```

两个命令**同时跑**，不等彼此。

### Step 1：分析 — 提取爆款规律

从搜索结果中提取：
- **什么标题在火？** 标题类型（情绪化/数字列举/疑问句）、长度、关键词
- **什么封面风格？** 查看封面图 URL，分析色彩、构图
- **什么标签在用？** 高频标签、关联搜索词
- **互动数据**：点赞/收藏/评论比例，判断是「收藏驱动」还是「评论驱动」

用这些信息决定：
- 封面标题怎么写
- 正文口吻和结构
- 用什么标签

### Step 2：出图

```bash
python3 ~/.claude/skills/xhs-poster/post.py "<主题名>" \
  --title "<根据爆款规律优化的标题>" \
  --sub "<根据爆款规律优化的副标题>"
```

脚本自动：拆 prompt → 并行生成 7 张图（siliconflow，免费）→ Pillow 叠加文字 → 收拢到 `~/Desktop/<主题名>/`

参数：
- `--title`：封面大字（默认主题名）
- `--sub`：副标题（默认「超详细教程 · 零失败」）
- `--no-overlay`：只出图不加文字

### Step 3：文案

根据爆款规律 + 主题，AI 生成文案保存到 `~/Desktop/<主题>/文案.txt`。

文案必须参考 Step 1 的数据：模仿爆款标题结构，用高互动标签，对齐收藏/评论驱动的行文节奏。

## 输出结构

```
~/Desktop/<主题>/
├── final_cover.png
├── final_01.png ~ final_06.png
└── 文案.txt
```

## 依赖

| 组件 | 来源 | 费用 |
|------|------|------|
| 图片生成 | SiliconFlow（千问模型） | 免费额度 |
| 热门搜索 | redfox（xiaohongshu-search） | 需 REDFOX_API_KEY |
| 低粉爆款 | redfox（xiaohongshu-lowtop） | 需 REDFOX_API_KEY |
| 文字叠加 | Pillow | 免费 |

## 核心原则

- **数据先行**：先看什么在火，再决定做什么
- **零交互**：不问「要不要」「好不好」，直接做完
- **并行优先**：搜索两个来源同时跑，7 张图并行跑
- **照数据做，不照感觉做**
