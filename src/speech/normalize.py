"""Pure-Python speech transcript normalization for Chinese desktop commands.

Only uses the Python standard library. When uncertain, the original text is left
unchanged. Literal payloads after write/input triggers ("写上", "写", "输入",
"打上", "填") and quoted spans are preserved verbatim.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

# Common speech-recognition errors for application names. Add new entries here.
APP_NAME_MAP: dict[str, str] = {
    "VS 扣的": "VS Code",
    "VS扣的": "VS Code",
    "vs 扣的": "VS Code",
    "vs扣的": "VS Code",
    "VS 扣德": "VS Code",
    "VS扣德": "VS Code",
    "微艾斯扣德": "VS Code",
    "维艾斯扣德": "VS Code",
    "微爱死扣德": "VS Code",
    "V S 扣的": "VS Code",
    "艾奇浏览器": "Edge 浏览器",
    "埃奇浏览器": "Edge 浏览器",
    "爱奇浏览器": "Edge 浏览器",
    "挨奇浏览器": "Edge 浏览器",
    "克洛姆浏览器": "Chrome 浏览器",
    "克罗姆浏览器": "Chrome 浏览器",
    "酷荣浏览器": "Chrome 浏览器",
    "吉特哈布": "GitHub",
    "派查姆": "PyCharm",
    "诺特派德": "Notepad",
    "埃克塞尔": "Excel",
    "帕瓦波因特": "PowerPoint",
    "菲格玛": "Figma",
    "沃德文档": "Word 文档",
    "飞舒": "飞书",
    "顶顶": "钉钉",
}

# Filler phrases safe to strip outside quoted spans and write payloads.
FILLER_PHRASES: tuple[str, ...] = (
    "那个那个",
    "这个这个",
    "就是说",
    "怎么说呢",
    "嗯",
    "呃",
)

# Multi-character phrases that must not be collapsed when repeated.
ALLOWED_PHRASE_REDUPLICATIONS: frozenset[str] = frozenset(
    {
        "哈哈",
        "呵呵",
        "嘻嘻",
        "嘿嘿",
        "谢谢",
        "拜拜",
        "妈妈",
        "爸爸",
        "哥哥",
        "姐姐",
        "弟弟",
        "妹妹",
        "刚刚",
        "常常",
        "慢慢",
        "好好",
        "多多",
        "看看",
        "试试",
    }
)

# Only collapse repeated single characters that are function words and never valid reduplications.
COLLAPSIBLE_SINGLE_CHARS: frozenset[str] = frozenset(
    {"请", "把", "我", "你", "从", "向", "往", "在", "的", "了"}
)

# Known top-level domains used to confirm a spoken sequence is genuinely a URL.
KNOWN_TLDS: frozenset[str] = frozenset(
    {"com", "org", "net", "cn", "edu", "gov", "io", "dev", "app", "co", "me", "ai", "local"}
)

# Triggers whose following text is literal content to be typed (never alter it).
_WRITE_TRIGGER_RE = re.compile(r"(写上|输入|打上|填|写)")

# Protected quoted spans inside the command prefix.
_QUOTED_RE = re.compile(r"([“「『][^”」』]*[”」』]|\"[^\"]*\")")

_CN_DIGIT_MAP: dict[str, int] = {
    "零": 0,
    "〇": 0,
    "洞": 0,
    "一": 1,
    "幺": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

_CN_UNIT_MAP: dict[str, int] = {
    "十": 10,
    "百": 100,
    "千": 1000,
    "万": 10000,
}

_CHINESE_PORT_CHARS = "".join(_CN_DIGIT_MAP) + "".join(_CN_UNIT_MAP)
_PORT_TOKEN = rf"(?:\d{{1,5}}|[{_CHINESE_PORT_CHARS}]{{1,6}})"
_TLD_ALT = "|".join(sorted(KNOWN_TLDS, key=len, reverse=True))
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_SPOKEN_DOT = r"\s*(?:点|\.)\s*"
_SPOKEN_SLASH = r"\s*(?:斜杠|/)\s*"
_SPOKEN_COLON = r"\s*(?:冒号|:)\s*"
_WWW_PREFIX = r"(?:(?:三|3)\s*[Ww]\s*点|www\s*(?:点|\.)?)\s*"
_SCHEME_PREFIX = r"(?:https?|HTTP[Ss]?)\s*(?:冒号\s*(?:斜杠\s*斜杠|双斜杠)|://)\s*"
_PATH_SEG = r"[A-Za-z0-9._~%\-]+"
_PATH_TAIL = rf"(?:{_SPOKEN_SLASH}{_PATH_SEG})*"
_PORT_TAIL = rf"(?:{_SPOKEN_COLON}{_PORT_TOKEN})?"

# Matches clearly spoken URLs:
# 1. With explicit scheme (http/https 冒号斜杠斜杠 ...)
# 2. Spoken IPv4 127 点 0 点 0 点 1 [冒号 port] [斜杠 path]
# 3. localhost [冒号 port] [斜杠 path]
# 4. [三 W 点] domain 点 tld [冒号 port] [斜杠 path]
_URL_CANDIDATE_RE = re.compile(
    rf"(?P<url>"
    rf"(?:{_SCHEME_PREFIX})"
    rf"(?:(?:127{_SPOKEN_DOT}0{_SPOKEN_DOT}0{_SPOKEN_DOT}1)|localhost|{_LABEL}(?:{_SPOKEN_DOT}{_LABEL})+)"
    rf"{_PORT_TAIL}{_PATH_TAIL}"
    rf"|"
    rf"(?:127{_SPOKEN_DOT}0{_SPOKEN_DOT}0{_SPOKEN_DOT}1){_PORT_TAIL}{_PATH_TAIL}"
    rf"|"
    rf"localhost(?:{_SPOKEN_COLON}{_PORT_TOKEN}){_PATH_TAIL}"
    rf"|"
    rf"localhost(?:{_SPOKEN_SLASH}{_PATH_SEG})+"
    rf"|"
    rf"(?:{_WWW_PREFIX})?{_LABEL}(?:{_SPOKEN_DOT}{_LABEL})*{_SPOKEN_DOT}(?:{_TLD_ALT})(?![A-Za-z0-9]){_PORT_TAIL}{_PATH_TAIL}"
    rf")"
)


@dataclass(frozen=True)
class NormalizedText:
    """Result of normalizing a speech transcript."""

    text: str
    changes: list[str] = field(default_factory=list)


def _parse_port(raw: str) -> str | None:
    """Parse an Arabic or Chinese spoken port number in [1, 65535]."""
    s = raw.strip()
    if not s:
        return None
    if s.isdigit():
        val = int(s)
        return str(val) if 1 <= val <= 65535 else None

    if any(u in s for u in _CN_UNIT_MAP):
        # Place-value form such as "三千" -> 3000, "八千零八十" -> 8080.
        total = 0
        current = 0
        for ch in s:
            if ch in _CN_DIGIT_MAP:
                current = _CN_DIGIT_MAP[ch]
            elif ch in _CN_UNIT_MAP:
                unit = _CN_UNIT_MAP[ch]
                if current == 0:
                    current = 1
                total += current * unit
                current = 0
            else:
                return None
        total += current
        return str(total) if 1 <= total <= 65535 else None

    # Digit-by-digit form such as "八零八零" -> 8080, "五一七三" -> 5173.
    digits: list[str] = []
    for ch in s:
        d = _CN_DIGIT_MAP.get(ch)
        if d is None:
            return None
        digits.append(str(d))
    val = int("".join(digits))
    return str(val) if 1 <= val <= 65535 else None


def _normalize_url_span(raw: str) -> str:
    """Convert a matched spoken URL candidate into standard URL syntax."""
    s = raw.strip()
    # Scheme prefix
    s = re.sub(
        r"^(https?)\s*(?:冒号\s*(?:斜杠\s*斜杠|双斜杠)|://)\s*",
        lambda m: f"{m.group(1).lower()}://",
        s,
        flags=re.IGNORECASE,
    )
    # Leading www prefix
    s = re.sub(
        r"(^|://)(?:(?:三|3)\s*[Ww]\s*点|www\s*(?:点|\.)?)\s*",
        lambda m: f"{m.group(1)}www.",
        s,
    )
    # Spoken dots and slashes
    s = re.sub(r"\s*点\s*", ".", s)
    s = re.sub(r"\s*斜杠\s*", "/", s)

    # Spoken or literal port after colon
    def _replace_port(m: re.Match[str]) -> str:
        parsed = _parse_port(m.group(1))
        return f":{parsed}" if parsed is not None else m.group(0)

    s = re.sub(rf"\s*(?:冒号|:)\s*({_PORT_TOKEN})", _replace_port, s)
    # Remove spaces around dots/slashes that appeared in the spoken form.
    s = re.sub(r"\s*\.\s*", ".", s)
    s = re.sub(r"\s*/\s*", "/", s)
    return s


def _normalize_fillers(text: str, changes: list[str]) -> str:
    """Remove safe filler phrases at start or mid-sentence."""
    out = text
    # Sort longest first so "那个那个" matches cleanly as one phrase.
    for phrase in sorted(FILLER_PHRASES, key=len, reverse=True):
        esc = re.escape(phrase)
        pattern = re.compile(rf"(?:^|(?<=[，,。；;、\s])){esc}[，,、\s]*|{esc}[，,、\s]*")

        def _drop(m: re.Match[str], p: str = phrase) -> str:
            changes.append(f"去除口头语：{p}")
            return ""

        out = pattern.sub(_drop, out)
    return out


def _normalize_duplicates(text: str, changes: list[str]) -> str:
    """Collapse consecutive duplicate command words while preserving normal reduplications."""
    out = text

    # Multi-character consecutive repeats (2..4 Chinese chars), excluding allowlist.
    multi_re = re.compile(r"([\u4e00-\u9fff]{2,4})\1+")

    def _dedup_multi(m: re.Match[str]) -> str:
        word = m.group(1)
        if word in ALLOWED_PHRASE_REDUPLICATIONS or word in ("斜杠", "零点", "点零"):
            return m.group(0)
        # Skip single repeated character doubled as a 2-char phrase (e.g. 看看看看? fine to keep conservative).
        if len(word) == 2 and word[0] == word[1]:
            return m.group(0)
        changes.append(f"去除重复：{m.group(0)} -> {word}")
        return word

    out = multi_re.sub(_dedup_multi, out)

    # Single function-word repeats only.
    single_chars = "".join(sorted(COLLAPSIBLE_SINGLE_CHARS))
    single_re = re.compile(rf"([{single_chars}])\1+")

    def _dedup_single(m: re.Match[str]) -> str:
        ch = m.group(1)
        changes.append(f"去除重复：{m.group(0)} -> {ch}")
        return ch

    out = single_re.sub(_dedup_single, out)
    return out


def _normalize_app_names(text: str, changes: list[str]) -> str:
    """Replace known misrecognized application names from APP_NAME_MAP."""
    out = text
    for wrong, right in sorted(APP_NAME_MAP.items(), key=lambda kv: len(kv[0]), reverse=True):
        if wrong in out:
            count = out.count(wrong)
            out = out.replace(wrong, right)
            for _ in range(count):
                changes.append(f"修正应用名：{wrong} -> {right}")
    return out


def _normalize_urls(text: str, changes: list[str]) -> str:
    """Restore spoken URLs only when clearly recognizable as a web address."""
    def _replace(m: re.Match[str]) -> str:
        raw = m.group("url")
        # Require at least one spoken token (点/斜杠/冒号/三 W) or nothing will change.
        if not any(tok in raw for tok in ("点", "斜杠", "冒号", "三 W", "三W", "3W", "3w", "三 w", "三w")):
            return raw
        fixed = _normalize_url_span(raw)
        # Ensure we didn't produce an obviously broken Chinese port token left behind.
        if "冒号" in fixed:
            return raw
        if fixed != raw:
            changes.append(f"还原网址：{raw.strip()} -> {fixed}")
            return fixed
        return raw

    return _URL_CANDIDATE_RE.sub(_replace, text)


def _tidy_spacing(text: str) -> str:
    """Clean up stray leading/trailing punctuation and repeated whitespace."""
    out = re.sub(r"[ \t]{2,}", " ", text)
    out = re.sub(r"^[，,、\s]+", "", out)
    out = re.sub(r"\s+([，,。；;！？!?])", r"\1", out)
    out = re.sub(r"([，,]){2,}", r"\1", out)
    return out.strip()


def _normalize_unquoted(segment: str, changes: list[str]) -> str:
    """Normalize a single non-quoted, non-payload text segment."""
    if not segment:
        return segment
    out = segment
    joined = re.sub(r"(?<![A-Za-z])[A-Za-z](?: [A-Za-z])+(?![A-Za-z])", lambda m: m.group(0).replace(" ", ""), out)
    if joined != out:
        changes.append("合并逐个念出的字母")
        out = joined
    out = _normalize_fillers(out, changes)
    out = _normalize_urls(out, changes)
    out = _normalize_app_names(out, changes)
    out = _normalize_duplicates(out, changes)
    return out


def _normalize_prefix(prefix: str, changes: list[str]) -> str:
    """Normalize command prefix while keeping quoted spans verbatim."""
    parts = _QUOTED_RE.split(prefix)
    rebuilt: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            # Quoted span: leave untouched.
            rebuilt.append(part)
        else:
            rebuilt.append(_normalize_unquoted(part, changes))
    return _tidy_spacing("".join(rebuilt))


def _split_write_payload(text: str) -> tuple[str, str]:
    """Split text into (command_prefix, trigger_and_verbatim_payload).

    When a write/input trigger appears, everything starting at that trigger is kept
    verbatim so dictated text (including fillers) is never altered.
    """
    m = _WRITE_TRIGGER_RE.search(text)
    if m is None:
        return text, ""
    return text[: m.start()], text[m.start() :]


def normalize(text: str) -> NormalizedText:
    """Normalize a Chinese speech recognition transcript into a cleaner command.

    Returns a ``NormalizedText`` containing the normalized ``text`` and a list of
    human-readable ``changes`` applied. The function is pure and idempotent.
    """
    if not text:
        return NormalizedText(text="", changes=[])

    changes: list[str] = []
    prefix, tail = _split_write_payload(text)

    if tail:
        norm_prefix = _normalize_prefix(prefix, changes)
        # Preserve a single separator space if the original had space before the trigger
        # and the normalized prefix is non-empty.
        if norm_prefix and prefix and prefix[-1].isspace() and not tail[0].isspace():
            result = norm_prefix + " " + tail
        else:
            result = norm_prefix + tail
    else:
        result = _normalize_prefix(prefix, changes)

    if not changes:
        return NormalizedText(text=text, changes=[])
    return NormalizedText(text=result, changes=changes)
