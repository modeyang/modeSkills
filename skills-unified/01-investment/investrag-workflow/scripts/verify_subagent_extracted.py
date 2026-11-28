#!/usr/bin/env python3
"""
verify_subagent_extracted.py
验证 subagent 写入的 extracted 文件是否正确。

用法:
  python3 verify_subagent_extracted.py [--expected "微信图片_20260424091312_155748_2154.png,..."]

检查:
  1. 文件是否存在（substring match，而非精确匹配）
  2. 文件名是否含 .png.md 双后缀（subagent 写入 bug）
  3. 文件内容是否非空
"""

import os
import sys
import json
import argparse
from pathlib import Path

INVESTRAG_ROOT = Path("/Users/yanggenxing/INVESTRAG")
EXTRACTED_DIR = INVESTRAG_ROOT / "01_sources/extracted"
DB_PATH = INVESTRAG_ROOT / "01_sources/raw/assets/.processed_images.json"


def get_expected_files(expected_fnames=None):
    """从 DB 获取预期文件列表，或从命令行参数解析"""
    if expected_fnames:
        return expected_fnames.split(",")
    
    # 从 DB 构建预期文件列表
    if not DB_PATH.exists():
        print(f"⚠️ DB not found: {DB_PATH}")
        return []
    
    with open(DB_PATH) as f:
        db = json.load(f)
    
    return [v.get("file", "") for v in db.get("processed", {}).values()]


def verify_file(original_fname):
    """验证单个 expected 文件"""
    fname_clean = original_fname  # 如 "微信图片_20260424091312_155748_2154.png"
    
    # 1. substring match：查找包含 fname_clean 的 extracted 文件
    candidates = [f for f in os.listdir(EXTRACTED_DIR) 
                 if fname_clean in f and f.endswith(".md")]
    
    if not candidates:
        return "MISSING", None
    
    actual_file = candidates[0]
    full_path = EXTRACTED_DIR / actual_file
    
    # 2. 检查双后缀 bug
    if actual_file.endswith(".png.md"):
        return "DOUBLE_SUFFIX", actual_file
    
    # 3. 检查内容非空
    size = full_path.stat().st_size if full_path.exists() else 0
    if size < 50:
        return "EMPTY", actual_file
    
    return "OK", actual_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected", help="逗号分隔的原始文件名")
    args = parser.parse_args()
    
    expected = get_expected_files(args.expected)
    
    results = {"OK": [], "MISSING": [], "DOUBLE_SUFFIX": [], "EMPTY": []}
    
    for fname in expected:
        if not fname:
            continue
        status, actual = verify_file(fname)
        results[status].append((fname, actual))
    
    # 输出摘要
    total = sum(len(v) for v in results.values())
    print(f"验证结果: {total} 个文件")
    print(f"  ✅ OK: {len(results['OK'])}")
    print(f"  ❌ MISSING: {len(results['MISSING'])}")
    print(f"  ⚠️  DOUBLE_SUFFIX: {len(results['DOUBLE_SUFFIX'])}")
    print(f"  ⚠️  EMPTY: {len(results['EMPTY'])}")
    
    if results["MISSING"]:
        print(f"\n缺失文件:")
        for fname, _ in results["MISSING"]:
            print(f"  {fname}")
    
    if results["DOUBLE_SUFFIX"]:
        print(f"\n双后缀文件（需修复）:")
        for fname, actual in results["DOUBLE_SUFFIX"]:
            print(f"  {fname} -> {actual}")
    
    if results["EMPTY"]:
        print(f"\n空文件:")
        for fname, _ in results["EMPTY"]:
            print(f"  {fname}")
    
    return 1 if (results["MISSING"] or results["DOUBLE_SUFFIX"]) else 0


if __name__ == "__main__":
    sys.exit(main())
