#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Recent Douyin content classification and summary service.

The dashboard keeps video metadata in SQLite and extraction output on disk. This
module joins those two sources without adding columns to the monitor database.
Summaries are cached next to each video's transcript so that opening the
 dashboard does not repeatedly call the LLM.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from scripts.content_extractor import ContentExtractor
from scripts.dashboard_db import DashboardDatabase

_SHANGHAI = ZoneInfo("Asia/Shanghai")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "0.0.0.0"})


def _is_loopback_endpoint(url: str) -> bool:
    """Whether url points at this machine, where env proxies must not apply."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    return host.strip("[]").lower() in _LOOPBACK_HOSTS
_CACHE_VERSION = 3
_SUPPORTED_HOURS = frozenset({24, 48, 72})
_ASR_TAG_RE = re.compile(r"<\|[^|]*\|>")
_HASHTAG_RE = re.compile(r"#[^\s#，。！？；：,!?;:]+")
_SPACE_RE = re.compile(r"\s+")
_SENTENCE_RE = re.compile(r"[^。！？!?；;]+[。！？!?；;]?", re.UNICODE)
_CODE_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_MAX_POINTS = 2
_MAX_ENTITIES = 6
_SIGNAL_VALUES = ("偏多", "偏空", "中性", "风险")

_ANALYSIS_PROMPT = (
    "你是投资与技术研究助理。阅读用户提供的抖音口播文本，输出一个严格的 JSON 对象，"
    "不要输出解释、前后缀或代码块标记。JSON 字段："
    '{"verdict": "一句话核心结论，不超过40字，点明对市场、板块或方向的含义", '
    '"points": ["关键信息，保留具体数据、公司或技术指标，最多2条"], '
    '"entities": ["涉及的公司、产品或产业环节名称"], '
    '"signal": "偏多|偏空|中性|风险，其中一个"}。'
    "如果文本是歌词、纯闲聊或完全不含投资与技术信息，"
    "verdict 写「内容不含投资信息」，points 返回空数组，signal 返回「中性」。"
)

ANALYSIS_FIELDS = ("verdict", "points", "entities", "signal")

_DIGEST_VERSION = 2
_MIN_DIGEST_ITEMS = 3
_DIGEST_KEEP_FILES = 40
# A digest is keyed by its input items, so an unchanged window would otherwise
# keep replaying a days-old summary. Expire it so the panel always reflects a
# recent generation.
_DIGEST_TTL_HOURS = 6.0
_STRENGTH_VALUES = ("高", "中", "低")

_MATURITY_VALUES = ("商用", "导入期", "概念期")

_AI_DIGEST_PROMPT = (
    "你是科技产业研究负责人。用户会给出同一时间窗内多条 AI 技术相关内容的结构化分析，"
    "请归纳成一份 AI 技术综述，输出严格的 JSON 对象，不要输出解释、前后缀或代码块标记。字段："
    '{"progress": "技术进展综述，120到200字，说明本期主要技术变化及其含义", '
    '"directions": [{"domain": "子领域名称", "strength": "高或中或低", '
    '"maturity": "商用或导入期或概念期", "view": "该方向的技术判断，60到120字", '
    '"watch": ["需要跟踪验证的技术或产业节点"]}], '
    '"investment_link": "技术进展对A股投资方向的映射，80到150字", '
    '"confidence": "高或中或低"}。'
    "directions 最多5个，domain 只能使用输入中出现过的子领域名称。"
)

_DIGEST_PROMPT = (
    "你是A股投资研究负责人。用户会给出同一时间窗内多条内容的结构化分析，"
    "请归纳成一份投资综述，输出严格的 JSON 对象，不要输出解释、前后缀或代码块标记。字段："
    '{"market": "市场行情判断，120到200字，说明资金主线、情绪与关键变量", '
    '"directions": [{"topic": "方向名称", "strength": "高或中或低", '
    '"view": "该方向的判断，60到120字", "catalysts": ["催化因素"], "risks": ["风险因素"]}], '
    '"strategy": ["策略要点，2到4条"], '
    '"divergence": "内容之间的分歧点与主要风险，80到150字", '
    '"confidence": "高或中或低"}。'
    "directions 按重要性排序，最多6个，topic 只能使用输入中出现过的方向名称。"
    "只做研究判断，不要给出具体买卖指令或仓位建议。"
)

DEFAULT_CATEGORY_DATA: dict[str, Any] = {
    "version": 1,
    "forms": [
        {
            "id": "deep_report",
            "label": "深度研报",
            "priority": 100,
            "keywords": [
                "深度", "拆解", "详解", "产业链", "供需", "TAM", "估值",
                "财报分析", "中报点评", "订单",
            ],
        },
        {
            "id": "technical",
            "label": "技术解析",
            "priority": 90,
            "keywords": [
                "技术路线", "原理", "架构", "部署", "参数", "性能", "协议",
                "芯片设计", "算法", "技术", "工艺", "制程", "规格", "良率", "量产",
            ],
        },
        {
            "id": "flash",
            "label": "快讯资讯",
            "priority": 80,
            "keywords": [
                "快讯", "盘前", "盘中", "夜盘", "涨停", "解禁", "发布", "公告",
                "消息", "异动", "最新", "提醒", "要点", "前瞻", "盘点", "现场",
                "展会", "涨价", "提价", "复盘", "回顾", "午评", "收评",
            ],
        },
        {
            "id": "opinion",
            "label": "观点策略",
            "priority": 70,
            "keywords": [
                "观点", "逻辑", "预期", "风险", "机会", "怎么看", "复盘", "策略", "研判",
                "思维", "认知", "方法", "本质", "道理", "感悟", "思考", "心得",
                "如果", "为什么", "该不该", "会不会", "能不能", "聊聊", "说说",
            ],
        },
        {"id": "other", "label": "其他", "priority": 0, "keywords": []},
    ],
    "topics": [
        {
            "id": "ai_compute",
            "label": "AI算力",
            "priority": 100,
            "keywords": [
                "AI", "人工智能", "大模型", "LLM", "Agent", "智能体", "算力",
                "服务器", "GPU", "英伟达", "摩尔线程",
            ],
        },
        {
            "id": "optical",
            "label": "光通信/CPO",
            "priority": 95,
            "keywords": [
                "光模块", "光通信", "CPO", "硅光", "OCS", "光交换机", "Lumentum",
                "中际旭创", "剑桥科技",
            ],
        },
        {
            "id": "semiconductor",
            "label": "半导体/设备",
            "priority": 90,
            "keywords": [
                "半导体", "芯片", "晶圆", "设备", "洁净室", "TEC", "热电", "封装", "材料",
            ],
        },
        {
            "id": "pcb_material",
            "label": "PCB/高速材料",
            "priority": 85,
            "keywords": [
                "PCB", "CCL", "覆铜板", "铜箔", "PTFE", "电子布", "高速材料", "高速铜箔",
            ],
        },
        {
            "id": "macro",
            "label": "宏观/利率",
            "priority": 80,
            "keywords": [
                "美联储", "利率", "降息", "加息", "日元", "美元", "汇率", "宏观", "通胀",
            ],
        },
        {
            "id": "finance",
            "label": "个股/财报",
            "priority": 75,
            "keywords": [
                "股票", "个股", "财报", "营收", "净利润", "毛利率", "估值", "PE",
                "订单", "公司", "业绩", "预增", "扭亏", "分红", "回购", "减持", "解禁", "龙头",
            ],
        },
        {
            "id": "energy",
            "label": "新能源/储能",
            "priority": 70,
            "keywords": [
                "新能源", "储能", "光伏", "锂电", "电池", "风电", "装机", "组件", "硅料", "逆变器",
            ],
        },
        {
            "id": "consumer_tech",
            "label": "消费电子",
            "priority": 65,
            "keywords": [
                "消费电子", "手机", "iPhone", "折叠屏", "鸿蒙", "耳机", "平板",
                "眼镜", "PC", "电脑", "数码", "可穿戴", "汽车电子",
            ],
        },
        {
            "id": "commodity",
            "label": "大宗/有色",
            "priority": 60,
            "keywords": [
                "黄金", "白银", "贵金属", "原油", "石油", "铜", "铝", "硫磺",
                "大宗商品", "煤炭", "天然气", "稀土", "化工品", "锂矿", "小金属",
            ],
        },
        {"id": "other", "label": "其他", "priority": 0, "keywords": []},
    ],
    "ai_domains": [
        {
            "id": "ai_model",
            "label": "模型与算法",
            "priority": 100,
            "keywords": [
                "大模型", "模型", "算法", "训练", "推理", "蒸馏", "多模态", "世界模型",
                "Agent", "智能体", "RAG", "微调", "DeepSeek", "GPT", "Claude", "Gemini",
                "参数规模", "开源模型", "语料",
            ],
        },
        {
            "id": "ai_hardware",
            "label": "算力与硬件",
            "priority": 90,
            "keywords": [
                "算力", "GPU", "英伟达", "芯片", "服务器", "数据中心", "光模块", "CPO",
                "液冷", "集群", "摩尔线程", "寒武纪", "TPU", "高速互联", "带宽",
                "交换机", "HBM", "先进封装",
            ],
        },
        {
            "id": "ai_app",
            "label": "AI 应用与工具",
            "priority": 80,
            "keywords": [
                "AI应用", "AI工具", "Copilot", "AI编程", "AI写作", "AI绘画", "AI视频",
                "AI办公", "AI搜索", "AI助手", "AI营销", "AI辅助", "落地场景", "商业化",
                "AI手机", "AI眼镜", "具身智能", "机器人",
            ],
        },
        {"id": "ai_other", "label": "其他 AI 资讯", "priority": 0, "keywords": []},
    ],
}


class SummaryConfigError(ValueError):
    """Raised when the editable category configuration is invalid."""


class LLMUnavailable(RuntimeError):
    """Raised when the remote summary provider cannot return a summary."""


@dataclass(frozen=True, slots=True)
class CategoryRule:
    id: str
    label: str
    priority: int
    keywords: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "priority": self.priority,
            "keywords": list(self.keywords),
        }


@dataclass(frozen=True, slots=True)
class CategoryConfig:
    version: int
    forms: tuple[CategoryRule, ...]
    topics: tuple[CategoryRule, ...]
    ai_domains: tuple[CategoryRule, ...] = ()

    @classmethod
    def from_dict(cls, payload: object) -> "CategoryConfig":
        if not isinstance(payload, dict):
            raise SummaryConfigError("分类配置必须是 JSON 对象")
        version = payload.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise SummaryConfigError("分类配置 version 必须是正整数")
        forms = _parse_rules(payload.get("forms"), "forms")
        topics = _parse_rules(payload.get("topics"), "topics")
        raw_domains = payload.get("ai_domains") or DEFAULT_CATEGORY_DATA["ai_domains"]
        ai_domains = _parse_rules(raw_domains, "ai_domains")
        if not any(rule.id == "other" for rule in forms):
            raise SummaryConfigError("forms 必须包含 other 分类")
        if not any(rule.id == "other" for rule in topics):
            raise SummaryConfigError("topics 必须包含 other 分类")
        return cls(version=version, forms=tuple(forms), topics=tuple(topics), ai_domains=tuple(ai_domains))

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "forms": [rule.to_dict() for rule in self.forms],
            "topics": [rule.to_dict() for rule in self.topics],
            "ai_domains": [rule.to_dict() for rule in self.ai_domains],
        }


def _parse_rules(value: object, field: str) -> list[CategoryRule]:
    if not isinstance(value, list) or not value:
        raise SummaryConfigError(f"分类配置 {field} 必须是非空数组")
    rules: list[CategoryRule] = []
    seen_ids: set[str] = set()
    for index, raw in enumerate(value):
        if not isinstance(raw, dict):
            raise SummaryConfigError(f"{field}[{index}] 必须是对象")
        rule_id = raw.get("id")
        label = raw.get("label")
        priority = raw.get("priority", 0)
        keywords = raw.get("keywords", [])
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise SummaryConfigError(f"{field}[{index}].id 无效")
        if rule_id in seen_ids:
            raise SummaryConfigError(f"{field} 存在重复 id: {rule_id}")
        if not isinstance(label, str) or not label.strip():
            raise SummaryConfigError(f"{field}[{index}].label 无效")
        if not isinstance(priority, int) or isinstance(priority, bool):
            raise SummaryConfigError(f"{field}[{index}].priority 必须是整数")
        if not isinstance(keywords, list) or not all(isinstance(item, str) and item.strip() for item in keywords):
            raise SummaryConfigError(f"{field}[{index}].keywords 必须是非空字符串数组")
        cleaned_keywords = tuple(dict.fromkeys(item.strip() for item in keywords))
        rules.append(CategoryRule(rule_id, label.strip(), priority, cleaned_keywords))
        seen_ids.add(rule_id)
    return rules


def _default_config() -> CategoryConfig:
    return CategoryConfig.from_dict(DEFAULT_CATEGORY_DATA)


def _config_path(project_root: Path) -> Path:
    return Path(project_root) / "config" / "content_categories.json"


def load_summary_config(project_root: Path) -> CategoryConfig:
    """Load the editable config, creating the default file when absent."""
    path = _config_path(project_root)
    if not path.exists():
        config = _default_config()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            # A read-only deployment can still use the built-in defaults.
            return config
        return config
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SummaryConfigError(f"无法读取分类配置: {path}") from exc
    return CategoryConfig.from_dict(payload)


def _normalize(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return _SPACE_RE.sub(" ", value.casefold().strip())


def _rule_match(rule: CategoryRule, title: str, transcript: str, tags: list[str]) -> dict[str, Any]:
    fields = (
        ("title", _normalize(title), 3),
        ("tags", _normalize(" ".join(tags)), 2),
        ("transcript", _normalize(transcript), 1),
    )
    score = 0
    matched: list[str] = []
    weighted_hits = 0
    for keyword in rule.keywords:
        normalized_keyword = _normalize(keyword)
        if not normalized_keyword:
            continue
        for _field_name, field_text, weight in fields:
            if normalized_keyword in field_text:
                score += weight
                weighted_hits += weight
                matched.append(keyword)
                break
    matched = list(dict.fromkeys(matched))
    return {"score": score, "weighted_hits": weighted_hits, "matched_keywords": matched}


def _pick_rule(rules: tuple[CategoryRule, ...], title: str, transcript: str, tags: list[str]) -> tuple[CategoryRule, dict[str, Any]] | None:
    candidates: list[tuple[tuple[int, int, int, int], CategoryRule, dict[str, Any]]] = []
    for index, rule in enumerate(rules):
        if rule.id == "other":
            continue
        match = _rule_match(rule, title, transcript, tags)
        if match["matched_keywords"]:
            longest = max((len(item) for item in match["matched_keywords"]), default=0)
            # Priority is the product-level tie breaker; scores make repeated
            # title/tag hits useful without making a low-priority class win.
            key = (rule.priority, match["weighted_hits"], longest, -index)
            candidates.append((key, rule, match))
    if not candidates:
        return None
    _key, rule, match = max(candidates, key=lambda item: item[0])
    return rule, match


def _pick_topics(rules: tuple[CategoryRule, ...], title: str, transcript: str, tags: list[str]) -> list[tuple[CategoryRule, dict[str, Any]]]:
    candidates: list[tuple[tuple[int, int, int, int], CategoryRule, dict[str, Any]]] = []
    for index, rule in enumerate(rules):
        if rule.id == "other":
            continue
        match = _rule_match(rule, title, transcript, tags)
        if match["matched_keywords"]:
            longest = max((len(item) for item in match["matched_keywords"]), default=0)
            key = (match["weighted_hits"], rule.priority, longest, -index)
            candidates.append((key, rule, match))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [(rule, match) for _key, rule, match in candidates[:2]]


def _infer_form(
    config: CategoryConfig, title: str, transcript: str
) -> CategoryRule:
    """Pick a form by content shape when no keyword matched.

    Long transcripts read as research notes, mid-length as commentary and short
    items as flashes; items with no text at all stay in 其他.
    """
    text = f"{title} {transcript}".strip()
    if not text:
        return next(rule for rule in config.forms if rule.id == "other")
    length = len(_clean_text(transcript)) or len(_clean_text(title))
    if length >= 500:
        order = ("deep_report", "opinion", "flash")
    elif length >= 150:
        order = ("opinion", "flash", "deep_report")
    else:
        order = ("flash", "opinion", "deep_report")
    for wanted in order:
        rule = next((item for item in config.forms if item.id == wanted), None)
        if rule is not None:
            return rule
    return next(rule for rule in config.forms if rule.id == "other")


def classify_video(
    title: str,
    transcript: str | None,
    blogger_tags: list[str] | None,
    config: CategoryConfig,
) -> dict[str, Any]:
    """Classify one video by content form and investment/technology topics."""
    clean_title = title if isinstance(title, str) else ""
    clean_transcript = transcript if isinstance(transcript, str) else ""
    clean_tags = [item for item in (blogger_tags or []) if isinstance(item, str)]
    form_match = _pick_rule(config.forms, clean_title, clean_transcript, clean_tags)
    if form_match is None:
        form_rule = _infer_form(config, clean_title, clean_transcript)
        form_payload = {"id": form_rule.id, "label": form_rule.label, "matched_keywords": []}
    else:
        form_rule, match = form_match
        form_payload = {
            "id": form_rule.id,
            "label": form_rule.label,
            "matched_keywords": match["matched_keywords"],
        }

    topic_matches = _pick_topics(config.topics, clean_title, clean_transcript, clean_tags)
    if topic_matches:
        topics = [
            {
                "id": rule.id,
                "label": rule.label,
                "matched_keywords": match["matched_keywords"],
            }
            for rule, match in topic_matches
        ]
    else:
        other = next(rule for rule in config.topics if rule.id == "other")
        topics = [{"id": other.id, "label": other.label, "matched_keywords": []}]
    return {
        "form": form_payload,
        "topics": topics,
        "is_extracted": bool(clean_transcript.strip()),
    }


def _clean_text(text: str) -> str:
    text = _ASR_TAG_RE.sub("", text)
    text = _HASHTAG_RE.sub("", text)
    return _SPACE_RE.sub(" ", text).strip()


def extract_snippet(text: str | None, max_chars: int = 200) -> str:
    """Return a readable local fallback snippet from extracted text."""
    if not isinstance(text, str) or not text.strip() or max_chars <= 0:
        return ""
    clean = _clean_text(text)
    if not clean:
        return ""
    sentences = [item.strip() for item in _SENTENCE_RE.findall(clean) if item.strip()]
    result = ""
    for sentence in sentences:
        candidate = f"{result}{sentence}" if result else sentence
        if len(candidate) > max_chars:
            break
        result = candidate
    if not result:
        result = clean[:max_chars]
    if len(clean) > len(result):
        result = result[:max_chars].rstrip() + "…"
    return result


def _clean_points(value: object) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    points: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        cleaned = _clean_text(item)[:120]
        if cleaned:
            points.append(cleaned)
    return points[:_MAX_POINTS]


def _clean_entities(value: object) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    entities: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        cleaned = _clean_text(item)[:24]
        if cleaned and cleaned not in entities:
            entities.append(cleaned)
    return entities[:_MAX_ENTITIES]


def _clean_signal(value: object) -> str:
    if isinstance(value, str):
        for signal in _SIGNAL_VALUES:
            if signal in value:
                return signal
    return "中性"


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    return _CODE_FENCE_RE.sub("", stripped).strip()


def parse_analysis(content: object) -> dict[str, Any] | None:
    """Parse the model's structured analysis, tolerating code fences and prose."""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        return None
    text = _strip_code_fence(content)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    verdict = payload.get("verdict")
    if not isinstance(verdict, str) or not verdict.strip():
        return None
    return {
        "verdict": _clean_text(verdict)[:120],
        "points": _clean_points(payload.get("points")),
        "entities": _clean_entities(payload.get("entities")),
        "signal": _clean_signal(payload.get("signal")),
    }


def local_analysis(text: str | None, *, fallback_label: str = "尚未提取口播文本") -> dict[str, Any]:
    """Local fallback used when the LLM is unavailable."""
    snippet = extract_snippet(text, 200)
    return {
        "verdict": snippet or fallback_label,
        "points": [],
        "entities": [],
        "signal": "中性",
    }


def _clean_text_list(value: object, limit: int, max_chars: int) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        cleaned = _clean_text(item)[:max_chars]
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out[:limit]


def _clean_level(value: object, allowed: tuple[str, ...] = _STRENGTH_VALUES) -> str:
    if isinstance(value, str):
        for level in allowed:
            if level in value:
                return level
    return allowed[len(allowed) // 2]


def parse_digest(content: object) -> dict[str, Any] | None:
    """Parse the aggregate investment digest, tolerating fences and prose."""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        return None
    text = _strip_code_fence(content)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    market = payload.get("market")
    if not isinstance(market, str) or not market.strip():
        return None

    directions: list[dict[str, Any]] = []
    raw_directions = payload.get("directions")
    if isinstance(raw_directions, list):
        for raw in raw_directions:
            if not isinstance(raw, dict):
                continue
            topic = raw.get("topic")
            if not isinstance(topic, str) or not topic.strip():
                continue
            view = raw.get("view")
            directions.append(
                {
                    "topic": _clean_text(topic)[:24],
                    "strength": _clean_level(raw.get("strength")),
                    "view": _clean_text(view)[:220] if isinstance(view, str) else "",
                    "catalysts": _clean_text_list(raw.get("catalysts"), 4, 60),
                    "risks": _clean_text_list(raw.get("risks"), 4, 60),
                }
            )
    divergence = payload.get("divergence")
    return {
        "market": _clean_text(market)[:400],
        "directions": directions[:6],
        "strategy": _clean_text_list(payload.get("strategy"), 4, 130),
        "divergence": _clean_text(divergence)[:300] if isinstance(divergence, str) else "",
        "confidence": _clean_level(payload.get("confidence")),
    }


def parse_ai_digest(content: object) -> dict[str, Any] | None:
    """Parse the aggregate AI technology digest."""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        return None
    text = _strip_code_fence(content)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    progress = payload.get("progress")
    if not isinstance(progress, str) or not progress.strip():
        return None

    directions: list[dict[str, Any]] = []
    raw_directions = payload.get("directions")
    if isinstance(raw_directions, list):
        for raw in raw_directions:
            if not isinstance(raw, dict):
                continue
            domain = raw.get("domain")
            if not isinstance(domain, str) or not domain.strip():
                continue
            view = raw.get("view")
            directions.append(
                {
                    "domain": _clean_text(domain)[:24],
                    "strength": _clean_level(raw.get("strength")),
                    "maturity": _clean_level(raw.get("maturity"), _MATURITY_VALUES),
                    "view": _clean_text(view)[:220] if isinstance(view, str) else "",
                    "watch": _clean_text_list(raw.get("watch"), 4, 70),
                }
            )
    link = payload.get("investment_link")
    return {
        "progress": _clean_text(progress)[:400],
        "directions": directions[:5],
        "investment_link": _clean_text(link)[:300] if isinstance(link, str) else "",
        "confidence": _clean_level(payload.get("confidence")),
    }


class DashScopeSummaryClient:
    """Requests client for any OpenAI-compatible chat completions API."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "qwen-plus",
        endpoint: str = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        base_url: str | None = None,
        timeout: float = 120.0,
        digest_timeout: float | None = None,
        session: Any = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.endpoint = self._normalize_endpoint(base_url or endpoint)
        self.timeout = timeout
        self.digest_timeout = digest_timeout if digest_timeout is not None else timeout
        if session is not None:
            self.session = session
        elif _is_loopback_endpoint(self.endpoint):
            # A gateway on loopback must be reached directly. Hosted/agent shells
            # often export HTTP_PROXY for their own broker, and inheriting it
            # sends loopback traffic to a proxy that cannot serve it.
            local_session = requests.Session()
            local_session.trust_env = False
            self.session = local_session
        else:
            self.session = requests

    @staticmethod
    def _normalize_endpoint(url: str) -> str:
        endpoint = url.rstrip("/")
        if endpoint.endswith("/chat/completions"):
            return endpoint
        if endpoint.endswith("/v1"):
            return endpoint + "/chat/completions"
        return endpoint + "/v1/chat/completions"

    def _chat(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int,
        temperature: float,
        timeout: float | None = None,
    ) -> object:
        if not self.api_key:
            raise LLMUnavailable("LLM_API_KEY 或 DASHSCOPE_API_KEY 未配置")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            response = self.session.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=timeout or self.timeout,
            )
        except Exception as exc:
            raise LLMUnavailable(f"请求失败: {exc}") from exc
        if getattr(response, "status_code", 500) >= 400:
            raise LLMUnavailable(f"服务返回 HTTP {response.status_code}")
        try:
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMUnavailable("服务返回格式无效") from exc

    def analyze(self, text: str) -> dict[str, Any]:
        source = _clean_text(text)[:4000]
        if not source:
            raise LLMUnavailable("没有可供分析的文本")
        content = self._chat(_ANALYSIS_PROMPT, source, max_tokens=400, temperature=0.2)
        parsed = parse_analysis(content)
        if parsed is None:
            raise LLMUnavailable("模型未返回可解析的结构化结果")
        return parsed

    def digest(self, text: str) -> dict[str, Any]:
        source = _clean_text(text)[:12000]
        if not source:
            raise LLMUnavailable("没有可供综述的内容")
        content = self._chat(
            _DIGEST_PROMPT,
            source,
            max_tokens=1500,
            temperature=0.3,
            timeout=self.digest_timeout,
        )
        parsed = parse_digest(content)
        if parsed is None:
            raise LLMUnavailable("模型未返回可解析的综述结果")
        return parsed

    def ai_digest(self, text: str) -> dict[str, Any]:
        source = _clean_text(text)[:12000]
        if not source:
            raise LLMUnavailable("没有可供综述的内容")
        content = self._chat(
            _AI_DIGEST_PROMPT,
            source,
            max_tokens=1200,
            temperature=0.3,
            timeout=self.digest_timeout,
        )
        parsed = parse_ai_digest(content)
        if parsed is None:
            raise LLMUnavailable("模型未返回可解析的技术综述结果")
        return parsed


def _now_iso() -> str:
    return datetime.now(tz=_SHANGHAI).isoformat(timespec="seconds")


def _digest_age_hours(generated_at: Any) -> float | None:
    """Hours elapsed since a digest was generated; None when unparseable."""
    if not isinstance(generated_at, str) or not generated_at.strip():
        return None
    try:
        stamp = datetime.fromisoformat(generated_at.strip())
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=_SHANGHAI)
    return (datetime.now(tz=_SHANGHAI) - stamp).total_seconds() / 3600


def _item_hash(video: dict[str, Any], transcript: str | None) -> str:
    # Taxonomy edits never affect the model analysis, so rules are deliberately
    # excluded: retuning categories must not invalidate per-item caches.
    payload = {
        "cache_version": _CACHE_VERSION,
        "title": video.get("title", ""),
        "tags": video.get("blogger_tags", []),
        "transcript": transcript or "",
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def classify_ai(
    title: str,
    transcript: str | None,
    blogger_tags: list[str] | None,
    topics: list[dict[str, Any]] | None,
    config: CategoryConfig,
) -> list[dict[str, Any]]:
    """Return AI sub-domains for one item; an empty list means "not AI related".

    An item counts as AI related when a sub-domain keyword matches or when its
    topics already include the AI compute topic.
    """
    clean_title = title if isinstance(title, str) else ""
    clean_transcript = transcript if isinstance(transcript, str) else ""
    clean_tags = [item for item in (blogger_tags or []) if isinstance(item, str)]
    matches: list[tuple[tuple[int, int, int, int], CategoryRule, dict[str, Any]]] = []
    for index, rule in enumerate(config.ai_domains):
        if not rule.keywords:
            continue
        match = _rule_match(rule, clean_title, clean_transcript, clean_tags)
        if not match["matched_keywords"]:
            continue
        longest = max((len(item) for item in match["matched_keywords"]), default=0)
        key = (match["weighted_hits"], rule.priority, longest, -index)
        matches.append((key, rule, match))
    matches.sort(key=lambda item: item[0], reverse=True)
    if matches:
        return [
            {"id": rule.id, "label": rule.label, "matched_keywords": match["matched_keywords"]}
            for _key, rule, match in matches
        ]
    topic_ids = {str(topic.get("id", "")) for topic in (topics or []) if isinstance(topic, dict)}
    if "ai_compute" in topic_ids:
        fallback = next(
            (rule for rule in config.ai_domains if not rule.keywords),
            CategoryRule("ai_other", "其他 AI 资讯", 0, ()),
        )
        return [{"id": fallback.id, "label": fallback.label, "matched_keywords": []}]
    return []


class ContentSummaryService:
    """Build recent content summaries from the DB and extraction directory."""

    def __init__(
        self,
        database: DashboardDatabase,
        extractor: ContentExtractor,
        config: CategoryConfig,
        *,
        llm_client: DashScopeSummaryClient | None = None,
        max_workers: int = 4,
        digest_dir: Path | None = None,
    ) -> None:
        self.database = database
        self.extractor = extractor
        self.config = config
        self.llm_client = llm_client
        self.max_workers = max(1, max_workers)
        self.extracted_dir = Path(extractor.output_dir)
        self.digest_dir = (
            Path(digest_dir) if digest_dir else self.extracted_dir.parent / "summary_digest"
        )

    def categories(self) -> dict[str, Any]:
        return self.config.to_dict()

    def _cache_path(self, video_id: str) -> Path:
        return self.extracted_dir / video_id / "summary.json"

    def _read_cache(self, video_id: str, expected_hash: str) -> dict[str, Any] | None:
        path = self._cache_path(video_id)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        if payload.get("version") != _CACHE_VERSION or payload.get("video_id") != video_id:
            return None
        if payload.get("input_sha256") != expected_hash:
            return None
        if not isinstance(payload.get("verdict"), str) or not payload["verdict"].strip():
            return None
        return payload

    def _write_cache(self, video_id: str, payload: dict[str, Any]) -> None:
        path = self._cache_path(video_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, prefix=".summary-", suffix=".tmp", delete=False
            ) as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                temp_name = handle.name
            Path(temp_name).replace(path)
        finally:
            if temp_name:
                try:
                    Path(temp_name).unlink(missing_ok=True)
                except OSError:
                    pass

    def _summarize_one(
        self, video: dict[str, Any], *, force: bool = False, allow_llm: bool = True
    ) -> dict[str, Any]:
        video_id = str(video.get("video_id", ""))
        transcript = self.extractor.get_transcript(video_id)
        classified = classify_video(
            str(video.get("title", "")), transcript, video.get("blogger_tags", []), self.config
        )
        content_hash = _item_hash(video, transcript)
        cached = None if force else self._read_cache(video_id, content_hash)
        llm_error: str | None = None
        if cached is not None:
            analysis = {
                "verdict": str(cached.get("verdict", "")),
                "points": _clean_points(cached.get("points")),
                "entities": _clean_entities(cached.get("entities")),
                "signal": _clean_signal(cached.get("signal")),
            }
            source = str(cached.get("source", "local"))
            status = str(cached.get("status", "ok"))
        else:
            local_text = transcript or str(video.get("title", ""))
            analysis = local_analysis(local_text)
            source = "local"
            status = "degraded"
            if allow_llm and self.llm_client is not None and transcript:
                try:
                    analysis = self.llm_client.analyze(transcript)
                    source = "llm"
                    status = "ok"
                except LLMUnavailable as exc:
                    llm_error = str(exc)[:240]
            if source == "llm":
                # Only successful analyses are cached so a later run can retry
                # degraded items once the model is reachable again.
                payload = {
                    "version": _CACHE_VERSION,
                    "video_id": video_id,
                    "input_sha256": content_hash,
                    **analysis,
                    "source": source,
                    "model": getattr(self.llm_client, "model", None),
                    "status": status,
                    "generated_at": _now_iso(),
                    "error": None,
                }
                try:
                    self._write_cache(video_id, payload)
                except OSError:
                    # A read-only extraction directory should not break the panel.
                    pass
        ai_domains = classify_ai(
            str(video.get("title", "")),
            transcript,
            video.get("blogger_tags", []),
            classified["topics"],
            self.config,
        )
        item = {
            "video_id": video_id,
            "blogger_id": video.get("blogger_id", ""),
            "blogger_alias": video.get("blogger_alias", "未知博主"),
            "blogger_tags": video.get("blogger_tags", []),
            "title": video.get("title", ""),
            "create_time": video.get("create_time"),
            "create_time_str": video.get("create_time_str", ""),
            "share_url": video.get("share_url", ""),
            "cover": video.get("cover", ""),
            "processed": bool(video.get("processed", False)),
            "form": classified["form"],
            "topics": classified["topics"],
            "verdict": analysis["verdict"],
            "points": analysis["points"],
            "entities": analysis["entities"],
            "signal": analysis["signal"],
            "analysis_source": source,
            "analysis_status": status,
            "analysis_error": llm_error,
            "ai_domains": ai_domains,
            "is_ai": bool(ai_domains),
            "needs_extraction": not bool(transcript),
        }
        return item

    def build(
        self,
        hours: int = 24,
        *,
        blogger_id: str | None = None,
        tag: str | None = None,
        force: bool = False,
        video_ids: list[str] | None = None,
        now_timestamp: int | None = None,
    ) -> dict[str, Any]:
        if hours not in _SUPPORTED_HOURS:
            raise ValueError("hours 仅支持 24、48、72")
        videos_result = self.database.list_recent_videos(
            hours=hours,
            now_timestamp=now_timestamp,
            blogger_id=blogger_id,
            tag=tag,
            limit=200,
        )
        videos = list(videos_result["videos"])
        if video_ids:
            wanted = {str(item) for item in video_ids}
            videos = [video for video in videos if str(video.get("video_id")) in wanted]
        items: list[dict[str, Any]] = []
        if videos:
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                futures = [executor.submit(self._summarize_one, video, force=force) for video in videos]
                for future in as_completed(futures):
                    items.append(future.result())
        items.sort(key=lambda item: (int(item.get("create_time") or 0), str(item.get("video_id", ""))), reverse=True)
        llm_count = sum(1 for item in items if item["analysis_source"] == "llm")
        local_count = len(items) - llm_count
        if llm_count and local_count:
            availability = "mixed"
        elif llm_count:
            availability = "llm"
        else:
            availability = "degraded"
        return {
            "hours": hours,
            "start_time": videos_result["start_time"],
            "end_time": videos_result["end_time"],
            "total_videos": len(items),
            "classified_count": len(items),
            "analysis_count": llm_count,
            "degraded_count": local_count,
            "analysis_availability": availability,
            "pending_ids": [item["video_id"] for item in items if item["needs_extraction"]],
            "groups": _group_by_primary_topic(items),
            "items": items,
            "forms": _form_counts(items),
            "topics": _topic_counts(items),
            "failed_ids": [item["video_id"] for item in items if item.get("analysis_error")],
        }


    def _digest_key(
        self,
        hours: int,
        blogger_id: str | None,
        tag: str | None,
        items: list[dict[str, Any]],
        *,
        kind: str = "invest",
    ) -> str:
        payload = {
            "kind": kind,
            "version": _DIGEST_VERSION,
            "config": self.config.to_dict(),
            "hours": hours,
            "blogger_id": blogger_id or "",
            "tag": tag or "",
            "items": [[item["video_id"], item["verdict"]] for item in items],
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _digest_path(self, key: str, *, prefix: str = "") -> Path:
        return self.digest_dir / f"{prefix}{key}.json"

    def _read_digest(
        self,
        key: str,
        *,
        prefix: str = "",
        field: str = "market",
        max_age_hours: float | None = _DIGEST_TTL_HOURS,
    ) -> dict[str, Any] | None:
        try:
            payload = json.loads(self._digest_path(key, prefix=prefix).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("version") != _DIGEST_VERSION:
            return None
        if payload.get("input_sha256") != key:
            return None
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            return None
        if max_age_hours is not None:
            age_hours = _digest_age_hours(payload.get("generated_at"))
            if age_hours is None or age_hours > max_age_hours:
                return None
        return payload

    def _write_digest(self, key: str, payload: dict[str, Any], *, prefix: str = "") -> None:
        self.digest_dir.mkdir(parents=True, exist_ok=True)
        path = self._digest_path(key, prefix=prefix)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.digest_dir,
                prefix=".digest-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                temp_name = handle.name
            Path(temp_name).replace(path)
        finally:
            if temp_name:
                try:
                    Path(temp_name).unlink(missing_ok=True)
                except OSError:
                    pass
        self._prune_digests()

    def _prune_digests(self) -> None:
        try:
            files = sorted(
                self.digest_dir.glob("*.json"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        for stale in files[_DIGEST_KEEP_FILES:]:
            try:
                stale.unlink()
            except OSError:
                pass

    @staticmethod
    def _digest_input(items: list[dict[str, Any]], *, label_key: str = "topics") -> str:
        lines: list[str] = []
        for item in items:
            buckets = item.get(label_key) or []
            label = "其他"
            if buckets and isinstance(buckets[0], dict):
                label = str(buckets[0].get("label") or "其他")
            form_label = (item.get("form") or {}).get("label", "其他")
            points = "；".join(item.get("points") or [])
            line = (
                f"[{label}][{form_label}] "
                f"{item.get('blogger_alias', '')}：{item.get('verdict', '')}"
            )
            if points:
                line += f"（要点：{points}）"
            lines.append(line)
        return "\n".join(lines)

    def build_digest(
        self,
        hours: int = 24,
        *,
        blogger_id: str | None = None,
        tag: str | None = None,
        force: bool = False,
        now_timestamp: int | None = None,
    ) -> dict[str, Any]:
        """Aggregate cached analyses into an investment digest.

        Per-item analyses are read from cache only, so opening the digest never
        triggers a fresh round of per-video calls.
        """
        if hours not in _SUPPORTED_HOURS:
            raise ValueError("hours 仅支持 24、48、72")
        videos_result = self.database.list_recent_videos(
            hours=hours,
            now_timestamp=now_timestamp,
            blogger_id=blogger_id,
            tag=tag,
            limit=200,
        )
        videos = list(videos_result["videos"])
        items = [self._summarize_one(video, allow_llm=False) for video in videos]
        analyzed = [item for item in items if item["analysis_source"] == "llm"]
        base: dict[str, Any] = {
            "hours": hours,
            "start_time": videos_result["start_time"],
            "end_time": videos_result["end_time"],
            "total_videos": len(items),
            "analyzed_count": len(analyzed),
            "topics": _topic_counts(items),
        }
        if len(analyzed) < _MIN_DIGEST_ITEMS:
            base.update(
                {
                    "digest": None,
                    "digest_status": "insufficient",
                    "digest_message": f"可分析内容不足（{len(analyzed)} 条），暂不生成综述。",
                    "digest_error": None,
                    "generated_at": None,
                }
            )
            return base

        key = self._digest_key(hours, blogger_id, tag, analyzed)
        cached = None if force else self._read_digest(key)
        if cached is not None:
            base.update(
                {
                    "digest": cached,
                    "digest_status": "cached",
                    "digest_message": None,
                    "digest_error": None,
                    "generated_at": cached.get("generated_at"),
                }
            )
            return base

        digest: dict[str, Any] | None = None
        error: str | None = None
        if self.llm_client is not None:
            try:
                digest = self.llm_client.digest(self._digest_input(analyzed))
            except LLMUnavailable as exc:
                error = str(exc)[:240]
        if digest is None:
            base.update(
                {
                    "digest": None,
                    "digest_status": "degraded",
                    "digest_error": error,
                    "digest_message": "综述服务不可用，已按方向列出内容分布。",
                    "generated_at": None,
                }
            )
            return base

        digest = {
            **digest,
            "version": _DIGEST_VERSION,
            "input_sha256": key,
            "sample_size": len(analyzed),
            "generated_at": _now_iso(),
            "model": getattr(self.llm_client, "model", None),
            "source": "llm",
        }
        try:
            self._write_digest(key, digest)
        except OSError:
            pass
        base.update(
            {
                "digest": digest,
                "digest_status": "fresh",
                "digest_message": None,
                "digest_error": None,
                "generated_at": digest.get("generated_at"),
            }
        )
        return base

    def build_ai(
        self,
        hours: int = 24,
        *,
        blogger_id: str | None = None,
        tag: str | None = None,
        force: bool = False,
        now_timestamp: int | None = None,
    ) -> dict[str, Any]:
        """Recent AI-related items grouped by sub-domain, plus a tech digest."""
        if hours not in _SUPPORTED_HOURS:
            raise ValueError("hours 仅支持 24、48、72")
        videos_result = self.database.list_recent_videos(
            hours=hours,
            now_timestamp=now_timestamp,
            blogger_id=blogger_id,
            tag=tag,
            limit=200,
        )
        videos = list(videos_result["videos"])
        items = [self._summarize_one(video, allow_llm=False) for video in videos]
        ai_items = [item for item in items if item.get("is_ai")]
        analyzed = [item for item in ai_items if item["analysis_source"] == "llm"]
        base: dict[str, Any] = {
            "hours": hours,
            "start_time": videos_result["start_time"],
            "end_time": videos_result["end_time"],
            "total_videos": len(items),
            "ai_total": len(ai_items),
            "analyzed_count": len(analyzed),
            "groups": _group_by_ai_domain(ai_items, self.config),
            "domains": _domain_counts(ai_items),
        }
        if len(analyzed) < _MIN_DIGEST_ITEMS:
            base.update(
                {
                    "digest": None,
                    "digest_status": "insufficient",
                    "digest_message": f"可分析 AI 内容不足（{len(analyzed)} 条），暂不生成技术综述。",
                    "digest_error": None,
                    "generated_at": None,
                }
            )
            return base

        key = self._digest_key(hours, blogger_id, tag, analyzed, kind="ai")
        cached = None if force else self._read_digest(key, prefix="ai-", field="progress")
        if cached is not None:
            base.update(
                {
                    "digest": cached,
                    "digest_status": "cached",
                    "digest_message": None,
                    "digest_error": None,
                    "generated_at": cached.get("generated_at"),
                }
            )
            return base

        digest: dict[str, Any] | None = None
        error: str | None = None
        if self.llm_client is not None:
            try:
                digest = self.llm_client.ai_digest(
                    self._digest_input(analyzed, label_key="ai_domains")
                )
            except LLMUnavailable as exc:
                error = str(exc)[:240]
        if digest is None:
            base.update(
                {
                    "digest": None,
                    "digest_status": "degraded",
                    "digest_error": error,
                    "digest_message": "技术综述服务不可用，已按子领域列出内容分布。",
                    "generated_at": None,
                }
            )
            return base

        digest = {
            **digest,
            "version": _DIGEST_VERSION,
            "input_sha256": key,
            "sample_size": len(analyzed),
            "generated_at": _now_iso(),
            "model": getattr(self.llm_client, "model", None),
            "source": "llm",
        }
        # Keep only configured sub-domains so a drifting model cannot invent
        # directions that do not exist in the taxonomy.
        allowed = {rule.label for rule in self.config.ai_domains if rule.keywords}
        known = [entry for entry in digest.get("directions", []) if entry.get("domain") in allowed]
        if known:
            digest["directions"] = known
        try:
            self._write_digest(key, digest, prefix="ai-")
        except OSError:
            pass
        base.update(
            {
                "digest": digest,
                "digest_status": "fresh",
                "digest_message": None,
                "digest_error": None,
                "generated_at": digest.get("generated_at"),
            }
        )
        return base


def _group_by_ai_domain(
    items: list[dict[str, Any]], config: CategoryConfig
) -> list[dict[str, Any]]:
    order = {rule.id: index for index, rule in enumerate(config.ai_domains)}
    groups: list[dict[str, Any]] = []
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        domains = item.get("ai_domains") or []
        primary = (
            domains[0]
            if domains
            else {"id": "ai_other", "label": "其他 AI 资讯", "matched_keywords": []}
        )
        key = str(primary.get("id", "ai_other"))
        group = grouped.get(key)
        if group is None:
            group = {"domain": primary, "count": 0, "items": []}
            grouped[key] = group
            groups.append(group)
        group["count"] += 1
        group["items"].append(item)
    groups.sort(key=lambda group: order.get(str(group["domain"].get("id")), 99))
    return groups


def _domain_counts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, dict[str, Any]] = {}
    for item in items:
        for domain in item.get("ai_domains") or []:
            key = str(domain.get("id", "ai_other"))
            entry = counts.setdefault(
                key, {"id": key, "label": domain.get("label", key), "count": 0}
            )
            entry["count"] += 1
    return sorted(counts.values(), key=lambda value: -value["count"])



def _group_by_primary_topic(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group items by their highest-ranked topic so each item appears once."""
    groups: list[dict[str, Any]] = []
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        topics = item.get("topics") or []
        primary = topics[0] if topics else {"id": "other", "label": "其他", "matched_keywords": []}
        key = str(primary.get("id", "other"))
        group = grouped.get(key)
        if group is None:
            group = {"topic": primary, "count": 0, "items": []}
            grouped[key] = group
            groups.append(group)
        group["count"] += 1
        group["items"].append(item)
    groups.sort(key=lambda group: (-group["count"], str(group["topic"].get("label", ""))))
    return groups


def _count_items(items: list[dict[str, Any]], field: str, default_id: str) -> list[dict[str, Any]]:
    counts: dict[str, dict[str, Any]] = {}
    for item in items:
        buckets = item.get(field) or []
        if field == "form":
            buckets = [item.get("form")] if item.get("form") else []
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            key = str(bucket.get("id", default_id))
            entry = counts.setdefault(
                key, {"id": key, "label": bucket.get("label", key), "count": 0}
            )
            entry["count"] += 1
    return sorted(counts.values(), key=lambda value: (-value["count"], str(value["label"])))


def _form_counts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _count_items(items, "form", "other")


def _topic_counts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _count_items(items, "topics", "other")


def supported_hours() -> tuple[int, ...]:
    return tuple(sorted(_SUPPORTED_HOURS))
