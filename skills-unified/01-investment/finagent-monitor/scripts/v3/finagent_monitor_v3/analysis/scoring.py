from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

from ..models import FactSignal, NormalizedPost
from ..utils.text import short_text
from ..utils.time import parse_datetime, utc_now_iso
from ..utils.url import url_domain
from .portfolio import infer_tickers, score_portfolio_relevance

INVEST_CATEGORIES: dict[str, tuple[str, ...]] = {
    "macro_policy": ("美联储", "利率", "通胀", "cpi", "pce", "非农", "gdp", "央行", "降息", "加息"),
    "geopolitics": ("中东", "伊朗", "以色列", "贸易", "关税", "冲突", "战争", "制裁", "选举"),
    "a_share": ("a股", "上证", "深证", "创业板", "科创板", "沪深", "北向资金"),
    "us_equity": ("美股", "纳斯达克", "标普", "道琼斯", "apple", "tesla", "nvidia", "microsoft"),
    "sectors": (
        "ai", "人工智能", "半导体", "芯片", "存储", "光刻",
        "国产算力", "算力", "光模块", "cpo", "pcb", "铜缆", "液冷",
        "机器人", "人形机器人", "灵巧手", "具身", "减速器", "丝杠", "工业母机",
        "商业航天", "固态电池", "核聚变",
        "新能源", "光伏", "锂电", "医药", "消费", "军工",
    ),
    "crypto": ("btc", "比特币", "eth", "以太坊", "加密货币", "区块链", "web3"),
    "earnings": ("财报", "业绩", "净利润", "营收", "毛利率", "eps", "pe", "pb", "评级"),
    "strategy": ("建仓", "加仓", "减仓", "止损", "止盈", "做多", "做空", "对冲", "量化"),
}

# Negative patterns: content that should NOT get high investment scores
# even if it contains investment keywords (source quality / content type penalty)
NON_INVEST_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"阅读量|播放量|点赞|敲空格|发帖量|发帖|流量|冲量|涨粉", "social_media_ops"),
    (r"共产主义|民主党|共和党|选举|投票|总统|国会|参议院|众议院|福克斯|fox[.\s]news", "political_content"),
    (r"KTV|公主|整活|段子|翻车|笑话|调侃|😂|🤣|😅|AI荐股|尽头", "non_investment"),
    (r"x这算法|x这平台|平台算法|帖子爆了|爆款", "platform_meta"),
    (r"做空|做多|买|卖|买.*了|卖.*了|祈祷盈利|弥补.*亏损|亏麻了|回血|晒单|晒持仓|下单|仓位翻倍|仓位减半|加仓|减仓|补仓|割肉|抄底|抄底买|出了", "personal_trading"),
    (r"私信合作|提前布局|内部推荐|付费跟单|荐股服务|带你|一起上车|加入群|名额有限|付费|跟单", "promotion_funnel"),
    (r"经济危机|黑天鹅|崩盘将至|众说纷纭|该相信谁|无所适从|危机将至|大崩盘|末日|灾难性", "macro_crisis_narrative"),
)
_COMPILED_NON_INVEST_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), reason) for pattern, reason in NON_INVEST_PATTERNS
)

NOISE_LITERAL_KEYWORDS: tuple[str, ...] = (
    "共产主义", "民主党", "共和党", "违停", "罚单", "福克斯",
    "敲空格", "阅读量", "发帖量", "谣言", "诽谤", "ai尽头", "尽头是",
    "译名", "卢比奥", "鲁比奥", "制裁名单", "外交", "领事馆", "大使馆",
    "国务卿", "外交部", "台海", "习近", "习主席",
)

NOISE_REGEX_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:i won't|i don't|it is totally|it was totally|it's totally)\b", re.IGNORECASE),
    re.compile(r"\b(?:diabolical|justified[^\n]{0,40}reply|rant)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:this is (?:crazy|insane|ridiculous|wild|absurd|nonsense|my take)|here's my|my take is|imo|imho)\b",
        re.IGNORECASE,
    ),
)

_META_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"跟我亏|跟我赚|晒战绩|翻旧贴|回答问题", re.IGNORECASE),
    re.compile(r"你说的|我说|你不懂|你错了|别问我"),
    re.compile(r"评论区|粉丝|骂我|怼我|喷我"),
    re.compile(r"祈祷盈利|亏麻了|今天亏|补仓了|割肉了|抄底了", re.IGNORECASE),
    re.compile(r"首板|打板|涨停板|连板"),
    re.compile(r"名字都有|每个都|特殊含义"),
    re.compile(r"昨天润了|我会再加回来|帮你爹|帮爹操作|自己.*买|短线抄底|出掉了|润了", re.IGNORECASE),
)

_COMPANY_NAME_RE = re.compile(r"[一-鿿]{2,6}(?:股份|科技|光电|半导体|通信|集成|医疗|能源|互联)")

# Normalized weights for base_score (strictly sum to 1.0 in both modes)
OBJECTIVE_SCORE_WEIGHTS: dict[str, float] = {
    "novelty": 0.15,
    "freshness": 0.12,
    "relevance": 0.25,
    "objective": 0.20,
    "enrichment": 0.12,
    "author": 0.08,
    "media": 0.04,
    "sentiment": 0.04,
    "portfolio": 0.00,
}

LEGACY_SCORE_WEIGHTS: dict[str, float] = {
    "novelty": 0.14,
    "freshness": 0.11,
    "relevance": 0.23,
    "objective": 0.18,
    "enrichment": 0.11,
    "author": 0.07,
    "media": 0.04,
    "sentiment": 0.04,
    "portfolio": 0.08,
}

POSITIVE_WORDS = ("上涨", "利好", "看好", "买入", "突破", "强势", "opportunity", "bullish")
NEGATIVE_WORDS = ("下跌", "利空", "看空", "卖出", "跌破", "弱势", "risk", "bearish", "警惕")
SIGNAL_WORDS = ("买入", "卖出", "看好", "看空", "机会", "风险", "警惕", "关注", "回避", "加仓", "减仓")

REGION_CATEGORY_MAP: dict[str, str] = {
    "macro_policy": "宏观",
    "geopolitics": "地缘",
    "a_share": "A股",
    "us_equity": "美股",
    "crypto": "加密",
    "earnings": "财报",
    "strategy": "策略",
}

SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "AI": ("ai", "人工智能", "大模型", "国产算力", "算力", "服务器", "光模块", "cpo", "pcb", "铜缆", "液冷"),
    "半导体": ("半导体", "芯片", "晶圆", "gpu", "先进制程", "存储", "光刻"),
    "机器人": ("机器人", "人形机器人", "灵巧手", "具身", "减速器", "丝杠", "工业母机"),
    "新能源": ("新能源", "光伏", "储能", "锂电", "风电", "电车", "电池", "固态电池", "核聚变"),
    "医药": ("医药", "创新药", "医疗器械", "biotech"),
    "消费": ("消费", "白酒", "零售", "食品饮料"),
    "军工": ("军工", "国防", "导弹", "航天", "商业航天"),
    "金融": ("银行", "券商", "保险", "金融"),
}

THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "降息交易": ("降息", "加息", "利率", "美联储", "央行"),
    "关税冲击": ("关税", "贸易战", "制裁"),
    "业绩催化": ("财报", "业绩", "指引", "净利润", "营收"),
    "风险偏好": ("风险偏好", "情绪回暖", "risk-on", "risk off", "避险"),
    "AI国产替代": ("国产替代", "自主可控", "国产算力", "国产芯片", "光刻"),
    "具身智能": ("机器人", "人形机器人", "灵巧手", "具身", "减速器", "丝杠"),
    "AI硬件": ("光模块", "cpo", "pcb", "铜缆", "液冷", "算力"),
    "前沿制造": ("工业母机", "商业航天", "固态电池", "核聚变"),
}

TICKER_SECTOR_MAP: dict[str, tuple[str, ...]] = {
    "300750": ("新能源",),
    "NVDA": ("AI", "半导体"),
    "TSLA": ("新能源",),
    "AAPL": ("消费",),
    "MSFT": ("AI",),
}


def classify_categories(text: str) -> list[str]:
    value = text.lower()
    hits: list[str] = []
    for cat, kws in INVEST_CATEGORIES.items():
        if any(kw.lower() in value for kw in kws):
            hits.append(cat)
    return hits or ["other"]


def extract_tags(text: str) -> list[str]:
    value = text.lower()
    tags = [w for w in SIGNAL_WORDS if w.lower() in value]
    return list(dict.fromkeys(tags))


def analyze_sentiment(text: str) -> tuple[str, int]:
    value = text.lower()
    pos = sum(1 for w in POSITIVE_WORDS if w.lower() in value)
    neg = sum(1 for w in NEGATIVE_WORDS if w.lower() in value)
    if pos > neg:
        return "bullish", pos - neg
    if neg > pos:
        return "bearish", neg - pos
    return "neutral", 0


def build_event_key(post: NormalizedPost) -> str:
    seed_parts: list[str] = []
    if post.links:
        seed_parts.append(url_domain(post.links[0]))
    seed_parts.append(post.normalized_text_hash[:24])
    seed = "|".join(seed_parts)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()


def compute_signal_score(
    post: NormalizedPost,
    seen_count_before_insert: int,
    categories: list[str],
    tags: list[str],
    sentiment_gap: int,
    enrichment: dict[str, Any] | None = None,
    author_reliability: float = 0.45,
    author_history_count: int = 0,
    objective_impact: dict[str, Any] | None = None,
    portfolio_relevance_score: float = 0.0,
    feedback_multiplier: float = 1.0,
    scoring_mode: str = "objective",
) -> tuple[float, float]:
    # 核心修复：categories=["other"] 直接排除，不进入评分
    if categories == ["other"]:
        return 0.0, 0.0

    # 内容质量过滤：政治/社会话题（非投资内容）
    text_raw = post.text or ""
    text_lower = text_raw.lower()
    if any(kw in text_lower for kw in NOISE_LITERAL_KEYWORDS):
        return 0.0, 0.0
    if any(regex.search(text_raw) for regex in NOISE_REGEX_PATTERNS):
        return 0.0, 0.0

    # 账号运营/自我辩解/情绪输出类内容（即使有投资关键词也不推）
    text_for_meta = text_raw
    if any(regex.search(text_for_meta) for regex in _META_NOISE_PATTERNS):
        return 0.0, 0.0

    # 超短无数据句：正文少于40字且无任何数据信号或明确标的 → 直接排除
    text_trimmed = text_raw
    text_trimmed_stripped = text_trimmed.strip()
    if len(text_trimmed_stripped) < 40:
        has_data_signal = (
            re.search(r"\$[A-Z]{1,5}", text_trimmed_stripped) or
            re.search(r"\d+\.\d+%", text_trimmed_stripped) or
            re.search(r"[\d,]+亿", text_trimmed_stripped) or
            re.search(r"[\d,]+万", text_trimmed_stripped) or
            re.search(r"\d{6}", text_trimmed_stripped) or
            _COMPANY_NAME_RE.search(text_trimmed_stripped)
        )
        if not has_data_signal:
            return 0.0, 0.0

    # 信息密度检测：无具体数据点（股票代码/%/金额/公司名）的泛复盘/盘感内容降分
    text_for_density = text_raw
    density_indicators = (
        re.search(r'\$[A-Z]{1,5}', text_for_density) or           # $NVDA, $AAPL
        re.search(r'\d{4,}', text_for_density) or                # 6位股票代码/年份数字
        re.search(r'\d+\.\d+%', text_for_density) or             # 1.52%, 2.14%
        re.search(r'[\d,]+亿', text_for_density) or               # 3.36万亿, 5000亿
        _COMPANY_NAME_RE.search(text_for_density)                 # 具体公司简称
    )
    info_density_penalty = 0.0 if density_indicators else 0.25

    # 投资标的映射检测：若无具体股票代码或公司名，即使有数据也降分
    ticker_signal = (
        re.search(r'\$[A-Z]{1,5}', text_for_density) or
        _COMPANY_NAME_RE.findall(text_for_density)
    )
    if density_indicators and not ticker_signal:
        info_density_penalty = max(info_density_penalty, 0.20)
    elif not density_indicators:
        info_density_penalty = 0.30  # 无数据且无标的 → 更严格降分

    # strategy类别首板/连板类内容：若无实际数据逻辑支撑，额外降权
    strategy_board_penalty = 0.0
    if "strategy" in categories:
        board_kws = re.search(r"首板|打板|涨停板|连板|板", text_for_meta)
        if board_kws:
            has_data = (
                re.search(r"\d+\.\d+%", text_for_density) or
                re.search(r"[\d,]+亿", text_for_density) or
                re.search(r"\$[A-Z]{1,5}", text_for_density) or
                re.search(r"[\d,]+万", text_for_density)
            )
            if not has_data:
                strategy_board_penalty = 0.20

    created_at = parse_datetime(post.created_at)
    now = datetime.now(timezone.utc)
    age_hours = max((now - created_at).total_seconds() / 3600.0, 0)

    freshness = max(0.0, 1.0 - min(age_hours / 24.0, 1.0))
    novelty = 1.0 if seen_count_before_insert == 0 else max(0.1, 1.0 / (seen_count_before_insert + 1))
    relevance = min(1.0, 0.3 + 0.2 * len([c for c in categories if c != "other"]) + 0.1 * len(tags))
    media_norm = 1.0 if (post.image_urls or post.video_urls) else 0.0
    sentiment_norm = min(1.0, max(0.0, sentiment_gap) / 4.0)
    enrich_boost = _enrichment_boost(enrichment or {})
    enrich_norm = min(1.0, enrich_boost / 0.25)
    author_boost = _author_boost(author_reliability, author_history_count)
    author_norm = min(1.0, author_boost / 0.10)
    objective_boost = _objective_boost(objective_impact or {})
    objective_norm = min(1.0, objective_boost / 0.18)
    portfolio_boost = _portfolio_boost(portfolio_relevance_score) if scoring_mode == "legacy" else 0.0
    portfolio_norm = min(1.0, portfolio_boost / 0.12)

    weights = LEGACY_SCORE_WEIGHTS if scoring_mode == "legacy" else OBJECTIVE_SCORE_WEIGHTS
    base_score = 100.0 * (
        weights["novelty"] * novelty
        + weights["freshness"] * freshness
        + weights["relevance"] * relevance
        + weights["objective"] * objective_norm
        + weights["enrichment"] * enrich_norm
        + weights["author"] * author_norm
        + weights["media"] * media_norm
        + weights["sentiment"] * sentiment_norm
        + weights["portfolio"] * portfolio_norm
    )
    # Apply info density penalty (low info density → score reduction)
    if info_density_penalty > 0:
        base_score = base_score * (1.0 - info_density_penalty)
    # Apply strategy首板类无实质数据 → 额外降权
    if strategy_board_penalty > 0:
        base_score = base_score * (1.0 - strategy_board_penalty)
    score = min(100.0, max(0.0, round(base_score * max(0.85, min(1.15, feedback_multiplier)), 2)))

    confidence = min(
        1.0,
        0.30
        + 0.22 * relevance
        + 0.22 * novelty
        + 0.12 * freshness
        + min(0.16, enrich_boost)
        + min(0.18, objective_boost),
    )
    confidence = round(confidence, 3)

    return score, confidence


def make_fact_signal(
    post: NormalizedPost,
    seen_count_before_insert: int,
    enrichment: dict[str, Any] | None = None,
    event_key_override: str | None = None,
    author_reliability: float = 0.45,
    author_history_count: int = 0,
    portfolio: dict[str, Any] | None = None,
    link_summary: str = "",
    feedback_multiplier: float = 1.0,
    feedback_weights: dict[str, Any] | None = None,
    author_username: str | None = None,
    scoring_mode: str = "objective",
    content_genre: str = "flash",
) -> FactSignal:
    categories = classify_categories(post.text)
    tags = extract_tags(post.text)
    sentiment, sentiment_gap = analyze_sentiment(post.text)
    objective_impact = analyze_objective_impact(
        text=post.text,
        categories=categories,
        link_summary=link_summary,
        sentiment=sentiment,
    )
    portfolio_result = score_portfolio_relevance(
        text=post.text,
        categories=categories,
        link_summary=link_summary,
        portfolio=portfolio or {"positions": [], "themes": {}},
    )
    portfolio_result["portfolio_exposure_score"] = float(portfolio_result.get("relevance_score", 0.0))

    final_feedback_multiplier = resolve_feedback_multiplier(
        base_multiplier=feedback_multiplier,
        feedback_weights=feedback_weights,
        author_username=author_username,
        categories=categories,
        tags=tags,
        matched_themes=objective_impact.get("impact_themes", []),
    )

    event_key = event_key_override or build_event_key(post)
    score, confidence = compute_signal_score(
        post,
        seen_count_before_insert,
        categories,
        tags,
        sentiment_gap,
        enrichment=enrichment,
        author_reliability=author_reliability,
        author_history_count=author_history_count,
        objective_impact=objective_impact,
        portfolio_relevance_score=float(portfolio_result.get("relevance_score", 0.0)),
        feedback_multiplier=final_feedback_multiplier,
        scoring_mode=scoring_mode,
    )
    # Genre-aware boost: essay with recovered body / news with link summary
    genre = (content_genre or "flash").strip().lower() or "flash"
    if genre == "essay":
        longform = (enrichment or {}).get("longform") if isinstance(enrichment, dict) else None
        if isinstance(longform, dict) and longform.get("status") in {"ok", "partial"} and longform.get("body"):
            score = min(100.0, score + 4.0)
            confidence = min(0.98, confidence + 0.03)
    elif genre == "news":
        if link_summary:
            score = min(100.0, score + 2.0)

    objective_impact["objective_impact_score"] = score
    objective_impact["objective_confidence"] = confidence

    genre_info = {}
    if isinstance(enrichment, dict):
        maybe = enrichment.get("genre_info")
        if isinstance(maybe, dict):
            genre_info = maybe

    evidence: dict[str, Any] = {
        "source": post.source,
        "source_post_id": post.source_post_id,
        "excerpt": short_text(post.text, max_len=180),
        "links": post.links,
        "media": {
            "images": post.image_urls,
            "videos": post.video_urls,
            "meta": post.media_meta,
        },
        "enrichment": enrichment or {},
        "author_reliability": author_reliability,
        "author_history_count": author_history_count,
        "objective_impact": objective_impact,
        "portfolio": portfolio_result,
        "feedback_multiplier": final_feedback_multiplier,
        "scoring_mode": scoring_mode,
        "content_genre": genre,
        "genre_info": genre_info,
    }

    # Keep alpha/watchlist for invest-analyzer compatibility
    signal_type = "alpha_candidate" if score >= 70 else "watchlist"

    return FactSignal(
        raw_event_id=post.raw_event_id,
        event_key=event_key,
        signal_type=signal_type,
        sentiment=sentiment,
        score=score,
        confidence=confidence,
        categories=categories,
        tags=tags,
        evidence=evidence,
        generated_at=utc_now_iso(),
    )


def _enrichment_boost(enrichment: dict[str, Any]) -> float:
    boost = 0.0

    link_meta = enrichment.get("link_meta")
    if isinstance(link_meta, list):
        ok_links = 0
        summary_hits = 0
        for item in link_meta:
            if isinstance(item, dict) and item.get("status") == "ok":
                if item.get("title"):
                    ok_links += 1
                if item.get("summary") or item.get("content_excerpt"):
                    summary_hits += 1
        boost += min(0.08, ok_links * 0.03)
        boost += min(0.06, summary_hits * 0.03)

    image_ocr = enrichment.get("image_ocr")
    if isinstance(image_ocr, list):
        ocr_hits = 0
        for item in image_ocr:
            if isinstance(item, dict):
                txt = str(item.get("text") or "")
                if txt:
                    ocr_hits += 1
        boost += min(0.06, ocr_hits * 0.03)

    video_meta = enrichment.get("video_meta")
    if isinstance(video_meta, list):
        transcript_hits = 0
        for item in video_meta:
            if isinstance(item, dict):
                if item.get("_longform"):
                    continue
                excerpt = str(item.get("transcript_excerpt") or "")
                if item.get("transcript_status") == "ok" and excerpt:
                    transcript_hits += 1
        boost += min(0.05, transcript_hits * 0.025)

    longform = enrichment.get("longform")
    if isinstance(longform, dict):
        body = str(longform.get("body") or "")
        if longform.get("status") in {"ok", "partial"} and len(body) >= 200:
            boost += 0.08
        elif longform.get("status") == "ok":
            boost += 0.04

    return boost


def _author_boost(author_reliability: float, author_history_count: int) -> float:
    rel = min(1.0, max(0.0, author_reliability))
    hist = min(1.0, max(0.0, author_history_count / 120.0))
    return min(0.10, max(0.0, (rel - 0.45) * 0.15 + hist * 0.04))


def _is_non_investment_content(text: str) -> tuple[bool, str]:
    """Check if content matches non-investment patterns. Returns (is_non_invest, reason)."""
    if not text:
        return False, ""
    for compiled, reason in _COMPILED_NON_INVEST_PATTERNS:
        if compiled.search(text):
            return True, reason
    return False, ""


def analyze_objective_impact(
    text: str,
    categories: list[str],
    link_summary: str = "",
    sentiment: str = "neutral",
) -> dict[str, Any]:
    corpus = f"{text}\n{link_summary}".lower()

    # Content quality check: penalize non-investment content
    is_non_invest, reason = _is_non_investment_content(text)
    content_quality_penalty = 0.0
    if is_non_invest:
        content_quality_penalty = 0.35  # significant penalty for non-investment content

    impact_regions: list[str] = []
    for category in categories:
        region = REGION_CATEGORY_MAP.get(category)
        if region and region not in impact_regions:
            impact_regions.append(region)

    impact_sectors: list[str] = []
    for sector, keywords in SECTOR_KEYWORDS.items():
        if any(keyword.lower() in corpus for keyword in keywords):
            impact_sectors.append(sector)

    impact_themes: list[str] = []
    for theme, keywords in THEME_KEYWORDS.items():
        if any(keyword.lower() in corpus for keyword in keywords):
            impact_themes.append(theme)

    impact_tickers = infer_tickers(f"{text}\n{link_summary}", portfolio={"positions": [], "themes": {}})
    for ticker in impact_tickers:
        for sector in TICKER_SECTOR_MAP.get(str(ticker).upper(), ()):
            if sector not in impact_sectors:
                impact_sectors.append(sector)

    if sentiment in {"bullish", "bearish"} and "策略" not in impact_regions:
        impact_regions.append("策略")

    return {
        "impact_regions": impact_regions,
        "impact_sectors": impact_sectors,
        "impact_tickers": impact_tickers,
        "impact_themes": impact_themes,
        "content_quality_penalty": content_quality_penalty,
        "content_quality_flag": reason if is_non_invest else "",
    }


def _objective_boost(objective_impact: dict[str, Any]) -> float:
    regions = len(objective_impact.get("impact_regions", []))
    sectors = len(objective_impact.get("impact_sectors", []))
    tickers = len(objective_impact.get("impact_tickers", []))
    themes = len(objective_impact.get("impact_themes", []))
    strength = min(1.0, regions * 0.10 + sectors * 0.22 + tickers * 0.26 + themes * 0.14)
    return min(0.18, strength * 0.18)


def _portfolio_boost(portfolio_relevance_score: float) -> float:
    rel = min(1.0, max(0.0, portfolio_relevance_score))
    return min(0.12, rel * 0.12)


def resolve_feedback_multiplier(
    base_multiplier: float,
    feedback_weights: dict[str, Any] | None,
    author_username: str | None,
    categories: list[str],
    tags: list[str],
    matched_themes: list[str] | None = None,
) -> float:
    value = float(base_multiplier or 1.0)
    if not isinstance(feedback_weights, dict):
        return round(max(0.85, min(1.20, value)), 3)

    value *= float(feedback_weights.get("global_multiplier", 1.0))

    author_adj = feedback_weights.get("author_adjustments")
    if isinstance(author_adj, dict) and author_username:
        key = str(author_username).strip().lower()
        if key:
            value *= float(author_adj.get(key, 1.0))

    theme_adj = feedback_weights.get("theme_adjustments")
    theme_keys = [str(x).strip().lower() for x in (categories or []) if x]
    for theme in matched_themes or []:
        t = str(theme).strip().lower()
        if t and t not in theme_keys:
            theme_keys.append(t)
    if isinstance(theme_adj, dict) and theme_keys:
        theme_mults = [float(theme_adj[t]) for t in theme_keys if t in theme_adj]
        if theme_mults:
            value *= sum(theme_mults) / len(theme_mults)

    tag_adj = feedback_weights.get("tag_adjustments")
    if isinstance(tag_adj, dict) and tags:
        tag_keys = [str(t).strip().lower() for t in tags if t]
        tag_mults = [float(tag_adj[t]) for t in tag_keys if t in tag_adj]
        if tag_mults:
            value *= sum(tag_mults) / len(tag_mults)

    return round(max(0.85, min(1.20, value)), 3)
