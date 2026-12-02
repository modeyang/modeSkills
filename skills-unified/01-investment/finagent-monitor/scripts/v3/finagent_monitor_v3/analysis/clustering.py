from __future__ import annotations

from difflib import SequenceMatcher
import json
import re

from ..models import NormalizedPost
from ..storage import Repository
from ..utils.url import url_domain
from .scoring import build_event_key

# 转发装饰剥离：表情/红包词/分隔线让同一份纪要的转发版相似度跌破阈值
# （2026-12-01 实测 536 条→513 簇，几乎没聚拢）。比较前先规整，不改存储正文。
_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF\u2049\u203C]")
_DECOR_WORDS_RE = re.compile(r"红包|烟花|玫瑰|太阳|庆祝|鼓掌|求支持|点求|\[红包\]|\[烟花\]|\[玫瑰\]")
_SEPARATOR_RE = re.compile(r"[-\u2014\u2013_=~\u00b7\u2022\s]+")
_BRACKET_ORG_RE = re.compile(r"【([^】]{2,12})】")


def normalize_for_cluster(text: str) -> str:
    """聚类比较用规整：去表情/装饰词/分隔线，保留【】机构标签与正文。"""
    text = _EMOJI_RE.sub("", text or "")
    text = _DECOR_WORDS_RE.sub("", text)
    text = _SEPARATOR_RE.sub("", text)
    return text.lower()


def cluster_headline(text: str, width: int = 40) -> str:
    """标题指纹：首个【机构】标签后的前 width 字（规整后）；短于 12 字返回空串不参与归并。"""
    norm = normalize_for_cluster(text)
    match = _BRACKET_ORG_RE.search(norm)
    if match:
        norm = norm[match.end():]
    head = norm[:width]
    return head if len(head) >= 12 else ""


_EVENT_WORD_RE = re.compile(r"产能|订单|业绩|扩产|量产|中标|收购|获批|公告|回购|涨价|降价|砍单|指引|供需|国产化|涨价|紧缺")
_STOP_ORGS = frozenset({"红包", "烟花", "玫瑰", "太阳", "庆祝", "鼓掌", "原创", "转发", "分享", "视频", "图片"})


def _content_tokens(text: str) -> set[str]:
    """中文 2-gram + 英文词，用于同机构转发/转述的正文重叠度。"""
    norm = normalize_for_cluster(text)
    cjk = re.findall(r"[\u4e00-\u9fff]{2}", norm)
    grams = {norm[i:i+2] for i in range(len(norm)-1)
             if re.fullmatch(r"[\u4e00-\u9fff]{2}", norm[i:i+2])}
    words = set(re.findall(r"[a-z0-9]{3,}", norm))
    return grams | words


def same_org_forward(text_a: str, text_b: str, *, min_overlap: float = 0.50) -> bool:
    """同机构标签（非装饰词）且正文词汇重叠≥min_overlap → 判为同一流传件的转发/转述。

    阈值校准（2026-12-01 实测同机构组内两两重叠）：同件转发 0.88~1.00，
    同机构不同报告 ≈0.24；0.5 安全分离两类，误并风险低。
    """
    ma, mb = _BRACKET_ORG_RE.search(text_a or ""), _BRACKET_ORG_RE.search(text_b or "")
    if not ma or not mb:
        return False
    org_a, org_b = ma.group(1), mb.group(1)
    if org_a != org_b or org_a in _STOP_ORGS or len(org_a) < 3:
        return False
    ta, tb = _content_tokens(text_a), _content_tokens(text_b)
    if not ta or not tb:
        return False
    overlap = len(ta & tb) / min(len(ta), len(tb))
    return overlap >= min_overlap


class EventClusterer:
    def __init__(
        self,
        repo: Repository,
        similarity_threshold: float = 0.83,
        lookback_hours: int = 48,
        candidate_limit: int = 400,
    ):
        self.repo = repo
        self.similarity_threshold = similarity_threshold
        self.lookback_hours = lookback_hours
        self.candidate_limit = candidate_limit

    def assign_event_key(self, post: NormalizedPost) -> str:
        candidates = self.repo.fetch_recent_event_candidates(
            hours=self.lookback_hours,
            limit=self.candidate_limit,
        )
        if not candidates:
            return build_event_key(post)

        current_domain = url_domain(post.links[0]) if post.links else ""
        current_text = normalize_for_cluster((post.canonical_text or "")[:600])
        if len(current_text) < 8:
            return build_event_key(post)
        current_headline = cluster_headline(post.canonical_text or "")

        best_key = ""
        best_score = 0.0

        for cand in candidates:
            cand_raw = str(cand.get("canonical_text") or "")
            cand_text = normalize_for_cluster(cand_raw[:600])
            if len(cand_text) < 8:
                continue

            # 标题指纹完全一致（同机构同标题转发）直接归并，不受正文尾部差异干扰
            if current_headline and current_headline == cluster_headline(cand_raw):
                return str(cand.get("event_key") or "") or build_event_key(post)

            # 同机构+正文高重叠：转发时改了标题/删尾的变体（如天风机器人纪要的不同转述版）
            if same_org_forward(post.canonical_text or "", cand_raw):
                return str(cand.get("event_key") or "") or build_event_key(post)

            sim = SequenceMatcher(None, current_text, cand_text).ratio()

            cand_domain = ""
            links_json = cand.get("links_json")
            if links_json:
                try:
                    links = json.loads(links_json)
                except json.JSONDecodeError:
                    links = []
                if isinstance(links, list) and links:
                    cand_domain = url_domain(str(links[0]))

            if current_domain and cand_domain and current_domain == cand_domain:
                sim += 0.10

            if sim > best_score:
                best_score = sim
                best_key = str(cand.get("event_key") or "")

        if best_key and best_score >= self.similarity_threshold:
            return best_key

        return build_event_key(post)
