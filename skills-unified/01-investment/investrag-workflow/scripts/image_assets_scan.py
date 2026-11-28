#!/usr/bin/env python3
"""
图片资产目录扫描脚本
INVESTRAG 图片OCR cron job 的统一入口

用法:
  python3 image_assets_scan.py [--hours 24]

输出:
  报告到 stdout，exit code:
    0 = 有新图片已处理
    1 = HOLD（无新图片）
"""

import os
import sys
import glob
import re
from datetime import datetime, timedelta

INVESTRAG = "/Users/yanggenxing/INVESTRAG"
ASSETS_DIR = os.path.join(INVESTRAG, "01_sources/raw/assets")
IMAGES_DIR = os.path.join(INVESTRAG, "01_sources/raw/images")

def strip_ext(fname):
    return os.path.splitext(fname)[0]

def get_processed_basenames(dir_path):
    if not os.path.exists(dir_path):
        return set()
    return {strip_ext(f) for f in os.listdir(dir_path) if f.endswith('.md')}

def extract_hhmm(fname):
    """从文件名提取 HHMM（小时+分钟，4位）"""
    # 格式：微信图片_YYYYMMDDHHMMSS_NNNN_2154.png
    ts_m = re.search(r'(\d{8})(\d{4})(\d{2})_(\d+)_2154', fname)
    if ts_m:
        return ts_m.group(2)  # HHMM
    return None

def main():
    hours = 24
    if len(sys.argv) > 1 and sys.argv[1] == '--hours':
        hours = int(sys.argv[2]) if len(sys.argv) > 2 else 24

    cutoff = datetime.now() - timedelta(hours=hours)

    # Scan assets directory
    raw_imgs = glob.glob(os.path.join(ASSETS_DIR, "*.jpg")) + \
               glob.glob(os.path.join(ASSETS_DIR, "*.png"))

    # Scan latest date subdirectory in images/
    if os.path.exists(IMAGES_DIR):
        date_dirs = sorted([d for d in os.listdir(IMAGES_DIR)
                           if os.path.isdir(os.path.join(IMAGES_DIR, d))],
                          reverse=True)
        if date_dirs:
            latest_date_dir = os.path.join(IMAGES_DIR, date_dirs[0])
            raw_imgs += glob.glob(os.path.join(latest_date_dir, "*.jpg")) + \
                        glob.glob(os.path.join(latest_date_dir, "*.png"))

    # Load processed basenames
    processed_ext = get_processed_basenames(os.path.join(INVESTRAG, "01_sources/extracted"))
    processed_idx = get_processed_basenames(os.path.join(INVESTRAG, "01_sources/source_index"))
    all_processed = processed_ext | processed_idx

    # Find recent and unprocessed
    recent_24h = []
    unprocessed = []

    for img in raw_imgs:
        mtime = datetime.fromtimestamp(os.path.getmtime(img))
        base = strip_ext(os.path.basename(img))
        is_processed = any(base in p or p in base for p in all_processed)

        if mtime >= cutoff:
            recent_24h.append((img, mtime, is_processed))
        if not is_processed:
            unprocessed.append((img, mtime))

    # Sort by mtime descending
    recent_24h.sort(key=lambda x: x[1], reverse=True)
    unprocessed.sort(key=lambda x: x[1], reverse=True)

    now = datetime.now().strftime('%Y-%m-%d %H:%M')

    if not unprocessed:
        print(f"图片OCR任务运行正常\n时间：{now}\n状态：HOLD（近{hours}小时无新图片，所有资产目录已处理完毕）")
        sys.exit(1)

    print(f"图片OCR任务运行正常\n时间：{now}\n状态：处理完成")
    print(f"---\n近{hours}小时新图: {len(recent_24h)} 张，其中 {len(unprocessed)} 张未处理")

    # Show unprocessed
    print("\n【未处理图片】")
    for img, mtime in unprocessed:
        fname = os.path.basename(img)
        hhmm = extract_hhmm(fname) or "????"
        print(f"  {fname}")
        print(f"    -> HHMM={hhmm}, extracted: asset_{hhmm}_{fname}.md")

    sys.exit(0)

if __name__ == "__main__":
    main()
