#!/usr/bin/env python3
"""xhs-poster research: 搜爆款数据 → 输出结构化简报，不生成图片.
Usage: python3 research.py "主题关键词" --out ~/Desktop/课题名
"""
import subprocess, sys, os, json, argparse
from datetime import date, timedelta
from pathlib import Path

SKILLS = Path.home() / ".claude/skills"

def run(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)

def search_hot(keyword, days=7):
    """Run xiaohongshu-search, return parsed JSON."""
    start = (date.today() - timedelta(days=days)).isoformat()
    script = SKILLS / "xiaohongshu-search/scripts/fetch_xhs_hot_articles.py"
    r = run(f"python3 {script} --keyword '{keyword}' --start-date {start}")
    if r.returncode != 0:
        print(f"  hot search failed: {r.stderr[-200:]}")
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        pass
    return None

def search_lowtop(keyword, top_n=20):
    """Run xiaohongshu-lowtop, return parsed JSON."""
    script = SKILLS / "xiaohongshu-lowtop/scripts/fetch_explosive_articles.py"
    r = run(f"python3 {script} --keyword '{keyword}' --top_n {top_n} --json")
    if r.returncode != 0:
        print(f"  lowtop search failed: {r.stderr[-200:]}")
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        pass
    return None

def extract_insights(hot_data, lowtop_data, topic):
    """Extract actionable insights from both data sources."""
    insights = {
        "topic": topic,
        "hot_articles": [],
        "lowtop_articles": [],
        "related_searches": [],
        "top_tags": [],
        "title_patterns": [],
        "cover_style": "food photography",
    }

    if hot_data:
        items = hot_data.get("items", [])
        for item in items[:10]:
            insights["hot_articles"].append({
                "title": item.get("title", ""),
                "author": item.get("authorNickname", ""),
                "fans": item.get("authorFans", ""),
                "likes": item.get("likedCount", ""),
                "collects": item.get("collectedCount", ""),
                "comments": item.get("commentsCount", ""),
                "link": item.get("noteLink", ""),
                "desc": (item.get("desc", "") or "")[:200],
            })
        insights["related_searches"] = [s.get("keyword","") for s in hot_data.get("relatedSearches", [])[:10]]

    if lowtop_data:
        for a in lowtop_data.get("articles", [])[:15]:
            insights["lowtop_articles"].append({
                "title": a.get("title", ""),
                "author": a.get("userName", ""),
                "fans": a.get("fans", ""),
                "likes": a.get("useLikeCount", ""),
                "collects": a.get("collectedCount", ""),
                "comments": a.get("useCommentCount", ""),
                "interactive": a.get("interactiveCount", ""),
                "desc": (a.get("desc", "") or "")[:200],
                "analysis": a.get("analysis", ""),
            })

    # Extract hashtags from descriptions
    import re
    all_tags = set()
    for a in insights["hot_articles"] + insights["lowtop_articles"]:
        tags = re.findall(r'#(\w+)', a.get("desc", ""))
        all_tags.update(tags)
    insights["top_tags"] = sorted(all_tags)[:20]

    # Extract title patterns from all articles
    for a in insights["hot_articles"] + insights["lowtop_articles"]:
        t = a["title"]
        if any(c in t for c in "？！!"):
            insights["title_patterns"].append("情绪感叹")
        elif any(w in t for w in ["怎么","如何","什么","为什么"]):
            insights["title_patterns"].append("疑问引导")
        elif any(c.isdigit() for c in t):
            insights["title_patterns"].append("数字列举")
        elif len(t) <= 10:
            insights["title_patterns"].append("短标题")
        else:
            insights["title_patterns"].append("叙事长标题")

    return insights

def format_brief(insights, out_dir):
    """Write formatted brief to output directory."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ── 数据简报 ──
    with open(out_dir / "数据简报.md", "w") as f:
        f.write(f"# {insights['topic']} — 小红书爆款数据简报\n\n")

        if insights["hot_articles"]:
            f.write("## 热门笔记\n\n")
            f.write("| 标题 | 作者 | 粉丝 | 点赞 | 收藏 |\n")
            f.write("|------|------|------|------|------|\n")
            for a in insights["hot_articles"]:
                f.write(f"| {a['title'][:30]} | {a['author']} | {a['fans']} | {a['likes']} | {a['collects']} |\n")
            f.write("\n")

        if insights["lowtop_articles"]:
            f.write("## 低粉爆款笔记\n\n")
            f.write("| 标题 | 作者 | 粉丝 | 互动 | 爆款分析 |\n")
            f.write("|------|------|------|------|----------|\n")
            for a in insights["lowtop_articles"]:
                analysis = a.get("analysis", "")[:60]
                f.write(f"| {a['title'][:25]} | {a['author']} | {a['fans']} | {a['interactive']} | {analysis} |\n")
            f.write("\n")

        if insights["related_searches"]:
            f.write("## 关联搜索词（高流量）\n\n")
            for kw in insights["related_searches"]:
                f.write(f"- {kw}\n")
            f.write("\n")

        if insights["title_patterns"]:
            from collections import Counter
            pc = Counter(insights["title_patterns"])
            f.write("## 标题模式分析\n\n")
            for p, c in pc.most_common():
                f.write(f"- {p}: {c} 篇\n")
            f.write("\n")

        if insights["top_tags"]:
            f.write("## 高频标签\n\n")
            for t in insights["top_tags"]:
                f.write(f"`#{t}` ")
            f.write("\n")

    print(f"  ✓ {out_dir}/数据简报.md")

    # ── 图片prompt模板 ──
    with open(out_dir / "图片prompts.txt", "w") as f:
        f.write(f"# {insights['topic']} — AI 图片生成 Prompt\n\n")
        f.write("以下 prompt 可直接复制到 ChatGPT/DALL-E/Midjourney 使用\n")
        f.write("风格统一：俯拍，木质餐桌，暖色调自然光，干净极简美食摄影质感\n\n")

        f.write("## 封面（3:4 竖版）\n")
        f.write(f"俯拍视角，木质餐桌，一盘精致的{insights['topic']}成品特写，家常温馨色调，自然光，上方大面积留白给标题文字，干净极简美食摄影质感\n\n")

        for i, step in enumerate([
            f"准备{insights['topic']}的新鲜食材，摆放在木质案板上",
            f"食材处理中，手拿刀切菜，案板上有切好的食材",
            f"食材入锅烹饪，锅中有热气，手拿锅铲操作",
            f"调制酱汁或调味料，碗中混合调料，手拿勺子搅拌",
            f"烹饪接近完成，锅中食材呈现诱人色泽，热气升腾",
            f"成品装盘摆盘，筷子在侧，完成品特写",
        ], 1):
            f.write(f"## 步骤{i}（3:4 竖版）\n")
            f.write(f"俯拍视角，木质餐桌，{step}，手入镜操作中，家常温馨色调，自然光，干净极简美食摄影质感\n\n")

    print(f"  ✓ {out_dir}/图片prompts.txt")

    # ── 文案模板 ──
    with open(out_dir / "文案模板.txt", "w") as f:
        f.write(f"# {insights['topic']} — 小红书文案\n\n")
        f.write("【标题】（根据爆款标题模式优化，留空待填）\n")
        f.write("\n")
        f.write("【正文】\n")
        f.write(f"今天做了{insights['topic']}，太香了！\n\n")
        f.write("（这里写制作过程和个人感受）\n\n")
        f.write("💡 小tips：\n")
        f.write("- \n")
        f.write("- \n\n")
        f.write("【标签】\n")
        if insights["top_tags"]:
            f.write(" ".join([f"#{t}" for t in insights["top_tags"][:10]]))
        f.write("\n")

    print(f"  ✓ {out_dir}/文案模板.txt")

def main():
    parser = argparse.ArgumentParser(description="小红书爆款研究 → 输出简报+prompt+文案模板")
    parser.add_argument("topic", help="主题关键词，如「红烧排骨」「孕期早餐」")
    parser.add_argument("--out", help="输出目录（默认 ~/Desktop/<主题>_研究/）")
    args = parser.parse_args()

    topic = args.topic.strip()
    out_dir = args.out or str(Path.home() / "Desktop" / f"{topic}_研究")

    print(f"\n{'='*50}")
    print(f"  小红书爆款研究: {topic}")
    print(f"  输出: {out_dir}")
    print(f"{'='*50}\n")

    print("[1/2] 搜索爆款数据（并行）...")
    hot = search_hot(topic)
    lowtop = search_lowtop(topic)
    hot_count = len(hot.get("items", [])) if hot else 0
    low_count = len(lowtop.get("articles", []) or lowtop.get("items", [])) if lowtop else 0
    print(f"  热门: {hot_count} 条  低粉: {low_count} 条")

    print("\n[2/2] 生成简报...")
    insights = extract_insights(hot, lowtop, topic)
    format_brief(insights, out_dir)

    print(f"\n{'='*50}")
    print(f"  完成！下一步：")
    print(f"  1. 查看 {out_dir}/数据简报.md  了解爆款规律")
    print(f"  2. 完善 {out_dir}/文案模板.txt 的标题和正文")
    print(f"  3. 把 {out_dir}/图片prompts.txt 发给 ChatGPT 生图")
    print(f"{'='*50}\n")

if __name__ == "__main__":
    main()
