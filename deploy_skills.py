
import os
import sys
import shutil
from pathlib import Path

# 配置
SOURCE_ROOT = (Path(__file__).parent / "skills-unified").resolve()
TARGET_ROOT = Path.home() / ".agents" / "skills"

def deploy_skills():
    print(f"🚀 开始部署 Skill: {SOURCE_ROOT} -> {TARGET_ROOT}")
    
    # 确保目标目录存在
    TARGET_ROOT.mkdir(parents=True, exist_ok=True)
    
    # 遍历 source_root 下的所有分类目录
    if not SOURCE_ROOT.exists():
        print(f"❌ 源目录不存在: {SOURCE_ROOT}")
        return

    # 统计
    count_linked = 0
    count_skipped = 0
    count_updated = 0

    # 遍历第一层：分类 (e.g. 01-investment)
    for category_dir in SOURCE_ROOT.iterdir():
        if not category_dir.is_dir() or category_dir.name.startswith("."):
            continue
            
        print(f"\n📂 扫描分类: {category_dir.name}")
        
        # 遍历第二层：Skill (e.g. adata)
        for skill_dir in category_dir.iterdir():
            if not skill_dir.is_dir() or skill_dir.name.startswith("."):
                continue
                
            skill_name = skill_dir.name
            target_path = TARGET_ROOT / skill_name
            
            # 检查目标是否存在
            if target_path.exists():
                if target_path.is_symlink():
                    current_link = target_path.readlink()
                    if current_link == skill_dir:
                        print(f"  ✅ {skill_name} 已链接 (跳过)")
                        count_skipped += 1
                        continue
                    else:
                        print(f"  🔄 {skill_name} 更新链接: {current_link} -> {skill_dir}")
                        target_path.unlink()
                        target_path.symlink_to(skill_dir)
                        count_updated += 1
                elif target_path.is_dir():
                    print(f"  ⚠️ {skill_name} 目标是实体目录 (跳过，需手动处理)")
                    count_skipped += 1
                    continue
                else:
                    print(f"  ⚠️ {skill_name} 目标被占用 (跳过)")
                    count_skipped += 1
                    continue
            else:
                print(f"  🔗 {skill_name} 创建链接")
                target_path.symlink_to(skill_dir)
                count_linked += 1

    print("\n" + "="*40)
    print(f"🎉 部署完成")
    print(f"✅ 新增链接: {count_linked}")
    print(f"🔄 更新链接: {count_updated}")
    print(f"⏭️ 跳过处理: {count_skipped}")
    print("="*40)

if __name__ == "__main__":
    deploy_skills()
