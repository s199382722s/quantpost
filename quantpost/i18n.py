"""圖表英文版：出圖前把圖上的中文換成英文。

做法：圖表照常用中文畫好，存檔前（charts._save）走過圖上所有文字物件，
依序套用「整句對照 → 正規式句型 → 詞彙替換」。這樣不必改動每一個畫圖函式，
新增圖表時只要補對照表即可。還有中文沒翻到時記在 MISSING，方便補齊。
"""
from __future__ import annotations

import re
from contextvars import ContextVar

import matplotlib.text as mtext
from matplotlib.ticker import FixedFormatter, Formatter

LANG: ContextVar[str] = ContextVar("chart_lang", default="zh")
MISSING: dict[str, int] = {}
_CJK = re.compile(r"[㐀-鿿（），：｜、。；]")


def is_en() -> bool:
    return LANG.get() == "en"


# ── 對照表 ──────────────────────────────────────────────────
from .i18n_terms import EXACT, PATTERNS, TERMS  # noqa: E402

_TERMS_SORTED = sorted(TERMS.items(), key=lambda kv: -len(kv[0]))
_LONG = [kv for kv in _TERMS_SORTED if len(kv[0]) >= 5]
_SHORT = [kv for kv in _TERMS_SORTED if len(kv[0]) < 5]
_PUNCT = [("（", " ("), ("）", ")"), ("，", ", "), ("：", ": "), ("；", "; "), ("、", ", "), ("。", ". "),
          ("｜", " | "), ("～", "–"), ("「", " \""), ("」", "\""), ("！", "!"), ("？", "?"), ("　", " "), ("／", "/")]


def tr(s: str) -> str:
    if not s or not _CJK.search(s):
        return s
    if "\n" in s:
        return "\n".join(tr(x) for x in s.split("\n"))
    key = s.strip()
    if key in EXACT:
        return s.replace(key, EXACT[key])
    out = s
    for zh, en in _LONG:  # 長片語先換（避免被數字句型拆開）
        if zh in out:
            out = out.replace(zh, en)
    for pat, rep in PATTERNS:
        out = pat.sub(rep, out)
    for zh, en in _SHORT:  # 長片語已換過，這裡只換短詞（避免譯文被重複替換，如 ETFs → ETFss）
        if zh in out:
            out = out.replace(zh, en)
    for a, b in _PUNCT:
        out = out.replace(a, b)
    out = re.sub(r" {2,}", " ", out).replace("( ", "(").replace(" )", ")")
    if re.search(r"[㐀-鿿]", out):
        MISSING[key] = MISSING.get(key, 0) + 1
    return out


class _TrFormatter(Formatter):
    def __init__(self, inner):
        self.inner = inner

    def __call__(self, x, pos=None):
        return tr(self.inner(x, pos))

    def set_locs(self, locs):
        self.inner.set_locs(locs)
        super().set_locs(locs)

    def format_ticks(self, values):
        return [tr(v) for v in self.inner.format_ticks(values)]

    def __getattr__(self, k):
        return getattr(self.inner, k)


def apply(fig) -> None:
    """把整張圖的文字翻成英文（就地修改）。"""
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            for which in ("major", "minor"):
                f = axis.get_major_formatter() if which == "major" else axis.get_minor_formatter()
                if isinstance(f, _TrFormatter):
                    continue
                if isinstance(f, FixedFormatter):
                    f.seq = [tr(x) for x in f.seq]
                else:
                    (axis.set_major_formatter if which == "major" else axis.set_minor_formatter)(_TrFormatter(f))
    for t in fig.findobj(mtext.Text):
        s = t.get_text()
        if s and _CJK.search(s):
            t.set_text(tr(s))


# ── 英文版排版：英文較長，出圖前把互相重疊或超出畫面的文字縮小、必要時截短 ──────────

def _rows_overlap(a, b) -> bool:
    lo, hi = max(a.y0, b.y0), min(a.y1, b.y1)
    return hi - lo > 0.5 * min(a.height, b.height)


def _shrink(t, renderer) -> bool:
    """縮小一級字體；已到下限時截短一個字並加「…」。回傳是否還能再調整。"""
    orig = getattr(t, "_orig_fs", None)
    if orig is None:
        orig = t._orig_fs = t.get_fontsize()
    fs = t.get_fontsize()
    if fs > orig * 0.74:
        t.set_fontsize(fs * 0.92)
        return True
    s = t.get_text().rstrip("…")
    if len(s) <= 4:
        return False
    cut = s[:-2].rstrip(" ,;|(")
    t.set_text(cut + "…")
    return True


def declutter(fig) -> None:
    renderer = fig.canvas.get_renderer()
    W = fig.bbox.width
    pool = [t for t in list(fig.texts) + [x for ax in fig.axes for x in ax.texts]
            if t.get_visible() and t.get_text().strip() and not t.get_rotation()]
    for _ in range(40):
        boxes = [(t, t.get_window_extent(renderer)) for t in pool]
        changed = False
        for t, bb in boxes:  # 超出左右邊界
            if bb.x1 > W - 4 or bb.x0 < 2:
                changed |= _shrink(t, renderer)
        boxes.sort(key=lambda x: x[1].x0)
        for i, (a, ba) in enumerate(boxes):
            for b, bb in boxes[i + 1:]:
                if bb.x0 >= ba.x1 + 4:
                    continue
                if not _rows_overlap(ba, bb) or bb.x0 < ba.x0 + 1 and bb.x1 > ba.x1 - 1:
                    continue
                if a.get_ha() == "left":
                    victim = a
                elif b.get_ha() in ("right", "center"):
                    victim = b
                else:
                    victim = a
                changed |= _shrink(victim, renderer)
                break
        if not changed:
            break
