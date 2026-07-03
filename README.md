# 小红书 Claude Code Skills 工具集

9 个小红书内容创作 Skill，基于 RedFox API 驱动，覆盖选数据→生成→发布的完整工作流。

## 环境要求

- Claude Code CLI
- [RedFox Hub](https://redfox.hk) API Key

## 安装

```bash
# 1. 克隆到 Claude Code skills 目录
git clone https://github.com/long605927102-afk/xhs-skills.git ~/.claude/skills/xhs-skills

# 2. 或者只复制需要的 skill
cp -r xhs-skills/* ~/.claude/skills/
```

## 配置

在 `~/.claude/settings.json` 的 `env` 中添加：

```json
"REDFOX_API_KEY": "ak_你的key"
```

Key 获取地址：https://redfox.hk/settings/api-keys

## Skill 列表

| Skill | 功能 | 触发场景 |
|-------|------|---------|
| **xiaohongshu-search** | 关键词搜索热门笔记 | 找爆款、看趋势 |
| **xiaohongshu-lowtop** | 低粉爆款挖掘 | 找粉<5000 互动>500 的黑马 |
| **xiaohongshu-write** | AI 生成笔记文案 | 基于爆款数据写可发内容 |
| **xiaohongshu-cover** | 生成封面图 | 根据爆款规律出封面 |
| **xiaohongshu-rewrite** | 文案改写 | 改成小红书风格 |
| **xhs-poster** | 一键发帖 | 搜爆款→封面+步骤图+文案 |
| **xhs-auto-poster** | 全赛道自动发帖 | 多源采集→标题+标签+图片提示词 |
| **pregnancy-xhs-helper** | 孕期创作助手 | 孕期封面/选题/文案/食谱 |
| **image-gen** | AI 图片生成 | gpt-image-2 文生图/图生图 |
