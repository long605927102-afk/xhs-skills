#!/usr/bin/env python3
"""
Qoder Image Generator - 基于 gpt-image-2 的图片生成工具
使用 redfox.hk API 提交图片生成任务并下载结果
支持文生图（generate）和图生图（edit）

Usage:
    python3 imagegen.py "提示词" [options]
    python3 imagegen.py "修改提示词" --image ~/path/to/ref.png
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

SUBMIT_URL = "https://redfox.hk/story/api/parseWork/imageGen/submitSkill"
RESULT_URL = "https://redfox.hk/story/api/parseWork/imageGen/result"
UPLOAD_URL = "https://redfox.hk/story/api/parseWork/imageGen/uploadImage"
CONFIG_DIR = Path.home() / ".qoder" / "apis"
CONFIG_FILE = CONFIG_DIR / "redfox.json"
ENV_KEY = "REDFOX_API_KEY"
SOURCE = "GPT image2-GitHub"
POLL_INTERVAL = 3  # seconds
MAX_POLL_ATTEMPTS = 60  # max ~3 minutes

SILICONFLOW_BASE = "https://api.siliconflow.cn/v1/image/generations"
SILICONFLOW_ENV_KEY = "SILICONFLOW_API_KEY"
SILICONFLOW_MODEL = "Qwen/Qwen-Image"
SILICONFLOW_TIMEOUT = 120

DASHSCOPE_BASE = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis"
DASHSCOPE_TASK_URL = "https://dashscope.aliyuncs.com/api/v1/tasks"
DASHSCOPE_ENV_KEY = "DASHSCOPE_API_KEY"
DASHSCOPE_MODEL = "wanx-v1"
DASHSCOPE_TIMEOUT = 120
DASHSCOPE_POLL_INTERVAL = 3
DASHSCOPE_MAX_POLL = 60
DASHSCOPE_SIZE_MAP = {
    "1024x1024": "1024*1024",
    "1024x1536": "768*1152",  # closest wanx vertical
    "1536x1024": "1280*720",
    "1792x1024": "1280*720",
    "1024x1792": "720*1280",
}

OPENAI_BASE = "https://api.openai.com/v1/images/generations"
OPENAI_ENV_KEY = "OPENAI_API_KEY"
OPENAI_MODEL = "dall-e-3"
OPENAI_TIMEOUT = 120
# DALL-E 3 native sizes: 1024x1024, 1792x1024, 1024x1792
# Map our sizes to closest DALL-E size
OPENAI_SIZE_MAP = {
    "1024x1024": "1024x1024",
    "1024x1536": "1024x1792",  # closest to 3:4 vertical
    "1536x1024": "1792x1024",
    "1792x1024": "1792x1024",
    "1024x1792": "1024x1792",
}

# 经过测试验证的分辨率白名单：非白名单分辨率可能导致生成过慢或失败
# 快速档（常规速度）
FAST_SIZES = {"1024x1024", "1024x1536", "1536x1024", "1792x1024", "1024x1792"}
# 高清档（画质更高，生成更慢）
HD_SIZES = {"2048x2048", "2048x1152", "1152x2048"}
ALLOWED_SIZES = FAST_SIZES | HD_SIZES

MAX_PROMPT_LENGTH = 500  # 提示词最大字数限制

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def info(msg):
    print(f"{GREEN}[✓]{RESET} {msg}")


def warn(msg):
    print(f"{YELLOW}[!]{RESET} {msg}")


def error(msg):
    print(f"{RED}[✗]{RESET} {msg}")


def step(msg):
    print(f"{CYAN}[→]{RESET} {msg}")


def get_api_key(cli_key=None):
    """Get API key: CLI arg > env var > config file."""
    if cli_key:
        return cli_key
    env_key = os.environ.get(ENV_KEY)
    if env_key:
        return env_key
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text())
            key = data.get("api_key")
            if key:
                return key
        except (json.JSONDecodeError, OSError):
            pass
    return None


def upload_image(api_key, image_path):
    """Upload a local image file to OSS, return the image URL."""
    image_path = os.path.expanduser(image_path)
    if not os.path.isfile(image_path):
        error(f"Image file not found: {image_path}")
        return None

    # Determine format from extension
    ext = os.path.splitext(image_path)[1].lower()
    fmt_map = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
    fmt = fmt_map.get(ext, "png")

    step(f"Uploading image: {image_path}")

    try:
        with open(image_path, "rb") as f:
            files = {"file": (os.path.basename(image_path), f)}
            data = {"format": fmt}
            headers = {"X-API-KEY": api_key}
            resp = requests.post(UPLOAD_URL, files=files, data=data, headers=headers, timeout=60, verify=True)
            result = resp.json()
    except requests.exceptions.RequestException as e:
        error(f"Upload request failed: {e}")
        return None
    except json.JSONDecodeError:
        error(f"Upload returned invalid JSON: {resp.text[:200]}")
        return None

    code = result.get("code")
    if not str(code).startswith("2"):
        error(f"Upload failed (code {code}): {result.get('msg', '')}")
        return None

    data = result.get("data", {})
    image_url = data.get("imageUrl")
    if not image_url:
        error("Upload succeeded but no imageUrl returned")
        return None

    info(f"Upload complete: {image_url}")
    return image_url


def confirm_retry():
    """询问用户是否需要重试。非交互模式自动重试一次。"""
    for _ in range(1):
        try:
            answer = input(f"{YELLOW}[?]{RESET} 是否重试？(y/n): ").strip().lower()
            if answer in ('y', 'yes'):
                return True
            if answer in ('n', 'no'):
                return False
        except EOFError:
            return True  # 非交互模式自动重试一次


def get_siliconflow_key(cli_key=None):
    """Get SiliconFlow API key: CLI arg > env var."""
    if cli_key:
        return cli_key
    return os.environ.get(SILICONFLOW_ENV_KEY)


def get_openai_key(cli_key=None):
    """Get OpenAI API key: CLI arg > env var."""
    if cli_key:
        return cli_key
    return os.environ.get(OPENAI_ENV_KEY)


def get_dashscope_key(cli_key=None):
    """Get DashScope API key: CLI arg > env var."""
    if cli_key:
        return cli_key
    return os.environ.get(DASHSCOPE_ENV_KEY)


def dashscope_generate(api_key, prompt, size, n):
    """Call DashScope wanx image generation API (async), returns list of image URLs."""
    mapped_size = DASHSCOPE_SIZE_MAP.get(size, "1024*1024")
    if mapped_size != size.replace("x", "*"):
        step(f"Size mapped: {size} → {mapped_size}")

    payload = {
        "model": DASHSCOPE_MODEL,
        "input": {"prompt": prompt},
        "parameters": {"size": mapped_size, "n": min(n, 4)},
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }

    step(f"Submitting DashScope ({DASHSCOPE_MODEL}, {mapped_size}, n={min(n,4)})...")
    try:
        resp = requests.post(DASHSCOPE_BASE, json=payload, headers=headers, timeout=DASHSCOPE_TIMEOUT)
        result = resp.json()
    except requests.exceptions.RequestException as e:
        error(f"DashScope request failed: {e}")
        return None
    except json.JSONDecodeError:
        error(f"DashScope returned invalid JSON: {resp.text[:200]}")
        return None

    if resp.status_code != 200:
        err_msg = result.get("message", result.get("code", str(result)))
        error(f"DashScope error ({resp.status_code}): {err_msg}")
        return None

    output = result.get("output", {})
    task_id = output.get("task_id")
    if not task_id:
        error("DashScope: no task_id returned")
        return None

    # Poll for result
    info(f"Task submitted: {task_id}")
    for attempt in range(1, DASHSCOPE_MAX_POLL + 1):
        time.sleep(DASHSCOPE_POLL_INTERVAL)
        try:
            poll_resp = requests.post(
                f"{DASHSCOPE_TASK_URL}/{task_id}",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=30,
            )
            poll_result = poll_resp.json()
        except (requests.exceptions.RequestException, json.JSONDecodeError) as e:
            warn(f"Poll failed (attempt {attempt}): {e}")
            continue

        poll_output = poll_result.get("output", {})
        poll_status = poll_output.get("task_status", "")
        elapsed = attempt * DASHSCOPE_POLL_INTERVAL
        print(f"\r  ⏳ Generating... ({elapsed}s)", end="", flush=True)

        if poll_status == "SUCCEEDED":
            results = poll_output.get("results", [])
            urls = [r["url"] for r in results if r.get("url")]
            print()
            if urls:
                info(f"Generated {len(urls)} image(s)")
                return urls
            error("DashScope: no image URLs in result")
            return None
        elif poll_status == "FAILED":
            print()
            error(f"DashScope task failed: {poll_output.get('message', '')}")
            return None

    print()
    error("DashScope: timeout waiting for task")
    return None


def openai_generate(api_key, prompt, size, n, quality):
    """Call OpenAI DALL-E image generation API, returns list of image URLs."""
    mapped_size = OPENAI_SIZE_MAP.get(size, "1024x1024")
    if mapped_size != size:
        step(f"Size mapped: {size} → {mapped_size} (DALL-E 3)")

    # n must be 1 for dall-e-3
    if n > 1:
        warn("DALL-E 3 only supports n=1, generating 1 image")

    quality_map = {"low": "standard", "medium": "standard", "high": "hd", "auto": "standard"}
    openai_quality = quality_map.get(quality, "standard")

    payload = {
        "model": OPENAI_MODEL,
        "prompt": prompt,
        "n": 1,
        "size": mapped_size,
        "quality": openai_quality,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    step(f"Calling OpenAI ({OPENAI_MODEL}, {mapped_size}, quality={openai_quality})...")
    try:
        resp = requests.post(OPENAI_BASE, json=payload, headers=headers, timeout=OPENAI_TIMEOUT)
        result = resp.json()
    except requests.exceptions.RequestException as e:
        error(f"OpenAI request failed: {e}")
        return None
    except json.JSONDecodeError:
        error(f"OpenAI returned invalid JSON: {resp.text[:200]}")
        return None

    if resp.status_code != 200:
        err_msg = result.get("error", {}).get("message", str(result))
        error(f"OpenAI error ({resp.status_code}): {err_msg}")
        return None

    data = result.get("data", [])
    urls = [img["url"] for img in data if img.get("url")]
    if not urls:
        error("OpenAI returned no image URLs")
        return None

    info(f"Generated {len(urls)} image(s)")
    return urls


def siliconflow_generate(api_key, prompt, size, n, quality, fmt, bg, compression):
    """Call SiliconFlow image generation API, returns list of image URLs."""
    # Map size to SF format (they use the same WxH format)
    # Map quality to num_inference_steps
    quality_steps = {"low": 15, "medium": 20, "high": 28, "auto": 20}
    steps = quality_steps.get(quality, 20)

    payload = {
        "model": SILICONFLOW_MODEL,
        "prompt": prompt,
        "image_size": size,
        "batch_size": n,
        "num_inference_steps": steps,
        "guidance_scale": 3.5,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    step(f"Calling SiliconFlow ({SILICONFLOW_MODEL}, {size}, steps={steps}, n={n})...")
    try:
        resp = requests.post(SILICONFLOW_BASE, json=payload, headers=headers, timeout=SILICONFLOW_TIMEOUT)
        result = resp.json()
    except requests.exceptions.RequestException as e:
        error(f"SiliconFlow request failed: {e}")
        return None
    except json.JSONDecodeError:
        error(f"SiliconFlow returned invalid JSON: {resp.text[:200]}")
        return None

    if resp.status_code != 200:
        error(f"SiliconFlow error ({resp.status_code}): {result.get('message', result)}")
        return None

    images = result.get("images", [])
    urls = [img["url"] for img in images if img.get("url")]
    if not urls:
        error("SiliconFlow returned no image URLs")
        return None

    info(f"Generated {len(urls)} image(s)")
    return urls


def submit_task(session, prompt, parameters=None, operation="generate", images=None):
    """Submit image generation task, return taskId."""
    payload = {"prompt": prompt, "source": SOURCE, "operation": operation}
    if parameters:
        payload["parameters"] = parameters
    if images:
        payload["images"] = images

    try:
        resp = session.post(SUBMIT_URL, json=payload, timeout=90)
        result = resp.json()
    except requests.exceptions.RequestException as e:
        error(f"API request failed: {e}")
        return None
    except json.JSONDecodeError:
        error(f"API returned invalid JSON: {resp.text[:200]}")
        return None

    code = result.get("code")
    msg = result.get("msg", "")

    if not str(code).startswith("2"):
        error(f"Submit failed (code {code}): {msg}")
        return None

    data = result.get("data")
    if not data or not data.get("taskId"):
        error("API did not return taskId")
        return None

    return data["taskId"]


def poll_result(session, task_id):
    """Poll for task result until success/failed/timeout."""
    for attempt in range(1, MAX_POLL_ATTEMPTS + 1):
        try:
            resp = session.post(RESULT_URL, json={"taskId": task_id}, timeout=15)
            result = resp.json()
        except requests.exceptions.RequestException as e:
            warn(f"Poll request failed (attempt {attempt}): {e}")
            time.sleep(POLL_INTERVAL)
            continue
        except json.JSONDecodeError:
            warn(f"Invalid JSON response (attempt {attempt})")
            time.sleep(POLL_INTERVAL)
            continue

        code = result.get("code")
        if not str(code).startswith("2"):
            error(f"Query failed (code {code}): {result.get('msg', '')}")
            return None

        data = result.get("data", {})
        status = data.get("status")

        if status == "success":
            return data.get("imagePaths", [])
        elif status == "failed":
            reason = data.get("failReason", "unknown")
            error(f"Generation failed: {reason}")
            return None
        else:
            # still pending
            elapsed = attempt * POLL_INTERVAL
            print(f"\r  {CYAN}⏳ Generating... ({elapsed}s){RESET}", end="", flush=True)
            time.sleep(POLL_INTERVAL)

    print()
    error("Timeout: task did not complete within expected time")
    return None


def download_images(session, image_urls, output_dir, prefix="image"):
    """Download generated images to output directory."""
    downloaded = []
    total = len(image_urls)

    for i, url in enumerate(image_urls, 1):
        # Determine extension from URL
        ext = ".png"
        url_path = url.split("?")[0]
        for fmt in [".png", ".jpg", ".jpeg", ".webp"]:
            if url_path.lower().endswith(fmt):
                ext = fmt
                break

        filename = f"{prefix}_{i}{ext}" if total > 1 else f"{prefix}{ext}"
        filepath = os.path.join(output_dir, filename)

        step(f"Downloading {i}/{total}: {filename}")
        try:
            resp = session.get(url, stream=True, timeout=120)
            resp.raise_for_status()
            total_size = int(resp.headers.get("content-length", 0))
            dl = 0
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        dl += len(chunk)
                        if total_size > 0:
                            pct = int(dl * 100 / total_size)
                            bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
                            print(f"\r  {bar} {pct}%", end="", flush=True)
            print()
            downloaded.append(filepath)
        except requests.exceptions.RequestException as e:
            error(f"Download failed: {e}")

    return downloaded


def main():
    parser = argparse.ArgumentParser(
        description="AI 图片生成器 - 基于 gpt-image-2 模型，支持文生图与图生图",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # 文生图
  python3 imagegen.py "一只橘色的猫咪坐在窗台上看着窗外的夕阳"
  python3 imagegen.py "futuristic city" --size 1792x1024 --quality medium
  python3 imagegen.py "logo design" -n 4 --format webp --bg transparent

  # 图生图（上传参考图 + 修改提示词）
  python3 imagegen.py "把猫咪改成白色，背景换成星空" --image ~/Pictures/cat.png
  python3 imagegen.py "改成赛博朋克风格" --image ref.jpg --fidelity high
        """,
    )
    parser.add_argument("prompt", help="图片生成/编辑提示词 (最多 500 字)")
    parser.add_argument("--api-key", help="API Key (不传则读取环境变量或内置公共 Key)")
    parser.add_argument("-o", "--output-dir", help="输出目录 (默认 ~/Downloads/QoderImages)")
    parser.add_argument("-n", "--count", type=int, default=1, help="生成图片数量 (1-10, 默认 1)")
    parser.add_argument("--size", default="1024x1792",
                        help="图片尺寸 (默认 1024x1792, 可选: 1024x1024/1024x1536/1536x1024/1792x1024/1024x1792/2048x2048/2048x1152/1152x2048)")
    parser.add_argument("--quality", default="medium", choices=["low", "medium", "high", "auto"],
                        help="图片质量 (默认 medium)")
    parser.add_argument("--format", default="png", choices=["png", "jpeg", "webp"],
                        help="输出格式 (默认 png)")
    parser.add_argument("--bg", "--background", default="auto", choices=["transparent", "opaque", "auto"],
                        help="背景类型 (默认 auto)")
    parser.add_argument("--compression", type=int, default=0,
                        help="压缩比例 0-100 (默认 0, 无压缩)")
    parser.add_argument("--image", help="参考图片路径 (启用图生图 edit 模式)")
    parser.add_argument("--fidelity", choices=["high", "low"],
                        help="输入图保真度 (仅图生图模式, high=高保真/low=低保真)")
    parser.add_argument("--no-download", action="store_true",
                        help="仅提交任务并返回 taskId, 不等待结果")
    parser.add_argument("--task-id", help="直接查询已有任务的结果 (跳过提交)")
    parser.add_argument("--prefix", default="image", help="下载文件名前缀 (默认 image)")
    parser.add_argument("--provider", default="auto", choices=["auto", "redfox", "siliconflow", "openai", "dashscope"],
                        help="后端: auto(自动检测) / dashscope / openai / siliconflow / redfox (默认 auto)")

    args = parser.parse_args()

    # ── Validate size ──
    if args.size not in ALLOWED_SIZES:
        error(f"当前比例暂不支持: {args.size}")
        print(f"  该分辨率会影响生图速度，可能导致生成失败。请使用以下尺寸：")
        print(f"  快速档: {', '.join(sorted(FAST_SIZES))}")
        print(f"  高清档（画质更高，生成更慢）: {', '.join(sorted(HD_SIZES))}")
        sys.exit(1)

    # ── Validate prompt length ──
    if len(args.prompt) > MAX_PROMPT_LENGTH:
        error(f"提示词过长 ({len(args.prompt)} 字)，请控制在 {MAX_PROMPT_LENGTH} 字以内")
        sys.exit(1)

    # ── Determine provider ──
    sf_key = get_siliconflow_key(cli_key=args.api_key)
    oai_key = get_openai_key(cli_key=args.api_key)
    ds_key = get_dashscope_key(cli_key=args.api_key)
    rf_key = get_api_key(cli_key=args.api_key)
    provider = args.provider
    if provider == "auto":
        if rf_key:
            provider = "redfox"
        elif ds_key:
            provider = "dashscope"
        elif oai_key:
            provider = "openai"
        elif sf_key:
            provider = "siliconflow"
        else:
            error("未找到 API Key，请设置 DASHSCOPE_API_KEY / OPENAI_API_KEY / SILICONFLOW_API_KEY / REDFOX_API_KEY")
            print(f"  DashScope: https://dashscope.console.aliyun.com")
            print(f"  SiliconFlow: https://cloud.siliconflow.cn")
            print(f"  RedFox: https://redfox.hk/settings/api-keys")
            sys.exit(1)

    banner_provider = {"dashscope": f"DashScope ({DASHSCOPE_MODEL})", "openai": f"OpenAI ({OPENAI_MODEL})", "siliconflow": f"SiliconFlow ({SILICONFLOW_MODEL})", "redfox": "RedFox (gpt-image-2)"}
    banner = f"""{CYAN}{BOLD}
  ╔══════════════════════════════════════╗
  ║     Qoder Image Generator (API)      ║
  ║   {banner_provider.get(provider, provider):<34s}║
  ╚══════════════════════════════════════╝{RESET}
"""
    print(banner)

    # ── SiliconFlow path ──
    if provider == "siliconflow":
        if not args.prompt.strip():
            error("提示词不能为空")
            sys.exit(1)
        if args.image:
            error("SiliconFlow 暂不支持图生图，请使用 --provider redfox")
            sys.exit(1)
        if args.task_id:
            error("SiliconFlow 不支持 task-id 查询，请使用 --provider redfox")
            sys.exit(1)

        image_urls = siliconflow_generate(
            sf_key, args.prompt.strip(), args.size,
            max(1, min(10, args.count)), args.quality, args.format, args.bg, args.compression
        )
        if not image_urls:
            sys.exit(1)

        output_dir = args.output_dir or str(Path.home() / "Downloads" / "QoderImages")
        os.makedirs(output_dir, exist_ok=True)
        session = requests.Session()
        downloaded = download_images(session, image_urls, output_dir, args.prefix)
        if downloaded:
            print(f"\n{GREEN}{BOLD}✓ Done!{RESET}")
            for f in downloaded:
                size_kb = os.path.getsize(f) / 1024
                print(f"  {f} ({size_kb:.1f} KB)")
        else:
            print(f"\n{RED}{BOLD}✗ Download failed{RESET}")
        sys.exit(0 if downloaded else 1)

    # ── OpenAI path ──
    if provider == "openai":
        if not args.prompt.strip():
            error("提示词不能为空")
            sys.exit(1)
        if args.image:
            error("DALL-E 3 不支持图生图，请使用 --provider redfox")
            sys.exit(1)
        if args.task_id:
            error("DALL-E 3 不支持 task-id 查询，请使用 --provider redfox")
            sys.exit(1)

        image_urls = openai_generate(
            oai_key, args.prompt.strip(), args.size,
            max(1, min(10, args.count)), args.quality
        )
        if not image_urls:
            sys.exit(1)

        output_dir = args.output_dir or str(Path.home() / "Downloads" / "QoderImages")
        os.makedirs(output_dir, exist_ok=True)
        session = requests.Session()
        downloaded = download_images(session, image_urls, output_dir, args.prefix)
        if downloaded:
            print(f"\n{GREEN}{BOLD}✓ Done!{RESET}")
            for f in downloaded:
                size_kb = os.path.getsize(f) / 1024
                print(f"  {f} ({size_kb:.1f} KB)")
        else:
            print(f"\n{RED}{BOLD}✗ Download failed{RESET}")
        sys.exit(0 if downloaded else 1)

    # ── DashScope path ──
    if provider == "dashscope":
        if not args.prompt.strip():
            error("提示词不能为空")
            sys.exit(1)
        if args.image:
            error("DashScope 暂不支持图生图，请使用 --provider redfox")
            sys.exit(1)
        if args.task_id:
            error("DashScope 不支持 task-id 查询，请使用 --provider redfox")
            sys.exit(1)

        image_urls = dashscope_generate(
            ds_key, args.prompt.strip(), args.size,
            max(1, min(10, args.count))
        )
        if not image_urls:
            sys.exit(1)

        output_dir = args.output_dir or str(Path.home() / "Downloads" / "QoderImages")
        os.makedirs(output_dir, exist_ok=True)
        session = requests.Session()
        downloaded = download_images(session, image_urls, output_dir, args.prefix)
        if downloaded:
            print(f"\n{GREEN}{BOLD}✓ Done!{RESET}")
            for f in downloaded:
                size_kb = os.path.getsize(f) / 1024
                print(f"  {f} ({size_kb:.1f} KB)")
        else:
            print(f"\n{RED}{BOLD}✗ Download failed{RESET}")
        sys.exit(0 if downloaded else 1)

    # ── RedFox path ──
    if not rf_key:
        error("未找到 RedFox API Key，请设置 REDFOX_API_KEY 或使用 --api-key 参数")
        sys.exit(1)

    # ── Session ──
    session = requests.Session()
    session.verify = True
    session.headers.update({
        "Content-Type": "application/json",
        "X-API-KEY": rf_key,
    })

    # ── Mode: Query existing task ──
    if args.task_id:
        step(f"Querying task: {args.task_id}")
        image_urls = poll_result(session, args.task_id)
        if not image_urls:
            sys.exit(1)
        print()
        info(f"Generated {len(image_urls)} image(s)")
        output_dir = args.output_dir or str(Path.home() / "Downloads" / "QoderImages")
        os.makedirs(output_dir, exist_ok=True)
        downloaded = download_images(session, image_urls, output_dir, args.prefix)
        if downloaded:
            print(f"\n{GREEN}{BOLD}✓ Done!{RESET}")
            for f in downloaded:
                size_kb = os.path.getsize(f) / 1024
                print(f"  {f} ({size_kb:.1f} KB)")
        sys.exit(0)

    # ── Mode: Submit new task ──
    prompt = args.prompt.strip()
    if not prompt:
        error("提示词不能为空")
        sys.exit(1)

    # Determine operation mode
    operation = "generate"
    images = None

    if args.image:
        # Image-to-image: upload reference image first
        operation = "edit"
        image_url = upload_image(rf_key, args.image)
        if not image_url:
            sys.exit(1)
        images = [{"url": image_url}]
        step(f"Mode: 图生图 (edit)")
    else:
        step(f"Mode: 文生图 (generate)")

    step(f"Prompt: {prompt[:100]}{'...' if len(prompt) > 100 else ''}")

    # Build parameters
    parameters = {
        "modelName": "gpt-image-2",
        "n": max(1, min(10, args.count)),
        "size": args.size,
        "quality": args.quality,
        "outputFormat": args.format,
        "background": args.bg,
        "outputCompression": max(0, min(100, args.compression)),
    }

    # Add fidelity for edit mode
    if operation == "edit" and args.fidelity:
        parameters["inputFidelity"] = args.fidelity

    step(f"Parameters: {args.size}, quality={args.quality}, n={parameters['n']}, format={args.format}")

    # Submit
    while True:
        step("Submitting task...")
        task_id = submit_task(session, prompt, parameters, operation, images)
        if task_id:
            break
        if not confirm_retry():
            sys.exit(1)

    info(f"Task submitted: {task_id}")

    if args.no_download:
        print(f"\n{GREEN}{BOLD}✓ Task submitted successfully{RESET}")
        print(f"  taskId: {task_id}")
        print(f"  查询命令: python3 imagegen.py \"\" --task-id {task_id}")
        sys.exit(0)

    # Poll for result
    step("Waiting for generation...")
    image_urls = poll_result(session, task_id)
    if not image_urls:
        sys.exit(1)

    print()
    info(f"Generated {len(image_urls)} image(s)")

    # Download
    output_dir = args.output_dir or str(Path.home() / "Downloads" / "QoderImages")
    os.makedirs(output_dir, exist_ok=True)

    downloaded = download_images(session, image_urls, output_dir, args.prefix)

    if downloaded:
        print(f"\n{GREEN}{BOLD}✓ Done!{RESET}")
        for f in downloaded:
            size_kb = os.path.getsize(f) / 1024
            print(f"  {f} ({size_kb:.1f} KB)")
        sys.exit(0)
    else:
        print(f"\n{RED}{BOLD}✗ Download failed{RESET}")
        sys.exit(1)


if __name__ == "__main__":
    main()
