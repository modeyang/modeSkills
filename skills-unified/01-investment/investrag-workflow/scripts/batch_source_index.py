#!/usr/bin/env python3
"""
批量为 extracted 笔记创建 source_index 条目。
从 extracted 文件名解析出原图名和日期，自动生成 source_index 文件。

用法:
    python3 batch_source_index.py [--date YYYYMMDD] [--dry-run]

原理:
    extracted 文件命名格式: asset_{date}_{ts}_{原图名}.md
    解析出 date + 原图名 -> 生成 source_index 文件:
    source_index 文件命名: asset_{YYYY-MM-DD}_{原图名}.md
"""
import os
import re
import argparse

INVESTRAG = "/Users/yanggenxing/INVESTRAG"
EXTRACTED_DIR = f"{INVESTRAG}/01_sources/extracted"
SOURCE_INDEX_DIR = f"{INVESTRAG}/01_sources/source_index"

TEMPLATE = """---
source_id: img_{orig_name}
source_type: wechat
title: "{orig_name}"
author: 微信图片
publish_time: "{date}"
origin_path: 01_sources/raw/assets/{orig_name}
extracted_path: 01_sources/extracted/{extracted_name}
status: extracted
knowledge_refs: []
created: {created_date}
rating: ""
---

# Source Index: {orig_name}

- source_id: img_{orig_name}
- source_type: wechat
- 原始路径: 01_sources/raw/assets/{orig_name}
- 抽取路径: 01_sources/extracted/{extracted_name}
- 状态: extracted
- 评级: 待评定
"""


def parse_extracted_filename(fname):
    """从 extracted 文件名提取日期、原图名。
    
    格式: asset_{date}_{ts}_{原图名}.md
    示例: asset_20260510_205233_微信图片_20260510205233_164369_2154.png.md
    返回: (date_str YYYY-MM-DD, extracted_name, orig_name)
    """
    base = fname.replace(".md", "")
    # parts: ['asset', '20260510', '205233', '微信图片_20260510205233_164369_2154.png']
    parts = base.split("_", 3)
    if len(parts) < 4:
        return None, None, None
    date_raw = parts[1]  # '20260510'
    ts = parts[2]
    orig_name = parts[3]  # '微信图片_20260510205233_164369_2154.png'
    
    date_str = f"{date_raw[:4]}-{date_raw[4:6]}-{date_raw[6:8]}"
    return date_str, f"asset_{date_raw}_{ts}_{orig_name}.md", orig_name


def main():
    parser = argparse.ArgumentParser(description="批量创建 source_index 条目")
    parser.add_argument("--date", help="筛选特定日期，如 20260510", default=None)
    parser.add_argument("--dry-run", action="store_true", help="仅打印不写入")
    args = parser.parse_args()

    os.makedirs(SOURCE_INDEX_DIR, exist_ok=True)
    
    all_files = sorted(os.listdir(EXTRACTED_DIR))
    candidates = [f for f in all_files if f.startswith("asset_") and f.endswith(".md")]
    
    if args.date:
        candidates = [f for f in candidates if args.date in f]
    
    created = skipped = 0
    
    for fname in candidates:
        date_str, extracted_name, orig_name = parse_extracted_filename(fname)
        if not date_str:
            print(f"SKIP (parse error): {fname}")
            skipped += 1
            continue
        
        idx_name = f"asset_{date_str}_{orig_name}.md"
        idx_path = os.path.join(SOURCE_INDEX_DIR, idx_name)
        
        if os.path.exists(idx_path):
            print(f"SKIP (exists): {idx_name}")
            skipped += 1
            continue
        
        if args.dry_run:
            print(f"DRY-RUN would create: {idx_name}")
            created += 1
            continue
        
        content = TEMPLATE.format(
            orig_name=orig_name,
            date=date_str,
            extracted_name=extracted_name,
            created_date=date_str
        )
        with open(idx_path, "w") as f:
            f.write(content)
        print(f"CREATE: {idx_name}")
        created += 1
    
    print(f"\nDone: {created} created, {skipped} skipped")


if __name__ == "__main__":
    main()
