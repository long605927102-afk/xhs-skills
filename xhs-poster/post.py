#!/usr/bin/env python3
"""xhs-poster: 小红书一键发帖 — 生成封面+6张步骤图+文字叠加.
Usage: python3 post.py "菜名或主题" [--title "标题"] [--sub "副标题"]
       python3 post.py "红烧排骨" --title "家常红烧排骨" --sub "软烂入味零失败"
"""
import subprocess, sys, os, time, argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

DESK = Path.home() / "Desktop"
IMAGEGEN = Path.home() / ".claude/skills/image-gen/assets/imagegen.py"

# Overlay config
FONT = "/System/Library/Fonts/PingFang.ttc"
ORANGE = (255, 140, 0)
WHITE = (255, 255, 255)

def run(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)

def gen_image(prefix, prompt):
    """Call imagegen.py, return (prefix, success)."""
    cmd = f"python3 {IMAGEGEN} \"{prompt}\" --size 1024x1536 --format png -o {DESK} --prefix {prefix} --provider siliconflow"
    r = run(cmd)
    ok = r.returncode == 0
    if not ok:
        print(f"  FAIL {prefix}: {r.stderr[-200:]}")
    else:
        print(f"  DONE {prefix}.png")
    return prefix, ok

def build_prompts(topic, title):
    """Generate 7 prompts from topic. Returns [(prefix, prompt), ...]."""
    return [
        ("tmp_cover", f"俯拍视角，木质餐桌，一盘精致的{title}成品特写，家常温馨色调，自然光，上方大面积留白，干净极简美食摄影质感，中式家常菜"),
        ("tmp_step01", f"俯拍视角，木质餐桌，准备制作{title}的食材，新鲜食材摆放在案板上，手入镜整理食材中，家常温馨色调，自然光，干净极简美食摄影质感"),
        ("tmp_step02", f"俯拍视角，木质餐桌，处理食材，手拿着刀切菜或处理配料，案板上有切好的食材，手入镜操作中，家常温馨色调，自然光，干净极简美食摄影质感"),
        ("tmp_step03", f"俯拍视角，木质餐桌，食材入锅烹饪，锅中有食材正在加热，手拿着锅铲或筷子在操作，手入镜操作中，家常温馨色调，自然光，干净极简美食摄影质感"),
        ("tmp_step04", f"俯拍视角，木质餐桌，调制酱汁或调味，小碗中正在混合调料，手拿着勺子搅拌，旁边有调料瓶，手入镜操作中，家常温馨色调，自然光，干净极简美食摄影质感"),
        ("tmp_step05", f"俯拍视角，木质餐桌，{title}烹饪接近完成，锅中食材呈现诱人色泽，热气微微升腾，手入镜操作中，家常温馨色调，自然光，干净极简美食摄影质感"),
        ("tmp_step06", f"俯拍视角，木质餐桌，{title}成品装盘，手将做好的菜品盛入盘中摆盘，筷子在旁边，家常温馨色调，自然光，干净极简美食摄影质感"),
    ]

def apply_overlays(topic, title, subtitle, steps):
    """Add text overlays to all images using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    # Cover: orange card + title + subtitle
    cover_path = DESK / "tmp_cover.png"
    if not cover_path.exists():
        print("  WARN: tmp_cover.png missing, skipping overlays")
        return False
    cover = Image.open(cover_path).convert("RGBA")
    d = ImageDraw.Draw(cover)
    card_h = 360
    d.rounded_rectangle([(40, 80), (cover.width - 40, 80 + card_h)], radius=30, fill=(255, 140, 0, 220))
    try:
        tf = ImageFont.truetype(FONT, 110)
        sf = ImageFont.truetype(FONT, 64)
    except Exception:
        tf = ImageFont.load_default()
        sf = ImageFont.load_default()
    bbox = d.textbbox((0, 0), title, font=tf)
    tw = bbox[2] - bbox[0]
    d.text(((cover.width - tw)//2, 95), title, font=tf, fill=WHITE)
    bbox2 = d.textbbox((0, 0), subtitle, font=sf)
    sw = bbox2[2] - bbox2[0]
    d.text(((cover.width - sw)//2, 205), subtitle, font=sf, fill=WHITE)
    cover.save(str(DESK / "final_cover.png"))
    print("  overlay: cover done")

    # Steps: orange circle number + bottom caption bar
    for i, step_text in enumerate(steps, 1):
        path = DESK / f"tmp_step0{i}.png"
        if not path.exists():
            print(f"  WARN: {path.name} missing, skip")
            continue
        img = Image.open(path).convert("RGBA")
        d = ImageDraw.Draw(img)
        try:
            cf = ImageFont.truetype(FONT, 80)
            sf2 = ImageFont.truetype(FONT, 36)
        except Exception:
            cf = ImageFont.load_default()
            sf2 = ImageFont.load_default()
        cx, cy, r = 80, 80, 50
        d.ellipse([(cx-r, cy-r), (cx+r, cy+r)], fill=ORANGE)
        b = d.textbbox((0, 0), str(i), font=cf)
        d.text((cx - (b[2]-b[0])//2, cy - (b[3]-b[1])//2 - 8), str(i), font=cf, fill=WHITE)
        bar_h = 120
        y0 = img.height - bar_h
        d.rectangle([(0, y0+4), (img.width, img.height)], fill=(0, 0, 0, 60))
        d.rectangle([(0, y0), (img.width, img.height)], fill=(0, 0, 0, 160))
        b2 = d.textbbox((0, 0), step_text, font=sf2)
        sw2 = b2[2] - b2[0]
        d.text(((img.width - sw2)//2, y0 + (bar_h - (b2[3]-b2[1]))//2 - 5), step_text, font=sf2, fill=WHITE)
        img.save(str(DESK / f"final_{i:02d}.png"))
        print(f"  overlay: step {i} done")
    return True

def main():
    parser = argparse.ArgumentParser(description="小红书一键发帖工具")
    parser.add_argument("topic", help="菜名或主题，如「红烧排骨」")
    parser.add_argument("--title", help="封面大标题（默认用主题名）")
    parser.add_argument("--sub", help="封面副标题")
    parser.add_argument("--no-overlay", action="store_true", help="只生成图片，不叠加文字")
    args = parser.parse_args()

    topic = args.topic.strip()
    title = args.title or topic
    subtitle = args.sub or "超详细教程 · 零失败"
    out_dir = DESK / topic
    out_dir.mkdir(parents=True, exist_ok=True)

    # ── Generate prompts & images ──
    prompts = build_prompts(topic, title)
    steps_text = [p[1] for p in prompts[1:]]  # raw prompts, overridden for overlay

    print(f"\n{'='*50}")
    print(f"  小红书发帖: {title}")
    print(f"  输出目录: {out_dir}")
    print(f"{'='*50}\n")
    print(f"[1/3] Generating 7 images (parallel)...")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=7) as ex:
        futures = {ex.submit(gen_image, p, t): p for p, t in prompts}
        results = []
        for f in as_completed(futures):
            results.append(f.result())
    ok = sum(1 for _, s in results if s)
    print(f"  {ok}/7 images generated in {time.time()-t0:.0f}s")

    if ok < 7:
        print(f"  WARN: {7-ok} images failed, proceeding with what we have")

    # ── Overlays ──
    if not args.no_overlay and ok >= 1:
        print(f"\n[2/3] Applying text overlays...")
        # Build step descriptions (generic, user should customize in copy)
        step_texts = [
            f"准备{title}所需食材",
            f"处理食材，切好备用",
            f"食材入锅开始烹饪",
            f"调制酱汁或调味料",
            f"继续烹饪至入味",
            f"成品装盘，大功告成",
        ]
        apply_overlays(topic, title, subtitle, step_texts)

    # ── Cleanup ──
    print(f"\n[3/3] Organizing files...")
    for f in DESK.glob("final_*.png"):
        f.rename(out_dir / f.name)
    for f in DESK.glob("tmp_cover*.png"):
        f.unlink()
    for f in DESK.glob("tmp_step*.png"):
        f.unlink()
    overlay_script = DESK / "_overlay.py"
    if overlay_script.exists():
        overlay_script.unlink()

    finals = sorted(out_dir.glob("final_*.png"))
    print(f"\n  ✓ {len(finals)} images ready in {out_dir}/")
    for f in finals:
        kb = f.stat().st_size / 1024
        print(f"    {f.name} ({kb:.0f}KB)")
    print(f"\n  下一步: AI 生成文案 → {out_dir}/文案.txt")

if __name__ == "__main__":
    main()
