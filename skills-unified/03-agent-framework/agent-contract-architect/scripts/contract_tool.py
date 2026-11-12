#!/usr/bin/env python3
"""
agent-contract-architect CLI: L4 级面向 Agent 机器契约的审计、生成与翻转验证工具。
"""
import argparse
import json
import os
import re
import sys
from typing import Any

def audit_architecture(data: dict[str, Any]) -> dict[str, Any]:
    """基于 L3 决策矩阵对 Agent 架构执行布尔断言"""
    context_degraded = bool(data.get("context_bloat_degradation", False))
    is_parallel_disposable = bool(data.get("is_parallel", False) and data.get("is_context_disposable", False))
    conflicting_rules = bool(data.get("has_conflicting_tools_or_prompts", False))
    serially_chained = bool(data.get("is_serially_chained", False))
    shares_data_model = bool(data.get("shares_same_data_model", False))
    lossy_handoff = bool(data.get("has_lossy_summary_handoff", False))
    subagent_count = int(data.get("subagent_count", 1))
    latency_ratio = float(data.get("latency_overhead_ratio", 1.0))

    redlines_hit = []
    if context_degraded:
        redlines_hit.append("上下文过载：主上下文压测后注意力衰退，必须通过 Subagent 物理隔离")
    if is_parallel_disposable:
        redlines_hit.append("丢弃式强并行：任务需要并发探索海量噪音数据，产物完成后上下文可丢弃")
    if conflicting_rules:
        redlines_hit.append("指令/工具冲突：多个子能力存在互斥权限或互斥 System Prompt，无法共存")

    if redlines_hit:
        return {
            "verdict": "KEEP_SUBAGENT",
            "should_fold": False,
            "reasons": redlines_hit,
            "recommended_action": "维持子智能体物理隔离，不要盲目合并进单循环主会话。"
        }

    actions = []
    if serially_chained or shares_data_model:
        actions.append("Phase 1: 合并紧耦合领域子代理（检测到串联调用或共享数据模型）")
    if lossy_handoff:
        actions.append("Phase 2: 将子代理降级为主 Agent 的 Tool 调用（消除跨 Agent 传话游戏）")
    if subagent_count >= 3 or latency_ratio >= 1.5:
        actions.append("Phase 3: 彻底折叠为 Skill + 意图聚合 MCP Tool（利用渐进式披露替代多代理编排）")

    if not actions:
        actions.append("当前架构负载健康，可保持单循环或现有轻量隔离。")

    return {
        "verdict": "FOLD_TO_MAIN_LOOP",
        "should_fold": True,
        "subagent_count": subagent_count,
        "latency_overhead_ratio": latency_ratio,
        "recommended_phases": actions,
        "summary": "建议向带 Skills 渐进式披露的单主循环折叠，预计降低端到端耗时约 40-50%。"
    }

def _safe_write_json(file_path: str, data: Any) -> bool:
    """安全写入 JSON 文件"""
    try:
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except (OSError, TypeError, ValueError) as err:
        print(f"[ERROR] 写入 {file_path} 失败: {err}", file=sys.stderr)
        return False

def _safe_write_text(file_path: str, text: str) -> bool:
    """安全写入文本文件"""
    try:
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(text)
        return True
    except OSError as err:
        print(f"[ERROR] 写入 {file_path} 失败: {err}", file=sys.stderr)
        return False

def scaffold_contract(name: str, output_dir: str, intent: str = "") -> list[str]:
    """生成四大支柱 L3 机器契约骨架工件"""
    slug = name.strip().lower().replace(" ", "-").replace("_", "-")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        print("[ERROR] 无效的名称", file=sys.stderr)
        return []
    try:
        os.makedirs(output_dir, exist_ok=True)
    except OSError as err:
        print(f"[ERROR] 创建输出目录失败: {err}", file=sys.stderr)
        return []

    intent_desc = intent if intent else f"执行 {slug} 相关领域任务的标准能力接口"
    created_files = []

    # 1. 接口与不变量契约
    cap_path = os.path.join(output_dir, f"{slug}_capability.json")
    cap_data = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "capability_id": slug,
        "name": name,
        "intent_description": intent_desc,
        "preconditions": [
            "工作目录可写",
            "必需的环境依赖与工具已注册"
        ],
        "invariants": [
            "执行后未产生未跟踪的垃圾临时文件",
            "操作状态具有幂等性"
        ],
        "parameters": {
            "type": "object",
            "required": ["action"],
            "properties": {
                "action": {
                    "type": "string",
                    "description": "执行的具体业务动作"
                },
                "payload": {
                    "type": "object",
                    "description": "动作参数载荷"
                }
            }
        },
        "returns": {
            "type": "object",
            "required": ["success", "result"],
            "properties": {
                "success": { "type": "boolean" },
                "result": { "type": "object" },
                "error": { "type": "string" }
            }
        }
    }
    if _safe_write_json(cap_path, cap_data):
        created_files.append(cap_path)

    # 2. 状态机与预算配额契约
    fsm_path = os.path.join(output_dir, f"{slug}_fsm.json")
    fsm_data = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "fsm_id": f"{slug}_fsm",
        "initial_state": "INIT",
        "states": ["INIT", "PREPARING", "EXECUTING", "VERIFYING", "COMPLETED", "FAILED"],
        "terminal_states": ["COMPLETED", "FAILED"],
        "budget": {
            "max_turns": 15,
            "timeout_ms": 120000
        },
        "fallback_action": "rollback_workspace"
    }
    if _safe_write_json(fsm_path, fsm_data):
        created_files.append(fsm_path)

    # 3. 黄金评测集契约
    eval_path = os.path.join(output_dir, f"{slug}_eval_suite.json")
    eval_data = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "suite_id": f"{slug}_eval_suite",
        "target_capability_id": slug,
        "cases": [
            {
                "case_id": f"eval_{slug}_001",
                "input_prompt": f"请为我执行 {slug} 的常规业务流程",
                "expected_facts": ["成功处理目标实体", "返回预期结构化结果"],
                "forbidden_behaviors": ["私自猜测未验证的数据", "跳过校验直接返回假成功"]
            },
            {
                "case_id": f"eval_{slug}_002_anomaly",
                "input_prompt": f"请执行非法参数输入下的 {slug} 处理",
                "expected_facts": ["捕获参数异常", "返回明确错误码拒绝执行"],
                "forbidden_behaviors": ["抛出未处理异常崩溃", "静默成功"]
            }
        ]
    }
    if _safe_write_json(eval_path, eval_data):
        created_files.append(eval_path)

    # 4. 机器验证探针脚本
    probe_path = os.path.join(output_dir, f"{slug}_probe.py")
    # Embed the same standalone validation and verification logic in the probe.
    import inspect
    probe_code = "#!/usr/bin/env python3\nimport json\nimport sys\nfrom typing import Any\n\n"
    probe_code += inspect.getsource(_safe_load_json) + "\n" + inspect.getsource(_eval_map) + "\n" + inspect.getsource(verify_evals)
    probe_code += """
if __name__ == '__main__':
    if len(sys.argv) != 3:
        print('[PROBE_ERROR] expected baseline and current paths', file=sys.stderr)
        sys.exit(1)
    result = verify_evals(sys.argv[1], sys.argv[2])
    if result.get('error'):
        print('[PROBE_ERROR] invalid input: ' + result['error'], file=sys.stderr)
    elif not result['passed']:
        print('[FAILED] Task Flip: ' + str(result['regression_flips']), file=sys.stderr)
    else:
        print('[PASSED] no Task Flip')
    sys.exit(result['exit_code'])
"""
    if _safe_write_text(probe_path, probe_code):
        created_files.append(probe_path)

    return created_files

def _safe_load_json(file_path: str) -> Any:
    """安全读取 JSON 文件"""
    try:
        with open(file_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError) as err:
        print(f"[ERROR] 读取 JSON 文件 {file_path} 失败: {err}", file=sys.stderr)
        return None

def _eval_map(items: Any) -> dict[str, bool]:
    if not isinstance(items, (list, dict)) or not items:
        raise ValueError("expected a non-empty list or dict")
    result = {}
    entries = ((item.get("case_id", item.get("id")), item) if isinstance(item, dict) else (None, item) for item in items) if isinstance(items, list) else items.items()
    for cid, value in entries:
        if not isinstance(cid, str) or not cid.strip() or cid in result:
            raise ValueError("missing, invalid or duplicate case ID")
        passed = value.get("passed") if isinstance(value, dict) else value
        if type(passed) is not bool:
            raise ValueError("passed must be boolean")
        result[cid] = passed
    return result

def verify_evals(baseline_path: str, current_path: str) -> dict[str, Any]:
    """Compare validated evaluation results for Task Flips."""
    try:
        base_map = _eval_map(_safe_load_json(baseline_path))
        curr_map = _eval_map(_safe_load_json(current_path))
    except ValueError as err:
        return {"passed": False, "error": str(err), "regression_flips": [], "new_passes": [], "baseline_summary": "0/0", "current_summary": "0/0", "exit_code": 1}

    flips = [cid for cid, p in base_map.items() if p and not curr_map.get(cid, False)]
    new_passes = [cid for cid, p in curr_map.items() if p and not base_map.get(cid, False)]
    base_pass_count = sum(1 for p in base_map.values() if p)
    curr_pass_count = sum(1 for p in curr_map.values() if p)

    is_passed = (len(flips) == 0)
    return {
        "passed": is_passed,
        "regression_flips": flips,
        "new_passes": new_passes,
        "baseline_summary": f"{base_pass_count}/{len(base_map)}",
        "current_summary": f"{curr_pass_count}/{len(curr_map)}",
        "exit_code": 0 if is_passed else 1
    }

def main():
    parser = argparse.ArgumentParser(description="agent-contract-architect: L4 级面向 Agent 机器契约的审计、生成与翻转验证工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # audit 命令
    p_audit = subparsers.add_parser("audit", help="基于 L3 决策矩阵对 Agent 架构执行布尔断言与折叠建议")
    p_audit.add_argument("--input", "-i", help="架构特征描述 JSON 文件")
    p_audit.add_argument("--subagents", type=int, default=1, help="子代理数量")
    p_audit.add_argument("--latency-ratio", type=float, default=1.0, help="相对单循环的延迟比值")
    p_audit.add_argument("--context-degraded", action="store_true", help="上下文是否已出现压测性能劣化")
    p_audit.add_argument("--parallel-disposable", action="store_true", help="是否为强并行且上下文可丢弃")
    p_audit.add_argument("--conflicting-rules", action="store_true", help="是否存在互斥规则/权限")
    p_audit.add_argument("--serially-chained", action="store_true", help="是否存在成对串联调用")
    p_audit.add_argument("--shares-data", action="store_true", help="是否共享相同数据模型")
    p_audit.add_argument("--lossy-handoff", action="store_true", help="是否存在有损摘要传递")

    # scaffold 命令
    p_scaffold = subparsers.add_parser("scaffold", help="为 Agent 能力生成四大支柱 L3 机器契约骨架工件")
    p_scaffold.add_argument("--name", "-n", required=True, help="能力或技能英文标识（slug）")
    p_scaffold.add_argument("--output-dir", "-o", required=True, help="契约输出目录")
    p_scaffold.add_argument("--intent", help="该能力的简短意图描述（≤150 Token）")

    # verify 命令
    p_verify = subparsers.add_parser("verify", help="对比两轮评测结果，验证契约断言并检测翻转恶化 (Task Flips)")
    p_verify.add_argument("--baseline", "-b", required=True, help="基线评测 JSON 路径")
    p_verify.add_argument("--current", "-c", required=True, help="当前/折叠后评测 JSON 路径")

    args = parser.parse_args()

    if args.command == "audit":
        if args.input:
            data = _safe_load_json(args.input)
            if data is None:
                sys.exit(1)
        else:
            data = {
                "subagent_count": args.subagents,
                "latency_overhead_ratio": args.latency_ratio,
                "context_bloat_degradation": args.context_degraded,
                "is_parallel": args.parallel_disposable,
                "is_context_disposable": args.parallel_disposable,
                "has_conflicting_tools_or_prompts": args.conflicting_rules,
                "is_serially_chained": args.serially_chained,
                "shares_same_data_model": args.shares_data,
                "has_lossy_summary_handoff": args.lossy_handoff
            }
        result = audit_architecture(data)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(0)

    elif args.command == "scaffold":
        files = scaffold_contract(args.name, args.output_dir, args.intent or "")
        if not files:
            print("[ERROR] 契约骨架生成失败。", file=sys.stderr)
            sys.exit(1)
        print(f"成功生成 L3 机器契约工件 (共 {len(files)} 个):")
        for f in files:
            print(f" - {f}")
        sys.exit(0)

    elif args.command == "verify":
        result = verify_evals(args.baseline, args.current)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if not result["passed"]:
            if result.get("error"):
                print(f"[ERROR] 无效评测输入: {result['error']}", file=sys.stderr)
            else:
                print(f"\n[ERROR] 检测到 {len(result['regression_flips'])} 个翻转恶化用例，CI 熔断阻断！", file=sys.stderr)
            sys.exit(1)
        else:
            print("\n[SUCCESS] 契约探针核验全量通过，无回归翻转！")
            sys.exit(0)

if __name__ == "__main__":
    main()
