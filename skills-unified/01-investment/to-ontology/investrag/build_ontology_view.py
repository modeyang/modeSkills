#!/usr/bin/env python3
"""Build interactive industry-chain ontology viewers from canonical Markdown cards.

Source of truth: each ontology concept card (node tables + embedded directed-edge
JSON block) and 02_knowledge/_generated/relations.jsonl. The HTML is a rebuildable
deliverable, never a second knowledge source.

Usage:
    python3 deliverables/generators/knowledge/build_ontology_view.py --ontology pcb
    python3 deliverables/generators/knowledge/build_ontology_view.py --ontology robot
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required (already used by INVESTRAG scripts)") from exc

ROOT = Path(os.environ.get("INVESTRAG_ROOT", Path.cwd())).resolve()
RELATIONS = ROOT / "02_knowledge/_generated/relations.jsonl"
COMPANIES = ROOT / "02_knowledge/companies"
DASHBOARDS = ROOT / "deliverables/dashboards/knowledge"

NODE_ID = re.compile(r"^[a-z][a-z0-9]*\.[a-z0-9_]+(?:\.[a-z0-9_]+)+$")
EDGE_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.S)
COMPANY_FILE = re.compile(r"^(?:\d{5,6}_|company_\d{5,6}_|[A-Za-z0-9.-]+_)[^/]+\.md$")

# One entry per ontology. Adding an industry means adding a concept card plus
# this config; the parser, graph layout and viewer are industry-agnostic.
ONTOLOGIES: dict[str, dict] = {
    "pcb": {
        "concept": "02_knowledge/concepts/concept_PCB产业链本体.md",
        "output": "pcb-ontology-graph.html",
        "edge_kind": "pcb-ontology-edges",
        "company_source": "company_cards",
        "title": "PCB 产业链本体",
        "subtitle": "结构关系可视化 · 直接营收与相邻业务分层 · 不含实时行情快照",
        "graph_aria": "PCB产业链从材料、工艺、设备、制造到应用的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "mat", "label": "上游材料", "short": "材料"},
            {"id": "proc", "label": "加工工艺", "short": "工艺"},
            {"id": "equip", "label": "关键设备", "short": "设备"},
            {"id": "fab", "label": "中游制造", "short": "制造"},
            {"id": "app", "label": "终端应用", "short": "应用"},
        ],
        "grades": [
            {"id": "M8", "label": "M8", "short": "M8"},
            {"id": "M9", "label": "M9", "short": "M9"},
            {"id": "M10:Q", "label": "M10 · M9+Q布", "short": "M10·Q"},
            {"id": "M10:PTFE", "label": "M10 · 改性PTFE", "short": "M10·PTFE"},
            {"id": "M10:HC", "label": "M10 · 含氟碳氢", "short": "M10·HC"},
        ],
        "grade_term": "代际",
        "grade_hint": "空白的边/节点表示与代际无关或证据不足；选中某一代仅高亮该代，其余变暗",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "PCB产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["电子·PCB"],
            "tags": ["PCB", "ontology", "交互图谱"],
            "summary": "交互查看PCB材料、工艺、设备、制造、应用节点与公司归属，区分直接业务和相邻关系。",
        },
    },
    "robot": {
        "concept": "02_knowledge/concepts/concept_人形机器人与物理AI产业链本体.md",
        "output": "robot-ontology-graph.html",
        "edge_kind": "robot-ontology-edges",
        "company_source": "company_cards",
        "title": "人形机器人与物理AI产业链本体",
        "subtitle": "结构关系可视化 · 直接业务与相邻业务分层 · 厂商平台版本与技术路线分开 · 不含行情与订单快照",
        "graph_aria": "人形机器人从材料、零部件、执行器、感知、算力到本体与应用的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "mat", "label": "上游材料", "short": "材料"},
            {"id": "comp", "label": "核心零部件", "short": "零部件"},
            {"id": "act", "label": "执行器与关节", "short": "执行器"},
            {"id": "sense", "label": "感知", "short": "感知"},
            {"id": "ctrl", "label": "控制与算力", "short": "算力"},
            {"id": "body", "label": "本体制造", "short": "本体"},
            {"id": "app", "label": "终端应用", "short": "应用"},
        ],
        "grades": [
            {"id": "V3", "label": "V3", "short": "V3"},
            {"id": "V4", "label": "V4", "short": "V4"},
            {"id": "act:rotary", "label": "旋转执行器路线", "short": "旋转"},
            {"id": "act:linear", "label": "线性执行器路线", "short": "线性"},
            {"id": "soc:nvidia", "label": "英伟达 SoC 阵营", "short": "NV SoC"},
            {"id": "soc:domestic", "label": "国产端侧芯片", "short": "国产SoC"},
        ],
        "grade_term": "平台/路线",
        "grade_hint": "V3/V4 仅为 Optimus 厂商平台历史线索；act:* 与 soc:* 是独立部件维度。未标记保持可见，但适用性未知，不表示通用或已供货。",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "人形机器人与物理AI产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["高端装备·人形机器人"],
            "tags": ["人形机器人", "具身智能", "物理AI", "ontology", "交互图谱"],
            "summary": "交互查看人形机器人材料、零部件、执行器、感知、算力、本体与应用节点及公司归属，区分代际与执行器/芯片路线。",
        },
    },
    "aipharma": {
        "concept": "02_knowledge/concepts/concept_AI制药与CXO产业链本体.md",
        "output": "aipharma-ontology-graph.html",
        "edge_kind": "aipharma-ontology-edges",
        "company_source": "company_cards",
        "title": "AI制药与CXO产业链本体",
        "subtitle": "外包环节结构 · 技术模态与AI渗透层正交 · 不含估值、订单与BD快照",
        "graph_aria": "AI制药与CXO从原料试剂、设备耗材、药物发现、临床前、临床、商业化生产到药企与流通的节点关系图",
        "search_placeholder": "搜索公司、环节或节点 ID…",
        "segments": [
            {"id": "mat", "label": "上游原料与试剂", "short": "原料"},
            {"id": "tool", "label": "设备耗材与辅料", "short": "工具"},
            {"id": "disc", "label": "药物发现外包", "short": "发现"},
            {"id": "pre", "label": "临床前外包", "short": "临床前"},
            {"id": "clin", "label": "临床外包", "short": "临床"},
            {"id": "cdmo", "label": "商业化生产", "short": "CDMO"},
            {"id": "pharma", "label": "创新药企业", "short": "药企"},
            {"id": "sales", "label": "流通与零售", "short": "流通"},
        ],
        "grades": [
            {"id": "mod:small", "label": "小分子", "short": "小分子"},
            {"id": "mod:biologic", "label": "大分子抗体", "short": "大分子"},
            {"id": "mod:adc", "label": "ADC", "short": "ADC"},
            {"id": "mod:peptide", "label": "多肽 / GLP-1", "short": "多肽"},
            {"id": "mod:cgt", "label": "细胞与基因治疗", "short": "CGT"},
            {"id": "mod:mrna", "label": "mRNA / 核酸", "short": "mRNA"},
            {"id": "ai:platform", "label": "AI 平台层", "short": "AI平台"},
            {"id": "ai:wetlab", "label": "AI 外溢的湿实验层", "short": "AI湿实验"},
        ],
        "grade_term": "模态/AI层",
        "grade_hint": "mod:* 是技术模态（不同产能互不替代），ai:* 是 AI 渗透位置；两组正交，可叠在同一节点",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "related": ["healthcare"],
        "index_meta": {
            "title": "AI制药与CXO产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["医药·CXO"],
            "tags": ["AI制药", "CXO", "CRO", "CDMO", "ontology", "交互图谱"],
            "summary": "交互查看AI制药与CXO的原料、工具、发现、临床前、临床、CDMO、药企与流通节点及公司归属，区分技术模态与AI渗透层。",
        },
    },
    "healthcare": {
        "concept": "02_knowledge/concepts/concept_医药总览本体.md",
        "output": "healthcare-ontology-graph.html",
        "edge_kind": "healthcare-ontology-edges",
        "allow_missing_edges": True,
        "company_source": "company_cards",
        "title": "医药总览本体",
        "subtitle": "六分支结构 · 业务级记录筛选 · 不含行情与集采快照",
        "graph_aria": "医药总览：药品、研发生产外包、器械与诊断、医疗服务、流通零售、生命科学工具的节点关系图",
        "search_placeholder": "搜索分支、环节或节点 ID…",
        "segments": [
            {"id": "drug", "label": "药品", "short": "药品"},
            {"id": "cxo", "label": "研发生产外包", "short": "外包"},
            {"id": "dev", "label": "器械与诊断", "short": "器械"},
            {"id": "svc", "label": "医疗服务", "short": "服务"},
            {"id": "dist", "label": "流通与零售", "short": "流通"},
            {"id": "tool", "label": "生命科学工具", "short": "工具"},
        ],
        "grades": [
            {"id": "tech:small", "label": "小分子", "short": "小分子"},
            {"id": "tech:biologic", "label": "抗体/生物药", "short": "生物药"},
            {"id": "tech:adc", "label": "ADC", "short": "ADC"},
            {"id": "tech:peptide", "label": "多肽", "short": "多肽"},
            {"id": "mech:glp1", "label": "GLP-1 机制", "short": "GLP-1"},
            {"id": "buyer:hospital", "label": "买方：医院", "short": "医院"},
            {"id": "buyer:pharma", "label": "买方：药企", "short": "药企"},
            {"id": "ai:platform", "label": "AI 平台层", "short": "AI平台"},
        ],
        "grade_term": "标记",
        "grade_hint": "tech/mech 是技术与机制，buyer 是买方；未标注表示未知，不等于适用全部",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "related": ["aipharma"],
        "index_meta": {
            "title": "医药总览本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["医药"],
            "tags": ["医药", "医疗器械", "IVD", "CXO", "ontology", "交互图谱"],
            "summary": "交互查看医药六大分支节点、业务级记录与公司归属，供板块轮动时定位可核验关联。",
        },
    },
    "endpoint_ai": {
        "concept": "02_knowledge/concepts/concept_端侧AI产业链本体.md",
        "output": "endpoint-ai-ontology-graph.html",
        "edge_kind": "endpoint-ai-ontology-edges",
        "company_source": "company_cards",
        "title": "端侧 AI 产业链本体",
        "subtitle": "结构关系可视化 · 设备形态与任务场景分开 · 路线标记正交 · 不含行情与订单快照",
        "graph_aria": "端侧 AI 从芯片与连接、存储感知、系统部件、软件到终端设备和任务场景的关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "up", "label": "IP与制造上游", "short": "上游"},
            {"id": "compute", "label": "计算芯片", "short": "计算"},
            {"id": "connect", "label": "连接芯片与模组", "short": "连接"},
            {"id": "memory", "label": "存储", "short": "存储"},
            {"id": "sense", "label": "感知", "short": "感知"},
            {"id": "system", "label": "系统配套", "short": "配套"},
            {"id": "manufacture", "label": "封装测试", "short": "制造"},
            {"id": "software", "label": "软件与模型", "short": "软件"},
            {"id": "device", "label": "终端设备形态", "short": "设备"},
            {"id": "app", "label": "任务场景", "short": "场景"},
        ],
        "grades": [
            {"id": "compute:npu", "label": "NPU 加速", "short": "NPU"},
            {"id": "compute:heterogeneous", "label": "CPU/GPU/NPU 异构", "short": "异构"},
            {"id": "inference:on_device", "label": "端侧本地推理", "short": "本地"},
            {"id": "inference:hybrid", "label": "端云协同", "short": "端云"},
            {"id": "model:compressed", "label": "量化/压缩模型", "short": "压缩"},
            {"id": "memory:uma", "label": "统一内存架构", "short": "UMA"},
            {"id": "model:slm", "label": "端侧小模型", "short": "SLM"},
        ],
        "grade_term": "技术路线",
        "grade_hint": "路线标记可正交叠加，不是代际或公司收入判断；未标记表示未限定或证据不足",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "端侧 AI 产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["电子·端侧AI"],
            "tags": ["端侧AI", "SoC", "NPU", "AIoT", "ontology", "交互图谱"],
            "summary": "交互查看端侧 AI 上游、计算、连接、存储、感知、系统配套、封测、软件、终端形态与任务场景；公司映射只展示有本地卡片证据的业务类别。",
        },
    },
    "solid_state_battery": {
        "concept": "02_knowledge/concepts/concept_固态电池产业链本体.md",
        "output": "ssb-ontology-graph.html",
        "edge_kind": "ssb-ontology-edges",
        "company_source": "company_cards",
        "title": "固态电池产业链本体",
        "subtitle": "结构关系可视化 · 电解质技术路线横比 · 制造重构与高阶应用场景 · 不含行情与短期预期",
        "graph_aria": "固态电池从原材料、电解质与电极活性材料、专用设备、电芯制造到终端应用的节点关系图",
        "search_placeholder": "搜索公司、材料、设备或节点 ID…",
        "segments": [
            {"id": "mat", "label": "核心原材料与前驱体", "short": "原料"},
            {"id": "elem", "label": "电解质与电极活性物质", "short": "材料"},
            {"id": "equip", "label": "核心重构专用制造设备", "short": "设备"},
            {"id": "cell", "label": "电芯制造与系统集成", "short": "电芯"},
            {"id": "app", "label": "高阶终端应用场景", "short": "应用"},
        ],
        "grades": [
            {"id": "route:sulfide", "label": "硫化物电解质路线", "short": "硫化物"},
            {"id": "route:oxide", "label": "氧化物电解质路线", "short": "氧化物"},
            {"id": "route:polymer", "label": "聚合物电解质路线", "short": "聚合物"},
            {"id": "phase:semi_solid", "label": "半固态过渡阶段", "short": "半固态"},
            {"id": "phase:all_solid", "label": "全固态终极形态", "short": "全固态"},
            {"id": "form:prismatic", "label": "方壳封装", "short": "方壳"},
            {"id": "form:cylindrical", "label": "圆柱封装", "short": "圆柱"},
            {"id": "form:pouch", "label": "软包封装", "short": "软包"},
            {"id": "form:blade", "label": "刀片封装", "short": "刀片"},
        ],
        "grade_term": "技术路线/阶段/形态",
        "grade_hint": "route/phase/form 三族正交可叠加（材料体系 × 产业化阶段 × 封装形态）；未标记表示未限定或适用所有体系",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "固态电池产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["新能源·固态电池"],
            "tags": ["固态电池", "硫化物", "氧化物", "硅碳负极", "干法电极", "ontology", "交互图谱"],
            "summary": "交互查看固态电池核心原料、电解质、正负极、制造设备、电芯总成与高阶应用节点及公司归属，区分直接业务与相邻配套关系。",
        },
    },
    "cybersecurity": {
        "concept": "02_knowledge/concepts/concept_网络安全产业链本体.md",
        "output": "cybersecurity-ontology-graph.html",
        "edge_kind": "cybersecurity-ontology-edges",
        "company_source": "company_cards",
        "title": "网络安全产业链本体",
        "subtitle": "结构关系可视化 · 防御闭环拓扑与多维业务映射 · 不含盘中行情与订单快照",
        "graph_aria": "网络安全从边界、端点、安全运营、数据密码、云与零信任、内容安全到服务的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "edge", "label": "边界与流量安全", "short": "边界"},
            {"id": "end", "label": "终端与工作负载", "short": "终端"},
            {"id": "secops", "label": "安全运营与分析", "short": "运营"},
            {"id": "data", "label": "数据安全与商密", "short": "数据"},
            {"id": "cloud", "label": "云原生与零信任", "short": "云/身份"},
            {"id": "app_ai", "label": "内容与AI安全", "short": "内容AI"},
            {"id": "serv", "label": "安全服务与取证", "short": "服务"},
        ],
        "grades": [
            {"id": "form:box", "label": "硬件一体机", "short": "硬件"},
            {"id": "form:sw", "label": "纯软件系统", "short": "软件"},
            {"id": "form:saas", "label": "云交付SaaS/订阅", "short": "SaaS"},
            {"id": "form:service", "label": "专业安全服务", "short": "服务"},
            {"id": "arch:zerotrust", "label": "零信任架构", "short": "零信任"},
            {"id": "arch:cloudnative", "label": "云原生架构", "short": "云原生"},
            {"id": "ai:multimodal", "label": "多模态视听AI", "short": "视听AI"},
            {"id": "ai:stat_ml", "label": "统计机器学习/UEBA", "short": "行为ML"},
            {"id": "ai:agent", "label": "安全Agent/AI编排", "short": "Agent"},
        ],
        "grade_term": "形态/路线",
        "grade_hint": "正交维度标记（交付形态、架构范式与智能演进）；未标记表示未限定或适用通用环境",
        "relation_labels": {
            "feeds": "供给 / 输入", "processed_into": "演进产出",
            "uses": "编排 / 使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "网络安全产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["计算机·网络安全"],
            "tags": ["网络安全", "数据安全", "零信任", "密码学", "内容安全", "ontology", "交互图谱"],
            "summary": "交互查看网络安全边界、端点、安全运营、数据密码、云与零信任、内容安全及安全服务节点与公司业务映射。",
        },
    },
    "thermal": {
        "concept": "02_knowledge/concepts/concept_AI硬件热管理产业链本体.md",
        "output": "thermal-ontology-graph.html",
        "edge_kind": "thermal-ontology-edges",
        "company_source": "company_cards",
        "require_complete_mapping": True,
        "title": "AI硬件热管理产业链本体",
        "subtitle": "结构关系可视化 · 直接业务与相邻关系分层 · 不含行情与订单快照",
        "graph_aria": "AI硬件热管理从界面材料、散热器件、传热、分配到设施与配套的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "interface", "label": "热界面", "short": "界面"},
            {"id": "device", "label": "散热器件", "short": "器件"},
            {"id": "transport", "label": "传热", "short": "传热"},
            {"id": "distribution", "label": "分配", "short": "分配"},
            {"id": "facility", "label": "设施", "short": "设施"},
            {"id": "support", "label": "配套", "short": "配套"},
        ],
        "grades": [
            {"id": "route:air", "label": "风冷", "short": "风冷"},
            {"id": "route:cold_plate", "label": "冷板", "short": "冷板"},
            {"id": "route:immersion", "label": "浸没", "short": "浸没"},
            {"id": "route:hybrid", "label": "混合冷却", "short": "混合"},
            {"id": "phase:single", "label": "单相", "short": "单相"},
            {"id": "phase:two", "label": "两相", "short": "两相"},
        ],
        "min_nodes": 1,
        "heat_path_kind": "thermal-ontology-heat-path",
        "grade_term": "标记",
        "grade_hint": "未标记不代表适用所有技术路线或已有业务证据",
        "relation_labels": {
            "feeds": "供给 / 传导", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "AI硬件热管理产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["AI算力·热管理"],
            "tags": ["AI硬件", "热管理", "散热", "ontology", "交互图谱"],
            "summary": "交互查看AI硬件热管理各环节及公司归属，区分直接业务与相邻关系。",
        },
    },
    "inp": {
        "concept": "02_knowledge/concepts/concept_磷化铟产业链本体.md",
        "output": "inp-ontology-graph.html",
        "edge_kind": "inp-ontology-edges",
        "company_source": "company_cards",
        "title": "磷化铟产业链本体",
        "subtitle": "结构关系可视化 · 直接业务与相邻关系分层 · 不含行情与订单快照",
        "graph_aria": "磷化铟从高纯原料、单晶衬底、外延光芯片到光模块的节点关系图",
        "search_placeholder": "搜索公司、材料或节点 ID…",
        "segments": [
            {"id": "mat", "label": "原料", "short": "原料"},
            {"id": "proc", "label": "工艺", "short": "工艺"},
            {"id": "sub", "label": "衬底", "short": "衬底"},
            {"id": "epi", "label": "外延", "short": "外延"},
            {"id": "chip", "label": "光芯片", "short": "芯片"},
            {"id": "dev", "label": "配套器件", "short": "器件"},
            {"id": "mod", "label": "光模块", "short": "模块"},
            {"id": "app", "label": "应用", "short": "应用"},
            {"id": "alt", "label": "替代路线", "short": "替代"},
        ],
        "grades": [
            {"id": "dia:2_4", "label": "2–4英寸", "short": "2-4寸"},
            {"id": "dia:6", "label": "6英寸", "short": "6寸"},
        ],
        "grade_term": "衬底尺寸",
        "grade_hint": "尺寸是规格，不是代际；未标记表示该节点不按尺寸区分，或证据不足",
        "relation_labels": {
            "feeds": "供给", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "磷化铟产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["电子·光通信"],
            "tags": ["磷化铟", "InP", "ontology", "交互图谱"],
            "summary": "交互查看磷化铟原料、衬底、外延、光芯片与光模块节点，区分直接业务和相邻关系。",
        },
    },
    "space": {
        "concept": "02_knowledge/concepts/concept_商业航天产业链本体.md",
        "output": "space-ontology-graph.html",
        "edge_kind": "space-ontology-edges",
        "company_source": "company_cards",
        "title": "商业航天产业链本体",
        "subtitle": "结构关系可视化 · 直接业务与相邻关系分层 · 不含行情与订单快照",
        "graph_aria": "商业航天从箭体、发动机、发射回收、卫星、地面到应用的节点关系图",
        "search_placeholder": "搜索公司、部件或节点 ID…",
        "segments": [
            {"id": "veh", "label": "箭体", "short": "箭体"},
            {"id": "prop", "label": "动力", "short": "动力"},
            {"id": "gse", "label": "发射与回收", "short": "发射"},
            {"id": "sat", "label": "卫星", "short": "卫星"},
            {"id": "gnd", "label": "地面", "short": "地面"},
            {"id": "app", "label": "应用", "short": "应用"},
        ],
        "grades": [
            {"id": "reuse:expendable", "label": "一次性", "short": "一次性"},
            {"id": "reuse:recoverable", "label": "可回收", "short": "可回收"},
            {"id": "orbit:leo", "label": "低轨", "short": "低轨"},
            {"id": "orbit:geo", "label": "高轨", "short": "高轨"},
        ],
        "candidate_subjects": ["商业航天", "卫星", "火箭"],
        "grade_term": "路线",
        "grade_hint": "回收路线与轨道是两个正交维度，不排序；未标记表示该节点不按这两个维度区分，或证据不足",
        "relation_labels": {
            "feeds": "供给", "processed_into": "加工产出",
            "uses": "使用", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "商业航天产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["军工·商业航天"],
            "tags": ["商业航天", "可回收火箭", "卫星", "ontology", "交互图谱"],
            "summary": "交互查看商业航天箭体、动力、发射回收、卫星、地面与应用节点，区分直接业务和相邻关系。",
        },
    },
    "aigc": {
        "concept": "02_knowledge/concepts/concept_AI影视与AIGC产业链本体.md",
        "output": "aigc-ontology-graph.html",
        "edge_kind": "aigc-ontology-edges",
        "company_source": "company_cards",
        "title": "AI影视与AIGC产业链本体",
        "subtitle": "结构关系可视化 · 内容模态、生成路线与计价方式正交 · 不含行情、票房与播放量",
        "graph_aria": "AI影视与AIGC从IP与版权、生成模型、工具链、内容生产、分发营销到变现场景的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "ip", "label": "IP与版权资产", "short": "IP"},
            {"id": "rule", "label": "版权合规与审核", "short": "合规"},
            {"id": "model", "label": "生成模型与推理算力", "short": "模型"},
            {"id": "tool", "label": "生产工具链", "short": "工具"},
            {"id": "prod", "label": "内容生产", "short": "生产"},
            {"id": "dist", "label": "分发与营销", "short": "分发"},
            {"id": "scene", "label": "变现场景", "short": "变现"},
        ],
        "grades": [
            {"id": "media:text", "label": "文本", "short": "文本"},
            {"id": "media:image", "label": "图像", "short": "图像"},
            {"id": "media:video", "label": "视频", "short": "视频"},
            {"id": "media:audio", "label": "音频", "short": "音频"},
            {"id": "media:3d", "label": "3D/数字人", "short": "3D"},
            {"id": "route:diffusion", "label": "扩散生成", "short": "扩散"},
            {"id": "route:autoregressive", "label": "自回归/统一token", "short": "自回归"},
            {"id": "mon:project", "label": "项目制", "short": "项目制"},
            {"id": "mon:subscription", "label": "订阅", "short": "订阅"},
            {"id": "mon:usage", "label": "按量/API", "short": "按量"},
            {"id": "mon:share", "label": "分成/票房", "short": "分成"},
        ],
        "min_nodes": 20,
        "grade_term": "标记",
        "grade_hint": "media/route/mon 三族正交（模态 × 生成路线 × 计价方式）；未标记表示未限定或证据不足，不表示适用全部",
        "relation_labels": {
            "feeds": "供给 / 输入", "processed_into": "加工产出",
            "uses": "使用 / 依赖", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "AI影视与AIGC产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["传媒·AI影视/AIGC"],
            "tags": ["AIGC", "AI影视", "AI短剧", "漫剧", "数字人", "ontology", "交互图谱"],
            "summary": "交互查看 AI 影视与 AIGC 的 IP 与版权、生成模型、工具链、内容生产、分发营销与变现场景节点及公司归属，区分直接业务与相邻关系。",
        },
    },
    "finance": {
        "concept": "02_knowledge/concepts/concept_大金融产业链本体.md",
        "output": "finance-ontology-graph.html",
        "edge_kind": "fin-ontology-edges",
        "company_source": "company_cards",
        "title": "大金融产业链本体",
        "subtitle": "结构关系可视化 · 计价方式、渠道与客户正交 · 不含行情、社融与个股评级",
        "graph_aria": "大金融从银行、证券、保险、资管与多元金融、市场基础设施到金融科技的节点关系图",
        "search_placeholder": "搜索公司、牌照或节点 ID…",
        "segments": [
            {"id": "broker", "label": "证券", "short": "券商"},
            {"id": "insure", "label": "保险", "short": "保险"},
            {"id": "asset", "label": "资管与多元金融", "short": "资管"},
            {"id": "mkt", "label": "市场基础设施", "short": "基建"},
            {"id": "fintech", "label": "金融科技与支付", "short": "科技"},
            {"id": "bank", "label": "银行（仅上游参照）", "short": "银行"},
        ],
        "grades": [
            {"id": "rev:spread", "label": "息差", "short": "息差"},
            {"id": "rev:commission", "label": "佣金/手续费", "short": "佣金"},
            {"id": "rev:premium", "label": "保费", "short": "保费"},
            {"id": "rev:fee", "label": "管理费/服务费", "short": "管理费"},
            {"id": "rev:prop", "label": "自营/投资收益", "short": "自营"},
            {"id": "chan:offline", "label": "线下渠道", "short": "线下"},
            {"id": "chan:online", "label": "线上渠道", "short": "线上"},
            {"id": "cust:retail", "label": "零售客户", "short": "零售"},
            {"id": "cust:corp", "label": "企业客户", "short": "对公"},
            {"id": "cust:inst", "label": "机构客户", "short": "机构"},
        ],
        "min_nodes": 25,
        "grade_term": "标记",
        "grade_hint": "rev/chan/cust 三族正交（计价方式 × 渠道 × 买方）；未标记表示计价或客户结构未定，不表示适用全部",
        "relation_labels": {
            "feeds": "资金 / 供给", "processed_into": "加工产出",
            "uses": "使用 / 依赖", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "大金融产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["金融·银行/非银"],
            "tags": ["大金融", "银行", "证券", "保险", "资管", "金融科技", "ontology", "交互图谱"],
            "summary": "交互查看大金融的银行、证券、保险、资管、市场基础设施与金融科技节点及公司归属，区分牌照业务与集团收入。",
        },
    },
    "precious_metals": {
        "concept": "02_knowledge/concepts/concept_贵金属产业链本体.md",
        "output": "precious-metals-ontology-graph.html",
        "edge_kind": "pm-ontology-edges",
        "company_source": "company_cards",
        "title": "贵金属产业链本体",
        "subtitle": "结构关系可视化 · 金属品类、来源渠道与需求属性正交 · 不含行情、金价预测与个股评级",
        "graph_aria": "贵金属从资源勘探采选、冶炼提取、精炼高纯、先进功能材料、二次循环回收到终端应用的节点关系图",
        "search_placeholder": "搜索公司、工艺、材料或节点 ID…",
        "segments": [
            {"id": "res", "label": "资源采选", "short": "采选"},
            {"id": "smelt", "label": "冶炼提取", "short": "冶炼"},
            {"id": "refine", "label": "精炼提纯", "short": "精炼"},
            {"id": "mat", "label": "功能材料", "short": "材料"},
            {"id": "rec", "label": "二次回收", "short": "回收"},
            {"id": "app", "label": "应用流通", "short": "应用"},
        ],
        "grades": [
            {"id": "metal:gold", "label": "黄金(Au)", "short": "黄金"},
            {"id": "metal:silver", "label": "白银(Ag)", "short": "白银"},
            {"id": "metal:pgm", "label": "铂族金属", "short": "铂族"},
            {"id": "src:primary", "label": "原生矿", "short": "原生"},
            {"id": "src:byproduct", "label": "伴生副产", "short": "副产"},
            {"id": "src:recycle", "label": "二次循环", "short": "循环"},
            {"id": "use:monetary", "label": "货币金融", "short": "金融"},
            {"id": "use:industrial", "label": "工业硬科技", "short": "工业"},
            {"id": "use:consumer", "label": "饰品消费", "short": "饰品"},
        ],
        "min_nodes": 20,
        "grade_term": "标记",
        "grade_hint": "metal/src/use 三族正交（金属品类 × 来源渠道 × 需求属性）；未标记表示未限定或证据不足，不表示适用全部",
        "relation_labels": {
            "feeds": "供给 / 原料", "processed_into": "加工产出",
            "uses": "使用 / 依赖", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "贵金属产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["有色金属·贵金属"],
            "tags": ["贵金属", "黄金", "白银", "铂族", "催化剂", "央行储备", "ontology", "交互图谱"],
            "summary": "交互查看贵金属资源采选、冶炼提取、精炼提纯、功能材料、循环回收与应用流通节点及公司业务归属，区分自产矿与副产/贸易。",
        },
    },
    "heavy_metals": {
        "concept": "02_knowledge/concepts/concept_重金属产业链本体.md",
        "output": "heavy-metals-ontology-graph.html",
        "edge_kind": "hm-ontology-edges",
        "company_source": "company_cards",
        "title": "重金属产业链本体",
        "subtitle": "结构关系可视化 · 铜/铅/锌/镍/锡/锑品类、原生/再生与加工正交 · 不含行情、加工费倒挂预测与个股评级",
        "graph_aria": "重金属从矿山采选、火法湿法粗炼、电解精炼、深度加工合金、二次再生循环到终端应用的节点关系图",
        "search_placeholder": "搜索公司、金属品类、冶炼工艺或节点 ID…",
        "segments": [
            {"id": "res", "label": "资源采选", "short": "采选"},
            {"id": "smelt", "label": "粗炼提取", "short": "粗炼"},
            {"id": "refine", "label": "电解精炼", "short": "精炼"},
            {"id": "mat", "label": "深度加工", "short": "深加工"},
            {"id": "rec", "label": "再生循环", "short": "再生"},
            {"id": "app", "label": "终端应用", "short": "应用"},
        ],
        "grades": [
            {"id": "metal:cu", "label": "铜(Cu)", "short": "铜"},
            {"id": "metal:zn", "label": "锌(Zn)", "short": "锌"},
            {"id": "metal:pb", "label": "铅(Pb)", "short": "铅"},
            {"id": "metal:ni_co", "label": "镍钴(Ni/Co)", "short": "镍钴"},
            {"id": "metal:sn_sb", "label": "锡锑(Sn/Sb)", "short": "锡锑"},
            {"id": "src:primary", "label": "原生矿", "short": "原生"},
            {"id": "src:secondary", "label": "二次再生", "short": "再生"},
            {"id": "proc:pyro", "label": "火法冶炼", "short": "火法"},
            {"id": "proc:hydro", "label": "湿法提取", "short": "湿法"},
            {"id": "proc:alloy", "label": "深度合金", "short": "合金"},
        ],
        "min_nodes": 20,
        "grade_term": "标记",
        "grade_hint": "metal/src/proc 三族正交（金属品类 × 来源渠道 × 冶炼加工方式）；未标记表示未限定或适用综合工序",
        "relation_labels": {
            "feeds": "供给 / 原料", "processed_into": "加工产出",
            "uses": "使用 / 依赖", "competes_with": "竞争", "substitute_for": "替代",
        },
        "index_meta": {
            "title": "重金属产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["有色金属·重有色"],
            "tags": ["重金属", "铜", "铅", "锌", "镍", "锡", "锑", "电网", "AI算力母排", "ontology", "交互图谱"],
            "summary": "交互查看重金属（铜铅锌镍锡锑）矿端采选、火湿法粗炼、电解精炼、高性能铜箔/焊料加工、再生循环与电网算力应用节点及公司归属。",
        },
    },
    "semiequip": {
        "concept": "02_knowledge/concepts/concept_半导体设备与材料产业链本体.md",
        "output": "semiequip-ontology-graph.html",
        "edge_kind": "semiequip-ontology-edges",
        "company_source": "company_cards",
        "title": "半导体设备与材料产业链本体",
        "subtitle": "结构关系可视化 · 直接业务与相邻关系分层 · 不含行情与订单快照",
        "graph_aria": "半导体设备与材料从零部件、前道设备、封测设备、衬底、前道材料、封装材料到需求侧的节点关系图",
        "search_placeholder": "搜索公司、产品或节点 ID…",
        "segments": [
            {"id": "parts", "label": "设备零部件与子系统", "short": "零部件"},
            {"id": "equip_fab", "label": "晶圆制造设备（前道）", "short": "前道"},
            {"id": "equip_pack", "label": "封装与测试设备（后道）", "short": "封测"},
            {"id": "sub", "label": "衬底与硅片", "short": "衬底"},
            {"id": "mat_proc", "label": "晶圆制造材料", "short": "材料"},
            {"id": "mat_pack", "label": "封装材料", "short": "封装材料"},
            {"id": "fab", "label": "需求侧（sink）", "short": "需求"},
        ],
        "grades": [
            {"id": "dia:6", "label": "6英寸", "short": "6寸"},
            {"id": "dia:8", "label": "8英寸", "short": "8寸"},
            {"id": "dia:12", "label": "12英寸", "short": "12寸"},
            {"id": "gen:gil", "label": "g/i线", "short": "g/i"},
            {"id": "gen:krf", "label": "KrF", "short": "KrF"},
            {"id": "gen:arf", "label": "ArF", "short": "ArF"},
            {"id": "gen:euv", "label": "EUV", "short": "EUV"},
            {"id": "route:cvd", "label": "CVD", "short": "CVD"},
            {"id": "route:pvd", "label": "PVD", "short": "PVD"},
            {"id": "route:ald", "label": "ALD", "short": "ALD"},
            {"id": "pack:traditional", "label": "传统封装", "short": "传统"},
            {"id": "pack:advanced", "label": "先进封装", "short": "先进"},
        ],
        "min_nodes": 20,
        "grade_term": "标记",
        "grade_hint": "dia/gen/route/pack 四族正交（尺寸 × 代际 × 路线 × 封装形态）；未标记表示不区分或证据不足",
        "relation_labels": {
            "feeds": "供给 / 输入", "processed_into": "加工产出",
            "uses": "使用 / 消耗", "competes_with": "竞争", "substitute_for": "替代",
        },
        "candidate_subjects": ["半导体设备", "半导体材料"],
        "index_meta": {
            "title": "半导体设备与材料产业链本体交互图谱", "type": "产业链研究",
            "asset": ["产业链多标的"], "sectors": ["电子·半导体设备与材料"],
            "tags": ["半导体设备", "半导体材料", "前道设备", "封测设备", "国产替代", "ontology", "交互图谱"],
            "summary": "交互查看半导体设备、零部件、衬底与材料各节点及公司归属，区分直接业务和相邻关系。",
        },
    },
}


def clean_cell(text: str) -> str:
    return re.sub(r"[*`]+", "", text.strip()).strip()


def normalize_grades(raw: str) -> list[str]:
    """Split an ontology grade/mark cell such as "M9–M10:HC" or "—" into tokens."""
    text = re.sub(r"[*`]", "", str(raw or "")).strip()
    if not text or text in {"—", "-", "–"}:
        return []
    tokens = []
    for part in re.split(r"[、,;/|]|\s+", text):
        part = part.strip()
        if not part:
            continue
        span = re.fullmatch(r"(M\d+)(?::([A-Za-z]+))?\s*[–\-~]\s*(M\d+)(?::([A-Za-z]+))?", part)
        if span:
            start, start_tag, end, end_tag = span.groups()
            try:
                low, high = int(start[1:]), int(end[1:])
            except ValueError:
                tokens.append(part)
                continue
            for value in range(low, high + 1):
                if value == high and end_tag:
                    tokens.append(f"M{value}:{end_tag}")
                elif value == low and start_tag:
                    tokens.append(f"M{value}:{start_tag}")
                else:
                    tokens.append(f"M{value}")
            continue
        tokens.append(part)
    return tokens


def split_table_row(line: str) -> list[str]:
    return [clean_cell(cell) for cell in line.strip().strip("|").split("|")]


def extract_frontmatter(text: str, *, strict: bool = False) -> dict:
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.S)
    try:
        if not match:
            raise ValueError("missing frontmatter")
        result = yaml.safe_load(match.group(1)) or {}
        if not isinstance(result, dict):
            raise ValueError("frontmatter must be a mapping")
        return result
    except (yaml.YAMLError, ValueError):
        if strict:
            raise
        return {}


def parse_nodes(markdown: str, config: dict) -> list[dict]:
    """Read node rows from the ontology's Markdown tables."""
    labels = {s["id"]: s["label"] for s in config["segments"]}
    lines = markdown.splitlines()
    nodes: dict[str, dict] = {}
    header: list[str] | None = None
    section = ""
    for line in lines:
        if line.startswith("### "):
            section = line[4:].strip()
            header = None
            continue
        if not line.startswith("|"):
            header = None
            continue
        cells = split_table_row(line)
        if not cells:
            continue
        if cells[0].lower() == "id":
            header = [c.lower() for c in cells]
            continue
        if not header or len(cells) < len(header) or not NODE_ID.fullmatch(cells[0]):
            continue
        if len(header) != len(cells):
            continue
        row = dict(zip(header, cells, strict=True))
        node_id = row["id"]
        segment = node_id.split(".")[1]
        nodes[node_id] = {
            "id": node_id,
            "name": row.get("名称", node_id.rsplit(".", 1)[-1]),
            "segment": segment,
            "segmentLabel": labels.get(segment, segment),
            "section": section,
            "source": row.get("术语来源", "本体卡节点表"),
            "upstreamText": row.get("上游", row.get("输入", "")),
            "downstreamText": row.get("下游", row.get("输出", "")),
            "bottleneck": row.get("卡点", ""),
            # Column name differs per ontology: PCB uses 代际, robot 代际,
            # pharma uses 标记 (modality + AI layer).
            "grades": normalize_grades(row.get("代际") or row.get("标记", "")),
            # A bridge node points at another ontology instead of owning a structure.
            "external": (row.get("外部本体") or "").strip(),
            # Optional 范围 column: listed (default) / unlisted / group / upstream.
            # Only listed nodes count as mapping debt in coverage.
            "scope": (row.get("范围") or "").strip().lower() or "listed",
            "directCompanies": [],
            "adjacentCompanies": [],
        }
    return list(nodes.values())


def grade_family(config: dict) -> set[str]:
    """Every token allowed in a node/edge mark, including bare parents of sub-routes.

    A range like "M8–M10" expands to a bare "M10", which means "all M10 routes"
    and is therefore valid even though only M10:Q / M10:PTFE / M10:HC have chips.
    """
    ids = {g["id"] for g in config["grades"]}
    parents = {gid.split(":", 1)[0] for gid in ids if ":" in gid}
    return ids | parents


def _validate_external(config: dict, nodes: list[dict]) -> None:
    """Bridge nodes may only point at ontologies this build knows about."""
    bad = sorted({n["external"] for n in nodes if n.get("external") and n["external"] not in ONTOLOGIES})
    if bad:
        raise ValueError(f"unknown external ontology refs {bad}")


def _validate_grades(config: dict, nodes: list[dict], edges: list[dict]) -> None:
    allowed = grade_family(config)
    bad = {token for n in nodes for token in n["grades"] if token not in allowed}
    bad |= {token for e in edges for token in e["grades"] if token not in allowed}
    if bad:
        raise ValueError(f"unknown grade tokens {sorted(bad)}; add them to {config['output']} grade list")


def parse_edges(markdown: str, node_ids: set[str], config: dict, *, include_provenance: bool = False) -> tuple[list[dict], list[dict]]:
    """Read explicit directed edges from the embedded JSON block; report orphan edges."""
    block = None
    for candidate in EDGE_BLOCK.findall(markdown):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if parsed.get("_kind") == config["edge_kind"]:
            block = parsed
            break
    if block is None:
        if config.get("allow_missing_edges"):
            # v1 ontologies may register nodes before any edge has evidence.
            return [], []
        raise ValueError(f"ontology JSON edge block missing or invalid ({config['edge_kind']})")
    edges, orphans = [], []
    for edge in block.get("edges", []):
        item = {
            "from": edge.get("from", ""), "to": edge.get("to", ""),
            "relation": edge.get("relation", "feeds"),
            "confidence": edge.get("confidence", "low"),
            "grades": [g for g in (edge.get("grades") or []) if isinstance(g, str)],
        }
        if include_provenance:
            for key in ("source_refs", "sourceRefs", "evidence_refs", "evidenceRefs", "as_of", "as_of_date", "asOf", "verification_status", "verificationStatus"):
                if key in edge:
                    item[key] = edge[key]
        if item["from"] not in node_ids or item["to"] not in node_ids:
            orphans.append(item)
        else:
            edges.append(item)
    return edges, orphans


def company_info(path: str, *, text: str | None = None, fm: dict | None = None) -> dict:
    # Relations are generated locally; still reject traversal or unexpected targets.
    relative = Path(path)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts or relative.parts[0] != "companies":
        return {"path": "", "name": Path(path).name, "summary": "公司关系路径无效", "evidence": []}
    card_name = relative.name
    if not COMPANY_FILE.fullmatch(card_name) or len(relative.parts) != 2:
        return {"path": "", "name": Path(path).name, "summary": "公司关系路径格式无效", "evidence": []}
    safe_path = f"companies/{card_name}"
    if text is None:
        try:
            absolute = (COMPANIES / card_name).resolve(strict=True)
            absolute.relative_to(COMPANIES.resolve(strict=True))
            text = absolute.read_text(encoding="utf-8")
        except (OSError, ValueError):
            return {"path": "", "name": Path(card_name).stem, "summary": "公司卡未找到或路径越界", "evidence": []}
    if fm is None:
        fm = extract_frontmatter(text)
    fallback_name = Path(card_name).stem
    name_match = re.match(r"^(?:company_)?(?:\d{5,6}|[A-Za-z0-9.-]+)_(.+)$", fallback_name)
    if name_match:
        fallback_name = name_match.group(1)
    name = fm.get("name") or fm.get("title") or fallback_name
    # Legal-entity names ("XX股份有限公司") read badly in a graph; prefer the short title.
    if fm.get("title") and re.search(r"(股份)?有限公司$", str(name)):
        name = fm["title"]
    summary = fm.get("summary") or fm.get("sub_sector") or fm.get("industry") or "公司卡未填写摘要"
    evidence = fm.get("evidence_refs") or fm.get("sources") or []
    if not evidence:
        # Some legacy cards have malformed YAML; recover only the evidence_refs block.
        fm_match = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
        if fm_match:
            in_refs = False
            for line in fm_match.group(1).splitlines():
                if line.startswith(("evidence_refs:", "sources:")):
                    in_refs = True
                    continue
                if in_refs and line.startswith(("  - ", "- ")):
                    evidence.append(line.lstrip(" -").strip().strip("'\""))
                elif in_refs and line and not line[0].isspace():
                    in_refs = False
                if len(evidence) >= 8:
                    break
    if isinstance(evidence, str):
        evidence = [evidence]
    evidence_items = []
    source_re = re.compile(r"^((?:01_sources|02_knowledge|03_memory)/[^\s\]]+?\.md)(?:\s|$)")
    root_real = ROOT.resolve()
    for value in evidence[:8]:
        label = str(value)
        found = source_re.match(label)
        href = None
        if found:
            rel = Path(found.group(1))
            candidate = (ROOT / rel).resolve()
            if candidate.is_relative_to(root_real) and candidate.is_file():
                href = "../../../" + rel.as_posix()
        evidence_items.append({"label": label, "href": href})
    return {"path": safe_path, "name": str(name), "summary": str(summary), "evidence": evidence_items}


def _has_node_prefix(target: str, node_ids: set[str]) -> bool:
    """True when target belongs to this ontology root, however its tail is spelled."""
    root = str(target).split(".", 1)[0]
    return root in {nid.split(".", 1)[0] for nid in node_ids}


def attach_companies(nodes: list[dict], node_ids: set[str]) -> tuple[list[dict], list[str]]:
    if not RELATIONS.exists():
        raise FileNotFoundError(f"Generated relation graph missing: {RELATIONS}; run scripts/gen_relations.py")
    by_id = {n["id"]: n for n in nodes}
    companies: dict[str, dict] = {}
    unresolved = []
    for line_no, line in enumerate(RELATIONS.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            edge = json.loads(line)
        except json.JSONDecodeError:
            unresolved.append(f"relations.jsonl:{line_no}: invalid JSON")
            continue
        if edge.get("resolved_by") != "chain_node":
            continue
        target = edge.get("target", "")
        if target not in node_ids:
            # A card may point at a node this ontology no longer defines. Dropping
            # it silently would make a company disappear from the graph without
            # any signal, so it is reported as unresolved instead.
            if _has_node_prefix(target, node_ids):
                unresolved.append(f"relations.jsonl:{line_no}: unknown node {target}")
            continue
        source = edge.get("source", "")
        if not source.startswith("companies/"):
            unresolved.append(f"relations.jsonl:{line_no}: non-company source {source}")
            continue
        if source not in companies:
            companies[source] = company_info(source)
        info = companies[source]
        if not info["path"]:
            unresolved.append(f"relations.jsonl:{line_no}: invalid or missing company card {source}")
            continue
        relation = edge.get("relation_type")
        bucket = "directCompanies" if relation == "has_business_in" else "adjacentCompanies" if relation == "adjacent_to" else None
        if bucket:
            by_id[edge["target"]][bucket].append(dict(info, grades=list(edge.get("grades") or [])))
    return nodes, unresolved


def attach_company_cards(nodes: list[dict], node_ids: set[str]) -> tuple[list[dict], list[str]]:
    """Read canonical chain fields directly when a generated relation snapshot is intentionally untouched."""
    by_id = {n["id"]: n for n in nodes}
    unresolved = []
    for card in sorted(COMPANIES.glob("*.md")):
        if not COMPANY_FILE.fullmatch(card.name):
            continue
        source = f"companies/{card.name}"
        try:
            absolute = card.resolve(strict=True)
            absolute.relative_to(COMPANIES.resolve(strict=True))
            text = absolute.read_text(encoding="utf-8")
        except (OSError, ValueError):
            unresolved.append(f"{source}: company card missing or path escaped")
            continue
        try:
            fm = extract_frontmatter(text, strict=True)
        except (yaml.YAMLError, ValueError) as exc:
            frontmatter = text.split("---", 2)[1] if text.startswith("---") else ""
            if any(re.search(r"(?<![\w.])" + re.escape(n.split('.', 1)[0]) + r"\.", frontmatter) for n in node_ids):
                unresolved.append(f"{source}: invalid frontmatter ({type(exc).__name__})")
            continue
        info = None
        grade_map = fm.get("chain_grade") or {}
        if not isinstance(grade_map, dict):
            grade_map = {}
        for field, bucket in (("chain_nodes", "directCompanies"), ("chain_adjacent", "adjacentCompanies")):
            values = fm.get(field) or []
            if isinstance(values, str):
                values = [values]
            if not isinstance(values, list):
                continue
            for target in values:
                target = str(target)
                if target not in node_ids:
                    if _has_node_prefix(target, node_ids):
                        unresolved.append(f"{source}: unknown node {target}")
                    continue
                if info is None:
                    info = company_info(source, text=text, fm=fm)
                grades = grade_map.get(target) or []
                if isinstance(grades, str):
                    grades = [grades]
                by_id[target][bucket].append(dict(info, grades=list(grades) if isinstance(grades, list) else []))
    return nodes, unresolved


def attach_thermal_exposures(nodes: list[dict], node_ids: set[str]) -> tuple[list[dict], list[str]]:
    """Validate thermal business records and their legacy projection before rendering."""
    by_id = {n['id']: n for n in nodes}
    errors = []
    for card in sorted(COMPANIES.glob('*.md')):
        if not COMPANY_FILE.fullmatch(card.name):
            continue
        source = f'companies/{card.name}'
        try:
            resolved = card.resolve(strict=True)
            resolved.relative_to(COMPANIES.resolve(strict=True))
            text = resolved.read_text(encoding='utf-8')
        except (OSError, ValueError, UnicodeError) as exc:
            errors.append(f'{source}: unreadable or escaping card ({exc})')
            continue
        try:
            fm = extract_frontmatter(text, strict=True)
        except (ValueError, yaml.YAMLError) as exc:
            frontmatter = text.split('---', 2)[1] if text.startswith('---') else ''
            if 'thermal.' in frontmatter:
                errors.append(f'{source}: invalid card ({type(exc).__name__})')
            continue
        raw = fm.get('chain_exposures')
        thermal_hint = any('thermal.' in str(fm.get(field)) for field in ('chain_nodes', 'chain_adjacent', 'chain_exposures', 'chain_grade'))
        if not thermal_hint:
            continue
        legacy = set()
        for field, role in (('chain_nodes', 'direct'), ('chain_adjacent', 'adjacent')):
            values = fm.get(field) or []
            if isinstance(values, str):
                values = [values]
            if not isinstance(values, list):
                errors.append(f'{source}: invalid {field}')
                continue
            for node in values:
                if isinstance(node, str) and node.startswith('thermal.'):
                    pair = (node, role)
                    if pair in legacy:
                        errors.append(f'{source}: duplicate legacy mapping {pair}')
                    legacy.add(pair)
        if not isinstance(raw, list):
            errors.append(f'{source}: chain_exposures must be a list')
            continue
        if any(not isinstance(item, dict) or not isinstance(item.get('node'), str) or not item['node'].strip() for item in raw):
            errors.append(f'{source}: malformed business exposure')
        thermal = [item for item in raw if isinstance(item, dict) and str(item.get('node', '')).startswith('thermal.')]
        if not thermal:
            errors.append(f'{source}: missing thermal business exposure')
        seen, projection, facets = set(), set(), {}
        info = company_info(source, text=text, fm=fm)
        groups = {}
        for item in thermal:
            node, role, business_id = item.get('node'), item.get('role'), item.get('business_id')
            if node not in node_ids:
                errors.append(f'{source}: unknown thermal node {node}')
            if role not in ('direct', 'adjacent'):
                errors.append(f'{source}: invalid role {role!r}')
            if not isinstance(business_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', business_id):
                errors.append(f'{source}: invalid business_id {business_id!r}')
            elif business_id in seen:
                errors.append(f'{source}: duplicate business_id {business_id}')
            seen.add(business_id if isinstance(business_id, str) else '')
            if node in node_ids and role in ('direct', 'adjacent'):
                projection.add((node, role))
            marks = item.get('facets', [])
            if not isinstance(marks, list) or any(not isinstance(mark, str) or not mark.strip() for mark in marks):
                errors.append(f'{source}: invalid facets')
            elif isinstance(node, str):
                unknown = set(marks) - {g['id'] for g in ONTOLOGIES['thermal']['grades']}
                if unknown:
                    errors.append(f'{source}: unknown thermal facets {sorted(unknown)}')
                facets.setdefault(node, set()).update(marks)
            status = item.get('verification_status')
            if status not in ('unverified', 'verified', 'disputed', 'outdated'):
                errors.append(f'{source}: invalid verification_status {status!r}')
            date = str(item.get('as_of') or '')
            try:
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
                    raise ValueError(date)
                datetime.date.fromisoformat(date)
            except ValueError:
                errors.append(f'{source}: invalid as_of {date!r}')
            for key, allowed in (('commercial', ('研发', '验证', '试产', '在售')), ('revenue_disclosed', ('是', '否', '未知'))):
                if item.get(key) is not None and item[key] not in allowed:
                    errors.append(f'{source}: invalid {key} {item[key]!r}')
            refs = item.get('evidence')
            evidence = []
            if not isinstance(refs, list) or not refs:
                errors.append(f'{source}: missing or invalid business evidence')
            else:
                for ref in refs:
                    if not isinstance(ref, str) or not ref or any(c in ref for c in ('\\', '%', '#', '?', '\x00')):
                        errors.append(f'{source}: invalid evidence {ref!r}')
                        continue
                    path = Path(ref)
                    target = (ROOT / path).resolve()
                    if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0] not in ('01_sources', '02_knowledge', '03_memory') or not target.is_relative_to(ROOT.resolve()) or not target.is_file():
                        errors.append(f'{source}: invalid or missing evidence {ref!r}')
                        continue
                    evidence.append({'label': ref, 'href': '../../../' + quote(ref, safe='/')})
            if node in node_ids and role in ('direct', 'adjacent'):
                groups.setdefault((node, role), []).append({
                    'businessId': business_id, 'business': item.get('business_name') or business_id,
                    'commercial': item.get('commercial') or '未注明',
                    'revenue': item.get('revenue_disclosed') or '未注明',
                    'verification': status, 'asOf': date, 'evidence': evidence,
                    'facets': marks if isinstance(marks, list) else [],
                })
        if projection != legacy:
            errors.append(f'{source}: thermal exposure and legacy mappings disagree: exposures={sorted(projection)} legacy={sorted(legacy)}')
        grade_map = fm.get('chain_grade') or {}
        if not isinstance(grade_map, dict):
            errors.append(f'{source}: invalid chain_grade')
            grade_map = {}
        for node in set(facets) | {n for n in grade_map if isinstance(n, str) and n.startswith('thermal.')}:
            grades = grade_map.get(node, []) or []
            if isinstance(grades, str):
                grades = [grades]
            if not isinstance(grades, list) or any(not isinstance(g, str) for g in grades) or set(grades) != facets.get(node, set()):
                errors.append(f'{source}: thermal facets disagree for {node}')
        for (node, role), businesses in groups.items():
            grades = grade_map.get(node, []) if isinstance(grade_map, dict) else []
            grades = [grades] if isinstance(grades, str) else grades if isinstance(grades, list) else []
            by_id[node]['directCompanies' if role == 'direct' else 'adjacentCompanies'].append(dict(info, grades=grades, businesses=businesses))
    return nodes, errors


def parse_heat_paths(markdown: str, node_ids: set[str], config: dict) -> list[dict]:
    """Read representative heat paths; they are a separate layer from supply topology."""
    kind = config.get("heat_path_kind")
    if not kind:
        return []
    block = None
    for candidate in EDGE_BLOCK.findall(markdown):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if parsed.get("_kind") == kind:
            block = parsed
            break
    if block is None:
        raise ValueError(f"heat path JSON block missing or invalid ({kind})")
    paths, errors = [], []
    for path in block.get("paths", []):
        label = path.get("label")
        nodes = path.get("nodes")
        if not isinstance(label, str) or not label.strip() or not isinstance(nodes, list) or len(nodes) < 2:
            errors.append(f"malformed heat path {path.get('id')!r}")
            continue
        unknown = [node for node in nodes if node not in node_ids]
        if unknown:
            errors.append(f"heat path {path.get('id')}: unknown nodes {unknown}")
        evidence = []
        for ref in path.get("evidence") or []:
            relative = Path(str(ref))
            target = (ROOT / relative).resolve()
            if (not isinstance(ref, str) or relative.is_absolute() or ".." in relative.parts
                    or not relative.parts or relative.parts[0] not in ("01_sources", "02_knowledge", "03_memory")
                    or not target.is_relative_to(ROOT.resolve()) or not target.is_file()):
                errors.append(f"heat path {path.get('id')}: invalid evidence {ref!r}")
            else:
                evidence.append({"label": str(ref), "href": "../../../" + quote(str(ref), safe="/")})
        paths.append({
            "id": str(path.get("id", "")), "label": label, "nodes": nodes,
            "route": path.get("route"), "phase": path.get("phase"),
            "conditional": str(path.get("conditional", "")), "evidence": evidence,
        })
    if errors:
        raise ValueError("; ".join(errors))
    return paths


def build_data(config: dict) -> dict:
    ontology = ROOT / config["concept"]
    markdown = ontology.read_text(encoding="utf-8")
    frontmatter = extract_frontmatter(markdown)
    nodes = parse_nodes(markdown, config)
    minimum = config.get('min_nodes', 15)
    if len(nodes) < minimum:
        raise ValueError(f"Expected at least {minimum} ontology nodes in {ontology.name}, parsed {len(nodes)}")
    node_ids = {node["id"] for node in nodes}
    edges, orphan_edges = parse_edges(markdown, node_ids, config, include_provenance=config.get('edge_kind') == 'thermal-ontology-edges')
    heat_paths = parse_heat_paths(markdown, node_ids, config)
    if config.get("edge_kind") == "thermal-ontology-edges":
        nodes, unresolved = attach_thermal_exposures(nodes, node_ids)
    elif config.get("company_source") == "company_cards":
        nodes, unresolved = attach_company_cards(nodes, node_ids)
    else:
        nodes, unresolved = attach_companies(nodes, node_ids)
    direct = sum(len(n["directCompanies"]) for n in nodes)
    adjacent = sum(len(n["adjacentCompanies"]) for n in nodes)
    if config.get("require_complete_mapping") and (orphan_edges or unresolved):
        raise ValueError(f"Ontology has {len(orphan_edges)} orphan edges and {len(unresolved)} unresolved company mappings: {'; '.join(unresolved)}")
    _validate_grades(config, nodes, edges)
    _validate_external(config, nodes)
    known = {s["id"] for s in config["segments"]}
    unknown_segments = sorted({n["segment"] for n in nodes} - known)
    if unknown_segments:
        raise ValueError(f"Nodes use segments missing from config: {unknown_segments}")
    return {
        "title": frontmatter.get("title", config["title"]),
        "updated": str(frontmatter.get("updated", "")),
        "nodes": nodes,
        "edges": edges,
        "heatPaths": heat_paths,
        "orphanEdges": orphan_edges,
        "unresolved": unresolved,
        "config": {
            "title": config["title"],
            "subtitle": config["subtitle"],
            "graphAria": config["graph_aria"],
            "searchPlaceholder": config["search_placeholder"],
            "segments": config["segments"],
            "grades": config["grades"],
            "gradeHint": config["grade_hint"],
            "gradeTerm": config.get("grade_term", "代际"),
            "relationLabels": config["relation_labels"],
            "sourceCard": config["concept"],
            "companySource": config.get("company_source", "relations"),
            # First-layer linking: navigate to sibling viewers without leaving the page.
            "related": [
                {"slug": slug, "title": ONTOLOGIES[slug]["title"], "output": ONTOLOGIES[slug]["output"]}
                for slug in config.get("related", [])
                if slug in ONTOLOGIES
            ],
        },
        "stats": {
            "nodes": len(nodes), "edges": len(edges),
            "directAssignments": direct, "adjacentAssignments": adjacent,
            "unmappedNodes": sum(not n["directCompanies"] and not n["adjacentCompanies"] for n in nodes),
            "unmappedListedNodes": sum(not n["directCompanies"] and not n["adjacentCompanies"]
                                       and n["scope"] not in {"unlisted", "group", "upstream"} for n in nodes),
            "outOfScopeNodes": sum(not n["directCompanies"] and not n["adjacentCompanies"]
                                   and n["scope"] in {"unlisted", "group", "upstream"} for n in nodes),
            "gradedNodes": sum(bool(n["grades"]) for n in nodes),
            "gradedEdges": sum(bool(e["grades"]) for e in edges),
            "gradedCompanies": len({c["path"] for n in nodes
                                    for c in n["directCompanies"] + n["adjacentCompanies"] if c["grades"]}),
        },
    }


def candidate_companies(config: dict) -> list[dict]:
    """Cards that name this ontology's subject but never declare a chain node.

    A declared chain field is the only thing the graph renders. Cards that merely
    put the subject in ``industry`` are invisible, which is how a node ends up
    looking empty while the knowledge base already has the company. Matching is
    restricted to ``industry`` because ``tags`` and body text mention a subject
    far more often than they describe the business.
    """
    subjects = [s for s in config.get("candidate_subjects", []) if isinstance(s, str) and s.strip()]
    if not subjects:
        return []
    found = []
    for card in sorted(COMPANIES.glob("*.md")):
        if not COMPANY_FILE.fullmatch(card.name):
            continue
        try:
            text = card.read_text(encoding="utf-8")
            fm = extract_frontmatter(text, strict=True)
        except (OSError, ValueError, yaml.YAMLError):
            continue
        industry = fm.get("industry")
        if not isinstance(industry, str) or not any(subject in industry for subject in subjects):
            continue
        declared = []
        for field in ("chain_nodes", "chain_adjacent", "chain_exposures"):
            values = fm.get(field) or []
            if isinstance(values, str):
                values = [values]
            if isinstance(values, list):
                declared.extend(str(v) for v in values)
        if declared:
            continue
        info = company_info(f"companies/{card.name}", text=text, fm=fm)
        found.append({"path": info["path"], "name": info["name"], "industry": industry})
    return found


def coverage_manifest() -> dict:
    """Read-only coverage and snapshot drift for every configured ontology."""
    result = {}
    for slug, config in ONTOLOGIES.items():
        try:
            data = build_data(config)
            nodes = data["nodes"]
            def assignments(ns):
                return {
                    (n["id"], bucket, c["path"])
                    for n in ns for bucket in ("directCompanies", "adjacentCompanies")
                    for c in n[bucket]
                }
            current = assignments(nodes)
            card_nodes = [{"id": n["id"], "directCompanies": [], "adjacentCompanies": []} for n in nodes]
            attach = attach_thermal_exposures if config.get("edge_kind") == "thermal-ontology-edges" else attach_company_cards
            card_nodes, card_errors = attach(card_nodes, {n["id"] for n in nodes})
            canonical = assignments(card_nodes)
            result[slug] = {
                "companySource": data["config"]["companySource"],
                "unmappedNodes": [n["id"] for n in nodes if not n["directCompanies"] and not n["adjacentCompanies"]],
                "unmappedListedNodes": [n["id"] for n in nodes if not n["directCompanies"] and not n["adjacentCompanies"]
                                        and n.get("scope", "listed") not in {"unlisted", "group", "upstream"}],
                "outOfScopeNodes": [n["id"] for n in nodes if not n["directCompanies"] and not n["adjacentCompanies"]
                                    and n.get("scope", "listed") in {"unlisted", "group", "upstream"}],
                "missingAssignments": sorted(canonical - current),
                "staleAssignments": sorted(current - canonical),
                "unresolved": data["unresolved"], "cardErrors": card_errors,
                "unassignedCandidates": candidate_companies(config),
                "orphanEdges": data["orphanEdges"],
                "invalidEvidence": sorted({(c["path"], ref["label"]) for n in nodes
                    for bucket in ("directCompanies", "adjacentCompanies") for c in n[bucket]
                    for ref in ([] if "businesses" in c else c["evidence"]) if not ref["href"]}),
            }
        except yaml.YAMLError:
            result[slug] = {"error": "invalid YAML"}
        except (OSError, ValueError) as exc:
            result[slug] = {"error": str(exc)}
    return result


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__ · INVESTRAG</title>
<style>
:root{--ink:#172b2d;--ink-soft:#315052;--paper:#f2f1e9;--panel:#fffef9;--line:#d8ddd4;--muted:#71817a;--accent:#c45b35;--accent-soft:#f5e3d7;--green:#346d56;--blue:#426d83;--amber:#a5782d;--red:#a14e46;--shadow:0 14px 38px rgba(28,48,43,.08);--radius:14px;--space:8px;--font:ui-sans-serif,system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.5 var(--font)}button,input{font:inherit}button{cursor:pointer}.top{padding:22px 28px 16px;border-bottom:1px solid var(--line);display:flex;align-items:flex-end;justify-content:space-between;gap:20px;background:#e8ebe2}.eyebrow{font:11px var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--green)}h1{font-size:clamp(22px,2.6vw,34px);line-height:1.08;margin:7px 0 0;letter-spacing:-.04em}.sub{color:var(--muted);margin:7px 0 0;font-size:13px}.stamp{font:11px var(--mono);color:var(--muted);white-space:nowrap}.shell{max-width:1600px;margin:auto;padding:18px;display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:16px}.main{min-width:0}.toolbar,.panel,.graph-wrap,.stats{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow)}.toolbar{padding:12px;display:flex;flex-wrap:wrap;align-items:center;gap:9px;margin-bottom:12px}.search{flex:1 1 230px;min-width:180px;height:40px;border:1px solid var(--line);border-radius:9px;padding:0 12px;background:#fff;color:var(--ink);outline:none}.search:focus{border-color:var(--green);box-shadow:0 0 0 3px #346d5620}.btn{height:38px;border:1px solid var(--line);border-radius:9px;background:#fff;color:var(--ink);padding:0 12px}.btn:hover,.btn:focus-visible{border-color:var(--green);outline:2px solid #346d5620}.filter{display:flex;gap:5px;flex-wrap:wrap}.chip{border:1px solid var(--line);border-radius:999px;background:#fff;padding:6px 10px;color:var(--ink-soft);font-size:12px}.chip[aria-pressed="true"]{background:var(--ink);border-color:var(--ink);color:#fff}.stats{display:flex;gap:0;margin-bottom:12px;overflow:hidden}.stat{padding:10px 16px;flex:1;border-right:1px solid var(--line);min-width:100px}.stat:last-child{border:0}.stat b{display:block;font:600 19px var(--mono);color:var(--ink)}.stat span{font-size:11px;color:var(--muted)}.legend{display:flex;gap:15px;align-items:center;color:var(--muted);font-size:11px;margin:0 3px 8px;flex-wrap:wrap}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;vertical-align:middle}.graph-wrap{overflow:auto;position:relative;min-height:620px}.graph-head{position:sticky;left:0;top:0;z-index:3;display:flex;justify-content:space-between;align-items:center;padding:10px 14px;background:#fffef9eF;border-bottom:1px solid var(--line);min-width:780px}.graph-head b{font-size:12px}.zoom{display:flex;gap:6px}.zoom .btn{height:30px;padding:0 9px}.canvas{padding:8px}.graph{display:block}.lane{fill:#f6f6ef;stroke:#e0e4db;stroke-width:1}.lane-title{font:600 11px var(--mono);fill:#6c7e75;letter-spacing:.08em}.edge{fill:none;stroke:#aab9af;stroke-width:1.5;opacity:.7;marker-end:url(#arrow)}.edge.low{stroke-dasharray:4 4;opacity:.45}.edge.processed_into{stroke:var(--amber)}.edge.selected{stroke:var(--accent);stroke-width:3;opacity:1}.node{cursor:pointer}.node rect{fill:#fffef9;stroke:#b9c8bd;stroke-width:1.4;rx:10;filter:drop-shadow(0 2px 3px #23382a10)}.node:hover rect,.node:focus rect{stroke:var(--accent);stroke-width:2.5;outline:none}.node.selected rect{fill:#f8eadf;stroke:var(--accent);stroke-width:2.4}.node.dim{opacity:.14}.node-name{font:600 12px var(--font);fill:var(--ink)}.node-id{font:9px var(--mono);fill:#74847b}.node-count{font:10px var(--mono);fill:var(--green)}.node-grade{font:9px var(--mono);fill:var(--amber)}.node.grade-miss{opacity:.15}.edge.grade-miss{opacity:.1}.node.grade-hit rect{stroke-width:2.8}.badge{display:inline-flex;padding:3px 7px;border-radius:999px;background:#e7efe8;color:#315f4b;font-size:10px;margin:2px}.badge.adj{background:#f6eddc;color:#896421}.badge.grade{background:#efe9dc;color:#7d6321}.node.external rect{fill:#eef2f5;stroke:#7f96a6;stroke-dasharray:5 4}.node.external .node-name{fill:#3f5a6b}.node-external-mark{font:9px var(--mono);fill:var(--blue)}.jump{display:inline-block;margin-top:10px;padding:7px 11px;border:1px solid var(--blue);border-radius:8px;color:var(--blue);text-decoration:none;font-size:12px}.jump:hover{background:#eef2f5}.navlink{font-size:11px;color:var(--blue);text-decoration:none}.navlink:hover{text-decoration:underline}.side{display:flex;flex-direction:column;gap:12px}.panel{padding:16px}.panel h2{font-size:16px;margin:0 0 8px;letter-spacing:-.02em}.panel h3{font-size:12px;text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin:18px 0 7px}.panel p{margin:6px 0;color:var(--ink-soft)}.mono{font:11px var(--mono);color:var(--green);overflow-wrap:anywhere}.company{display:block;padding:8px 0;border-top:1px solid #eceee8;color:var(--ink)}.company-link{display:inline-block;margin-top:3px;font-weight:600;color:var(--ink);text-decoration:none}.company-link:hover{color:var(--accent);text-decoration:underline}.company small{display:block;color:var(--muted);font-size:11px}.company-evidence{display:grid;gap:3px;margin-top:5px}.company-evidence a,.company-evidence span{font-size:10px;color:var(--blue);overflow-wrap:anywhere}.company-evidence a:hover{text-decoration:underline}.empty{padding:18px;background:#f5f6f0;border-radius:9px;color:var(--muted);font-size:12px}.heat-path{padding:10px 0;border-top:1px solid #eceee8}.heat-path:first-of-type{border-top:0}.heat-path b{display:block;font-size:12px}.path-steps{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin:6px 0}.path-node{border:1px solid var(--line);border-radius:6px;background:#fff;padding:2px 5px;font-size:10px;color:var(--ink-soft)}.path-node:hover,.path-node:focus-visible{border-color:var(--accent);outline:2px solid #c45b3520}.path-arrow{color:var(--muted);font-size:10px}.quality{border-left:3px solid var(--amber)}.source{font-size:11px;color:var(--muted);overflow-wrap:anywhere}.warning{background:#fbf2df;border:1px solid #ecd9ad;border-radius:9px;padding:9px;color:#745a24;font-size:11px}.footer{max-width:1600px;margin:0 auto;padding:0 20px 22px;color:var(--muted);font-size:11px}.footer code{font-family:var(--mono)}
@media(max-width:1000px){.shell{grid-template-columns:1fr}.side{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}.top{align-items:flex-start;flex-direction:column}.stamp{white-space:normal}}
@media(max-width:600px){.shell{padding:10px}.top{padding:18px}.stats{flex-wrap:wrap}.stat{min-width:50%;border-bottom:1px solid var(--line)}.toolbar{gap:7px}.filter{width:100%}.graph-wrap{min-height:500px}.side{display:flex}.legend{flex-wrap:wrap}.footer{padding:0 12px 20px}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important}}
</style>
</head>
<body>
<header class="top"><div><div class="eyebrow">INVESTRAG · KNOWLEDGE GRAPH</div><h1>__TITLE__</h1><p class="sub">__SUBTITLE__</p></div><div class="stamp">ONTOLOGY · UPDATED __UPDATED__<div id="relatedViews" style="margin-top:6px;text-align:right"></div></div></header>
<main class="shell">
<section class="main" aria-label="industry ontology graph">
<div class="toolbar"><input id="search" class="search" type="search" placeholder="__PLACEHOLDER__" aria-label="搜索节点或公司"><div id="segments" class="filter" aria-label="按环节筛选"></div><button id="clear" class="btn" type="button">重置筛选</button></div>
<div class="toolbar" aria-label="关系筛选"><span class="eyebrow">关系</span><div id="relations" class="filter"></div></div>
<div class="toolbar" aria-label="mark filter"><span class="eyebrow" id="gradeAxisLabel">标记</span><div id="grades" class="filter"></div><span class="source">__GRADE_HINT__</span></div>
<div class="stats" id="stats"></div>
<div class="legend"><span><i class="dot" style="background:#346d56"></i>直接业务归属</span><span><i class="dot" style="background:#a5782d"></i>相邻 / 未确认营收</span><span><i class="dot" style="background:#aab9af"></i>结构传导</span><span>虚线 = 低置信结构关系</span><span>节点颜色按环节</span><span><i class="dot" style="background:#a5782d"></i>节点底部 = <span class="gradeTermInline">代际</span></span><span id="externalLegend" hidden><i class="dot" style="background:#7f96a6"></i>虚线节点 = 明细在另一张图</span></div>
<div class="graph-wrap"><div class="graph-head"><b>产业链拓扑 · 点击节点查看归属公司与证据</b><div class="zoom"><button class="btn" id="zoomOut" type="button" aria-label="缩小">−</button><button class="btn" id="zoomReset" type="button">适配</button><button class="btn" id="zoomIn" type="button" aria-label="放大">＋</button></div></div><div class="canvas"><svg id="graph" class="graph" role="img" aria-label="__GRAPH_ARIA__"></svg></div></div>
</section>
<aside class="side"><section class="panel" id="details" aria-live="polite"><h2>图谱校验面板</h2><p class="empty">选择一个节点，检查其业务归属、上游/下游结构关系与来源。缺少公司标注不代表该环节没有参与者，只说明当前图谱覆盖不完整。</p><div id="defaultQuality"></div></section><section class="panel" id="heatPathPanel" hidden><h2>热流路径</h2><p class="source">代表性示意；条件路线不等于普遍配置，也不表示供给或收入传导。</p><div id="heatPaths"></div></section><section class="panel quality"><h2>数据边界</h2><p>本图是静态知识结构，不含价格、资金流、订单或盘中状态；这些需查询时单独获取。</p><p>节点与边来自本体卡；公司归属来自公司卡 <code>chain_nodes</code> / <code>chain_adjacent</code> / <code>chain_grade</code>。关系只展示明确声明的拓扑，不以概念标签自动推断。</p><p class="source">生成时间：__BUILT_AT__ · 源：<code>__SOURCE_CARD__</code> + <code>__COMPANY_SOURCE__</code></p><div id="warnings"></div></section></aside>
</main>
<footer class="footer">本图用于研究信息联动与来源校验，不生成交易指令。点击节点右侧可核对公司卡与 evidence refs。主数据由 INVESTRAG Markdown 重建。</footer>
<script id="INVESTRAG_INDEX" type="application/json">__INDEX_META__</script>
<script id="GRAPH_DATA" type="application/json">__DATA__</script>
<script>
(()=>{'use strict';
let DATA;
try { DATA=JSON.parse(document.getElementById('GRAPH_DATA').textContent); if(!Array.isArray(DATA.nodes)||!Array.isArray(DATA.edges)) throw new Error('图谱数据格式无效'); }
catch(err){ document.querySelector('.graph-wrap').textContent='无法读取图谱数据：'+String(err.message||err); return; }
const CFG=DATA.config||{};
const SEGMENTS=(CFG.segments||[]).map(s=>s.id);
const labels=Object.fromEntries((CFG.segments||[]).map(s=>[s.id,s.short||s.label]));
const RELATION_LABELS=CFG.relationLabels||{};
const GRADE_ORDER=(CFG.grades||[]).map(g=>g.id);
const GRADE_LABELS=Object.fromEntries((CFG.grades||[]).map(g=>[g.id,g.label]));
const GRADE_SHORT=Object.fromEntries((CFG.grades||[]).map(g=>[g.id,g.short||g.label]));
const GRADE_TERM=CFG.gradeTerm||'代际';
const shortGrade=g=>GRADE_SHORT[g]||g;
const colors={mat:'#346d56',comp:'#7d6a3f',act:'#bf6040',sense:'#426d83',ctrl:'#6f687d',body:'#2f6b78',fab:'#bf6040',proc:'#a5782d',equip:'#426d83',up:'#7d6a3f',compute:'#426d83',connect:'#346d56',memory:'#a5782d',system:'#bf6040',manufacture:'#5c7187',software:'#6f687d',device:'#2f6b78',app:'#6f687d',ip:'#346d56',model:'#426d83',tool:'#a5782d',prod:'#bf6040',dist:'#2f6b78',scene:'#6f687d',rule:'#5c7187',bank:'#346d56',broker:'#426d83',insure:'#bf6040',asset:'#a5782d',mkt:'#6f687d',fintech:'#2f6b78'};
const svg=document.getElementById('graph'), details=document.getElementById('details');
const NS='http://www.w3.org/2000/svg'; let selected=null, zoom=1, search='', enabled=new Set(SEGMENTS), relationFilter=new Set(DATA.edges.map(e=>e.relation)), gradeFocus=null;
const edgeGrades=e=>Array.isArray(e.grades)?e.grades:[];
const nodeGrades=n=>Array.isArray(n.grades)?n.grades:[];
const gradeState=grades=>{if(!gradeFocus||!grades.length)return '';return grades.includes(gradeFocus)||grades.includes(gradeFocus.split(':')[0])?'grade-hit':'grade-miss'};
const nodeById=new Map(DATA.nodes.map(n=>[n.id,n]));
function htmlNode(tag,text,className){const e=document.createElement(tag);if(className)e.className=className;if(text!==undefined)e.textContent=String(text);return e}
function appendLine(parent,tag,text,className){const e=htmlNode(tag,text,className);parent.appendChild(e);return e}
function renderRelated(){const host=document.getElementById('relatedViews');if(!host)return;const rel=CFG.related||[];if(!rel.length){host.textContent='';return}host.replaceChildren();rel.forEach((r,i)=>{if(i)host.appendChild(document.createTextNode(' · '));const a=document.createElement('a');a.className='navlink';a.href='./'+r.output;a.textContent='查看「'+r.title+'」→';host.appendChild(a)})}
function renderHeatPaths(){const host=document.getElementById('heatPaths'),panel=document.getElementById('heatPathPanel'),paths=DATA.heatPaths||[];if(!host||!panel)return;if(!paths.length){panel.hidden=true;return}panel.hidden=false;host.replaceChildren();for(const p of paths){const box=htmlNode('div',undefined,'heat-path');appendLine(box,'b',p.label);const marks=[p.route,p.phase].filter(Boolean).map(g=>GRADE_LABELS[g]||g);if(marks.length)appendLine(box,'small',marks.join(' · '));const steps=appendLine(box,'div',undefined,'path-steps');(p.nodes||[]).forEach((id,i)=>{if(i)steps.appendChild(htmlNode('span','→','path-arrow'));const node=nodeById.get(id);const b=htmlNode('button',node?node.name:id,'path-node');b.type='button';b.title=id;b.addEventListener('click',()=>showNode(id));steps.appendChild(b)});appendLine(box,'p',p.conditional,'source');(p.evidence||[]).forEach(ref=>{const a=htmlNode('a',ref.label);a.href=ref.href;a.className='source';box.appendChild(a);box.appendChild(document.createElement('br'))});host.appendChild(box)}}
function resetDetails(){details.replaceChildren();appendLine(details,'h2','图谱校验面板');appendLine(details,'p','选择一个节点，检查业务归属、上下游结构关系与来源。缺少公司标注不代表该环节没有参与者，只说明当前图谱覆盖不完整。','empty');const q=appendLine(details,'div');q.id='defaultQuality';appendLine(q,'h3','覆盖提示');appendLine(q,'p',`直接归属 ${DATA.stats.directAssignments} 条；相邻 ${DATA.stats.adjacentAssignments} 条；${DATA.stats.unmappedNodes} 个节点暂未挂公司。`);appendLine(q,'p',`${GRADE_TERM}：${DATA.stats.gradedNodes} 个节点、${DATA.stats.gradedEdges} 条边、${DATA.stats.gradedCompanies} 家公司已标注；其余未标注不代表不存在。`);appendLine(q,'p','“未挂公司”表示当前本体映射不完整，不代表行业没有参与者。','source')}
const uniq=a=>[...new Map(a.map(x=>[x.path,x])).values()];
DATA.nodes.forEach(n=>{n.directCompanies=uniq(n.directCompanies||[]);n.adjacentCompanies=uniq(n.adjacentCompanies||[])});
function el(tag,attrs={},text){const x=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,v);if(text!==undefined)x.textContent=text;return x}
function buildFilters(){const host=document.getElementById('segments');for(const seg of SEGMENTS){const b=document.createElement('button');b.className='chip';b.type='button';b.textContent=labels[seg]||seg;b.setAttribute('aria-pressed','true');b.onclick=()=>{if(enabled.has(seg)){enabled.delete(seg);b.setAttribute('aria-pressed','false')}else{enabled.add(seg);b.setAttribute('aria-pressed','true')}render()};host.appendChild(b)}const relationHost=document.getElementById('relations');const relations=[...new Set(DATA.edges.map(e=>e.relation))];for(const relation of relations){const b=document.createElement('button');b.className='chip';b.type='button';b.textContent=RELATION_LABELS[relation]||relation;b.setAttribute('aria-pressed','true');b.onclick=()=>{if(relationFilter.has(relation)){relationFilter.delete(relation);b.setAttribute('aria-pressed','false')}else{relationFilter.add(relation);b.setAttribute('aria-pressed','true')}render()};relationHost.appendChild(b)}const gradeHost=document.getElementById('grades');for(const grade of GRADE_ORDER){const b=document.createElement('button');b.className='chip';b.type='button';b.dataset.grade=grade;b.textContent=GRADE_LABELS[grade]||grade;b.setAttribute('aria-pressed','false');b.onclick=()=>{gradeFocus=gradeFocus===grade?null:grade;document.querySelectorAll('#grades .chip').forEach(c=>c.setAttribute('aria-pressed',String(c.dataset.grade===gradeFocus)));render()};gradeHost.appendChild(b)}}
function layout(){const n=Math.max(1,SEGMENTS.length), boxW=170, boxH=58, left=42, gapX=n>6?96:n>4?110:130;const W=left+n*(boxW+gapX)+40, top=94, gap=70;const x={};SEGMENTS.forEach((s,i)=>{x[s]=left+i*(boxW+gapX)});const list={};for(const s of SEGMENTS)list[s]=DATA.nodes.filter(n=>n.segment===s);const max=Math.max(...Object.values(list).map(a=>a.length),8);const H=Math.max(560,top+max*gap+70);svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.style.width=`${Math.round(W*zoom)}px`;svg.style.height=`${Math.round(H*zoom)}px`;const pos=new Map();for(const s of SEGMENTS){const arr=list[s];const start=top+Math.max(0,(max-arr.length)*gap/2);arr.forEach((n,i)=>pos.set(n.id,{x:x[s],y:start+i*gap,w:boxW,h:boxH,node:n}))}return {W,H,pos,x,boxW,boxH}}
function render(){const {W,H,pos,x,boxW,boxH}=layout();svg.replaceChildren();const defs=el('defs');const marker=el('marker',{id:'arrow',viewBox:'0 0 10 10',refX:'8',refY:'5',markerWidth:'5',markerHeight:'5',orient:'auto-start-reverse'});marker.appendChild(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#8ea197'}));defs.appendChild(marker);svg.appendChild(defs);const g=el('g',{id:'world',transform:`scale(${zoom})`});svg.appendChild(g);
for(const seg of SEGMENTS){const col=DATA.nodes.filter(n=>n.segment===seg);const ys=col.map(n=>pos.get(n.id)?.y).filter(Number.isFinite);const y1=ys.length?Math.min(...ys)-38:55,y2=ys.length?Math.max(...ys)+76:120;g.appendChild(el('rect',{class:'lane',x:x[seg]-14,y:y1,width:boxW+28,height:y2-y1,rx:14}));g.appendChild(el('text',{class:'lane-title',x:x[seg],y:y1-10},`${(labels[seg]||seg).toUpperCase()} · ${col.length}`))}
const visibleEdges=DATA.edges.filter(e=>nodeById.has(e.from)&&nodeById.has(e.to)&&enabled.has(nodeById.get(e.from).segment)&&enabled.has(nodeById.get(e.to).segment)&&relationFilter.has(e.relation));
for(const e of visibleEdges){const a=pos.get(e.from),b=pos.get(e.to);if(!a||!b)continue;const x1=a.x+boxW,y1=a.y+boxH/2,x2=b.x,y2=b.y+boxH/2,dx=Math.max(34,(x2-x1)*.48);const p=el('path',{class:`edge ${e.confidence==='low'?'low':''} ${e.relation} ${selected?.edge===e?'selected':''} ${gradeState(edgeGrades(e))}`,d:`M${x1},${y1} C${x1+dx},${y1} ${x2-dx},${y2} ${x2},${y2}`,tabindex:'0','aria-label':`${e.from} ${e.relation} ${e.to}`});p.addEventListener('click',()=>showEdge(e));p.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();showEdge(e)}});g.appendChild(p)}
for(const n of DATA.nodes){const p=pos.get(n.id);if(!p)continue;const companies=[...n.directCompanies,...n.adjacentCompanies],hay=`${n.id} ${n.name} ${nodeGrades(n).join(' ')} ${companies.map(c=>c.name+' '+((c.grades||[]).join(' '))+' '+(c.businesses||[]).map(b=>b.business+' '+b.businessId+' '+(b.facets||[]).join(' ')).join(' ')).join(' ')}`.toLowerCase(),matches=!search||hay.includes(search);const group=el('g',{class:`node ${n.external?'external':''} ${selected?.node===n.id?'selected':''} ${matches?'':'dim'} ${gradeState(nodeGrades(n))}`,tabindex:'0',role:'button','aria-label':`${n.name} ${n.id} ${nodeGrades(n).join(' ')} ${n.external?'明细在 '+n.external:''}`});group.appendChild(el('rect',{x:p.x,y:p.y,width:boxW,height:boxH,stroke:colors[n.segment]||'#b9c8bd'}));group.appendChild(el('rect',{class:'node-bottleneck',x:p.x,y:p.y,width:5,height:boxH,rx:3,opacity:/是|部分/.test(n.bottleneck||'')?'.9':'0'}));group.appendChild(el('text',{class:'node-name',x:p.x+13,y:p.y+19},n.name));group.appendChild(el('text',{class:'node-id',x:p.x+13,y:p.y+34},n.id));const count=n.external?('→ '+n.external):`${n.directCompanies.length}直 / ${n.adjacentCompanies.length}邻`;group.appendChild(el('text',{class:'node-count',x:p.x+boxW-9,y:p.y+50,'text-anchor':'end'},count));if(nodeGrades(n).length)group.appendChild(el('text',{class:'node-grade',x:p.x+13,y:p.y+50},nodeGrades(n).map(shortGrade).join(' · ')));group.addEventListener('click',()=>showNode(n.id));group.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();showNode(n.id)}});g.appendChild(group)}
updateStats();if(selected?.node){const current=nodeById.get(selected.node);if(current)showNodeDetails(current)}}
function updateStats(){const s=DATA.stats,host=document.getElementById('stats');host.replaceChildren();[[s.nodes,'产业节点'],[s.nodes-s.unmappedNodes,'已挂公司节点'],[s.unmappedListedNodes ?? s.unmappedNodes,'待补证节点'],[DATA.edges.length,'显式拓扑边'],[s.gradedNodes,`已标${GRADE_TERM}节点`],[s.gradedEdges,`已标${GRADE_TERM}边`],[s.directAssignments,'直接归属条目'],[s.adjacentAssignments,'相邻条目']].forEach(([value,label])=>{const box=htmlNode('div',undefined,'stat');appendLine(box,'b',value);appendLine(box,'span',label);host.appendChild(box)});const warnings=[],warningHost=document.getElementById('warnings');warningHost.replaceChildren();if(s.unmappedNodes)warnings.push(`${s.unmappedListedNodes ?? s.unmappedNodes} 个可上市节点尚缺公司证据；${s.outOfScopeNodes||0} 个节点为非上市/集团内/上游参照，不计入待补`);if(DATA.orphanEdges.length)warnings.push(`${DATA.orphanEdges.length} 条边引用不存在的节点`);if(DATA.unresolved.length)warnings.push(`${DATA.unresolved.length} 条公司关系或文件路径未解析`);if(warnings.length)warnings.forEach(w=>appendLine(warningHost,'p',w,'warning'));else appendLine(warningHost,'p','未发现构建期孤儿边','badge')}
function companyElement(c,kind){const path='../../../02_knowledge/'+c.path,box=htmlNode('div',undefined,'company');const badge=htmlNode('span',kind==='adjacent'?'相邻':'直接归属',`badge ${kind==='adjacent'?'adj':''}`);box.appendChild(badge);if(!c.businesses&&(c.grades||[]).length)box.appendChild(htmlNode('span',c.grades.map(g=>GRADE_LABELS[g]||g).join(' / '),'badge grade'));const link=htmlNode('a',c.name,'company-link');link.href=path;box.appendChild(link);const small=htmlNode('small',`${c.summary} · ${c.path}`);box.appendChild(small);(c.businesses||[]).forEach(b=>{appendLine(box,'small',`业务：${b.business} (${b.businessId}) · 标记：${(b.facets||[]).map(g=>GRADE_LABELS[g]||g).join(' / ')||'未知'} · 商业化：${b.commercial} · 营收披露：${b.revenue} · 核验：${b.verification} · 截至：${b.asOf}`);const sources=htmlNode('div',undefined,'company-evidence');appendLine(sources,'span','业务证据');(b.evidence||[]).forEach(ref=>{const a=htmlNode('a',ref.label);a.href=ref.href;sources.appendChild(a)});box.appendChild(sources)});const refs=c.businesses?[]:(c.evidence||[]);if(refs.length){const sources=htmlNode('div',undefined,'company-evidence');appendLine(sources,'span','公司卡引用来源');refs.slice(0,2).forEach(ref=>{const item=ref.href?htmlNode('a',ref.label):htmlNode('span',ref.label);if(ref.href)item.href=ref.href;sources.appendChild(item)});box.appendChild(sources)}return box}
function showNode(id){const n=nodeById.get(id);if(!n)return;selected={node:id};render();details.scrollIntoView({block:'nearest'})}
function showNodeDetails(n){const direct=n.directCompanies,adj=n.adjacentCompanies;details.replaceChildren();appendLine(details,'div',`${n.segmentLabel} / 节点`,'eyebrow');appendLine(details,'h2',n.name);appendLine(details,'div',n.id,'mono');appendLine(details,'p',nodeGrades(n).length?`${GRADE_TERM}：${nodeGrades(n).map(g=>GRADE_LABELS[g]||g).join(' / ')}`:`${GRADE_TERM}：未标注（与该维度无关或证据不足）`,'source');appendLine(details,'p',n.bottleneck||'本体未标注瓶颈状态。');if(n.external){const target=(CFG.related||[]).find(r=>r.slug===n.external);appendLine(details,'p','该节点是桥接：明细结构在另一张本体图，本图只保留入口。','source');if(target){const a=document.createElement('a');a.className='jump';a.href='./'+target.output;a.textContent='打开「'+target.title+'」';details.appendChild(a)}else{appendLine(details,'div','目标图未在本页登记（'+n.external+'）。','empty')}}
appendLine(details,'h3','定义来源');appendLine(details,'p',n.source||'未注明','source');appendLine(details,'h3','结构信息');const upstream=appendLine(details,'p');appendLine(upstream,'small','上游文本：');upstream.appendChild(document.createTextNode(n.upstreamText||'—'));const downstream=appendLine(details,'p');appendLine(downstream,'small','下游文本：');downstream.appendChild(document.createTextNode(n.downstreamText||'—'));appendLine(details,'h3',`直接归属公司 · ${direct.length}`);if(direct.length)direct.forEach(c=>details.appendChild(companyElement(c,'direct')));else appendLine(details,'div','暂未映射直接业务公司。','empty');appendLine(details,'h3',`相邻公司 · ${adj.length}`);if(adj.length)adj.forEach(c=>details.appendChild(companyElement(c,'adjacent')));else appendLine(details,'div','暂未映射相邻公司。','empty')}
function showEdge(e){selected={edge:e};render();const from=nodeById.get(e.from),to=nodeById.get(e.to);details.replaceChildren();appendLine(details,'div',`有向关系 / ${e.confidence} confidence`,'eyebrow');appendLine(details,'h2',RELATION_LABELS[e.relation]||e.relation);appendLine(details,'p',from?.name||e.from,'mono');appendLine(details,'p',`↓ ${e.relation}`);appendLine(details,'p',to?.name||e.to,'mono');appendLine(details,'h3','判读边界');appendLine(details,'p',e.relation==='feeds'?'候选产业传导边；仍需事件、订单和收入证据验证，不能仅凭结构断言受益。':e.relation==='processed_into'?'工艺产出关系，不等同于公司实际营收或订单。':'结构关系；不自动推出投资结论。');appendLine(details,'p',edgeGrades(e).length?`${GRADE_TERM}：${edgeGrades(e).map(g=>GRADE_LABELS[g]||g).join(' / ')}（仅在这些取值下成立）`:`${GRADE_TERM}：未限定（对全部取值成立，或证据不足）`,'source');appendLine(details,'p',`置信度：${e.confidence}。低置信边以虚线显示。`,'source');if(e.as_of)appendLine(details,'p',`证据日期：${e.as_of}`,'source');if(Array.isArray(e.source_refs)){appendLine(details,'h3','关系来源');e.source_refs.forEach(ref=>appendLine(details,'p',ref,'source'))}}
document.getElementById('search').addEventListener('input',e=>{search=e.target.value.trim().toLowerCase();render()});document.getElementById('clear').onclick=()=>{search='';document.getElementById('search').value='';enabled=new Set(SEGMENTS);relationFilter=new Set(DATA.edges.map(e=>e.relation));gradeFocus=null;document.querySelectorAll('#segments .chip,#relations .chip').forEach(b=>b.setAttribute('aria-pressed','true'));document.querySelectorAll('#grades .chip').forEach(b=>b.setAttribute('aria-pressed','false'));selected=null;resetDetails();render()};
document.getElementById('gradeAxisLabel').textContent=GRADE_TERM;
document.querySelectorAll('.gradeTermInline').forEach(x=>x.textContent=GRADE_TERM);
document.getElementById('zoomIn').onclick=()=>{zoom=Math.min(1.5,zoom+.1);render()};document.getElementById('zoomOut').onclick=()=>{zoom=Math.max(.65,zoom-.1);render()};document.getElementById('zoomReset').onclick=()=>{zoom=1;render()};buildFilters();renderRelated();renderHeatPaths();if(DATA.nodes.some(n=>n.external))document.getElementById('externalLegend').hidden=false;resetDetails();render();
})();
</script>
</body></html>'''


def write_html(data: dict, config: dict) -> None:
    if not re.fullmatch(r"[a-z0-9-]+\.html", config["output"]):
        raise ValueError(f"unsafe output name: {config['output']}")
    output = DASHBOARDS / config["output"]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    meta = dict(config["index_meta"], date=data["builtAt"][:10], region=["A股"])
    html = (HTML_TEMPLATE.replace("__DATA__", payload)
            .replace("__INDEX_META__", json.dumps(meta, ensure_ascii=False))
            .replace("__TITLE__", config["title"])
            .replace("__SUBTITLE__", config["subtitle"])
            .replace("__GRAPH_ARIA__", config["graph_aria"])
            .replace("__PLACEHOLDER__", config["search_placeholder"])
            .replace("__GRADE_HINT__", config["grade_hint"])
            .replace("__SOURCE_CARD__", config["concept"].rsplit("/", 1)[-1])
            .replace("__COMPANY_SOURCE__", "company_cards（公司卡）" if config.get("company_source") == "company_cards" else "relations.jsonl")
            .replace("__UPDATED__", str(data["updated"]))
            .replace("__BUILT_AT__", str(data["builtAt"])))
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{config['output']}.", suffix=".tmp", dir=output.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(html)
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, output)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def build(slug: str) -> int:
    config = ONTOLOGIES[slug]
    if not (ROOT / config["concept"]).exists():
        print(f"Missing ontology source: {config['concept']}", file=sys.stderr)
        return 1
    if config.get("company_source") != "company_cards" and not RELATIONS.exists():
        print(f"Missing generated relations: {RELATIONS}; run scripts/gen_relations.py", file=sys.stderr)
        return 1
    data = build_data(config)
    data["builtAt"] = __import__("datetime").datetime.now().astimezone().isoformat(timespec="minutes")
    write_html(data, config)
    print(f"[{slug}] Nodes: {data['stats']['nodes']}; edges: {data['stats']['edges']}; "
          f"direct: {data['stats']['directAssignments']}; adjacent: {data['stats']['adjacentAssignments']}")
    print(f"[{slug}] Orphan edges: {len(data['orphanEdges'])}; unresolved company links: {len(data['unresolved'])}")
    pending = candidate_companies(config)
    if pending:
        print(f"[{slug}] {len(pending)} company cards name this subject in industry but declare no chain node:")
        for item in pending:
            print(f"[{slug}]   {item['name']} ({item['path']}): {item['industry']}")
    print(f"[{slug}] Output: {DASHBOARDS / config['output']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build an INVESTRAG ontology viewer.")
    parser.add_argument("--ontology", default="pcb", choices=sorted(ONTOLOGIES),
                        help="Ontology slug to build (default: pcb)")
    parser.add_argument("--coverage", action="store_true", help="Print a read-only coverage manifest for all ontologies")
    args = parser.parse_args(argv)
    if args.coverage:
        print(json.dumps(coverage_manifest(), ensure_ascii=False, indent=2))
        return 0
    return build(args.ontology)


if __name__ == "__main__":
    raise SystemExit(main())
