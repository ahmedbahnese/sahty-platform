"""Conversation-context compaction for Saheaty AI.

The browser owns the live conversation (unless the signed-in user explicitly
opts into saving it), so every request may carry the whole session history.
Sending that verbatim forever would eventually exceed provider limits and
slow replies down.  This module therefore keeps recent turns verbatim and
progressively condenses older turns into a structured, extractive summary.

The summary is deliberately deterministic: it never calls another model,
never consumes quota, and only reuses words already present in the
conversation.  It preserves the pieces follow-up questions usually refer
to -- symptoms and answers, attachment analyses, voice transcripts, record
actions, open questions and numbers -- while making clear that hypotheses
are not established facts and that later corrections win.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional


MAX_HISTORY_ITEMS = 80
MAX_ITEM_CHARS = 8000
DEFAULT_CONTEXT_CHARS = 9000
RECENT_VERBATIM = 12

_ALLOWED_KINDS = {
    'text', 'voice', 'attachment', 'attachment_analysis',
    'record_action', 'symptom', 'summary',
}

_CONTEXT_INSTRUCTION = (
    'تعليمات ربط المحادثة: هذه محادثة واحدة متصلة. اربط كل رسالة جديدة '
    'بما سبقها من أعراض وإجابات وتحليلات مرفقات ونصوص صوتية مفرّغة '
    'وأوامر منفذة في الملف، ولا تطلب من المستخدم إعادة شرح معلومة قالها '
    'بالفعل. الرسائل القصيرة مثل «طب والتحليل؟» أو «هو خطير؟» أو «أيوه» '
    'تُفهم من آخر سياق ذي صلة وأسئلة المتابعة المفتوحة. ميّز بين ما صرّح '
    'به المستخدم أو ظهر في مرفق، وبين الاحتمالات والانطباعات الأولية؛ '
    'ولا تعامل الاحتمال كحقيقة. إذا صحّح المستخدم معلومة سابقة فالتصحيح '
    'الأحدث هو المعتمد. عند طلب ملخص الحالة لخّص المحادثة كلها: الشكوى '
    'والتطور، المرفقات ونتائجها، ما نُفّذ في الملف، الأسئلة أو المعلومات '
    'الناقصة، والخطوة التالية، من غير إضافة معلومة غير موجودة.'
)

_IMPORTANT_RE = re.compile(
    r'(حساسي|دواء|أدوية|جرع|سكر|ضغط|حمل|حامل|عمر|سن|يوم|أسبوع|شهر|'
    r'ألم|وجع|حرارة|سخوني|تنفس|نهجان|زرق|نزيف|قيء|إسهال|دوخة|'
    r'تحليل|أشعة|روشتة|وصفة|تقرير|هيموغلوبين|كرياتينين|'
    r'تم (?:إضافة|حذف|حفظ|تسجيل)|أضفت|حذفت|مسجل|لا يوجد|معنديش|'
    r'\d)', re.IGNORECASE)
_QUESTION_RE = re.compile(r'[؟?]')
_SENTENCE_RE = re.compile(r'(?<=[.!؟?\n])\s+')
_SPACE_RE = re.compile(r'[ \t]+')


def _clean_text(value: Any, limit: int = MAX_ITEM_CHARS) -> str:
    if not isinstance(value, str):
        return ''
    text = value.replace('\x00', '').strip()
    # Keep line structure (lab tables / analyses) but collapse runaway
    # horizontal whitespace and blank-line runs.
    text = _SPACE_RE.sub(' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text[:limit].strip()


def normalize_history(raw: Any) -> List[Dict[str, str]]:
    """Validate history from JSON, multipart JSON, or an in-process list."""
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []

    clean: List[Dict[str, str]] = []
    for item in raw[-MAX_HISTORY_ITEMS:]:
        if not isinstance(item, dict):
            continue
        role = item.get('role')
        if role == 'bot':
            role = 'assistant'
        if role not in ('user', 'assistant'):
            continue
        content = _clean_text(item.get('content'))
        if not content:
            continue
        entry = {'role': role, 'content': content}
        kind = str(item.get('kind') or '').strip().lower()
        if kind in _ALLOWED_KINDS:
            entry['kind'] = kind
        label = _clean_text(item.get('label'), 120)
        if label:
            entry['label'] = label
        clean.append(entry)
    return clean


def _normalized_for_compare(text: str) -> str:
    return re.sub(r'\s+', ' ', (text or '').strip().lower())


def _drop_duplicate_current(history: List[Dict[str, str]],
                            current_input: Optional[str]) -> List[Dict[str, str]]:
    """Some clients include the just-sent turn in history as well.

    Drop only a trailing exact duplicate; older repetitions are meaningful
    conversation and stay.
    """
    if not history or not current_input:
        return history
    last = history[-1]
    if last['role'] == 'user' and _normalized_for_compare(last['content']) == \
            _normalized_for_compare(current_input):
        return history[:-1]
    return history


def _sentences(text: str) -> List[str]:
    parts = []
    for chunk in _SENTENCE_RE.split(text.replace('\r', '')):
        chunk = ' '.join(chunk.split()).strip(' -\t')
        if chunk:
            parts.append(chunk)
    return parts


def _condense_turn(entry: Dict[str, str], limit: int) -> str:
    """Extractive one-turn condensation preserving salient sentences."""
    content = entry['content']
    if len(content) <= limit:
        return content

    sentences = _sentences(content)
    if not sentences:
        return content[:limit].rstrip() + '…'

    chosen: List[str] = []
    used = 0

    def add(sentence: str) -> None:
        nonlocal used
        sentence = sentence.strip()
        if not sentence or sentence in chosen:
            return
        room = limit - used - (1 if chosen else 0)
        if room <= 20:
            return
        if len(sentence) > room:
            sentence = sentence[:room].rstrip() + '…'
        chosen.append(sentence)
        used += len(sentence) + (1 if len(chosen) > 1 else 0)

    # First sentence gives the topic; important/numbered/question sentences
    # carry the facts a short follow-up is likely to reference.
    add(sentences[0])
    for sentence in sentences[1:]:
        if _IMPORTANT_RE.search(sentence) or _QUESTION_RE.search(sentence):
            add(sentence)
    if len(chosen) == 1:
        for sentence in sentences[1:]:
            add(sentence)
            if used >= limit:
                break
    return ' '.join(chosen)[:limit].rstrip()


def _turn_label(entry: Dict[str, str]) -> str:
    kind = entry.get('kind')
    label = entry.get('label')
    if kind == 'attachment':
        return f"مرفق أرسله المستخدم{(' — ' + label) if label else ''}"
    if kind == 'attachment_analysis':
        return f"تحليل مرفق سابق{(' — ' + label) if label else ''}"
    if kind == 'voice':
        return 'رسالة صوتية مفرّغة من المستخدم'
    if kind == 'record_action':
        return 'نتيجة تنفيذ في الملف الطبي'
    if kind == 'symptom':
        return 'أعراض/إجابة متابعة من المستخدم'
    return 'المستخدم' if entry['role'] == 'user' else 'المساعد'


def _summarize_older(entries: Iterable[Dict[str, str]], budget: int) -> str:
    entries = list(entries)
    if not entries or budget <= 0:
        return ''

    header = (
        'ملخص تدريجي للجزء الأقدم من نفس المحادثة (النصوص الأحدث منه '
        'تأتي بعده حرفياً). استخدمه للربط فقط؛ الاحتمالات فيه ليست حقائق '
        'مؤكدة، وأي تصحيح أحدث يلغي ما قبله:'
    )
    # Allocate progressively: more room to attachment analyses and record
    # actions, less to ordinary short turns.  If there are very many turns,
    # each one still contributes its salient sentence instead of the oldest
    # turns disappearing entirely.
    weights = []
    for entry in entries:
        if entry.get('kind') in ('attachment_analysis', 'record_action'):
            weights.append(2.2)
        elif entry['role'] == 'user':
            weights.append(1.25)
        else:
            weights.append(1.0)
    total_weight = sum(weights) or 1.0
    available = max(0, budget - len(header) - 2)

    lines = [header]
    for entry, weight in zip(entries, weights):
        share = int(available * weight / total_weight)
        # A floor keeps every older turn represented; the final hard cap
        # below protects the provider budget if floors collectively exceed it.
        share = max(90, min(700, share))
        condensed = _condense_turn(entry, share)
        if condensed:
            lines.append(f"- {_turn_label(entry)}: {condensed}")

    summary = '\n'.join(lines)
    if len(summary) > budget:
        # Preserve both ends: the opening facts (diagnosis, medicines,
        # attachment results) and the end closest to the verbatim turns.
        body = '\n'.join(lines[1:])
        marker = '\n- [اختصر النظام تفاصيل وسيطة أقدم]\n'
        room = max(0, budget - len(header) - len(marker) - 1)
        head = body[:room // 2].rstrip()
        tail = body[-(room - len(head)):].lstrip() if room > len(head) else ''
        summary = header + '\n' + head + marker + tail
    return summary[:budget].rstrip()


def compact_history(history: Any,
                    current_input: Optional[str] = None,
                    max_chars: int = DEFAULT_CONTEXT_CHARS,
                    recent_limit: int = RECENT_VERBATIM) -> List[Dict[str, str]]:
    """Return model-ready messages: instruction + summary + recent turns."""
    entries = _drop_duplicate_current(normalize_history(history), current_input)
    messages: List[Dict[str, str]] = [
        {'role': 'system', 'content': _CONTEXT_INSTRUCTION},
    ]
    if not entries:
        return messages

    total = sum(len(e['content']) for e in entries)
    if len(entries) <= recent_limit and total <= max_chars:
        for entry in entries:
            content = entry['content']
            if entry.get('kind') in ('attachment', 'attachment_analysis', 'voice', 'record_action'):
                content = f"[{_turn_label(entry)}]\n{content}"
            messages.append({'role': entry['role'], 'content': content})
        return messages

    # Choose the largest recent tail that leaves a useful summary budget.
    recent = entries[-recent_limit:]
    while len(recent) > 4 and sum(len(e['content']) for e in recent) > max_chars * 0.72:
        recent = recent[1:]
    older = entries[:len(entries) - len(recent)]

    recent_chars = sum(len(e['content']) for e in recent)
    # Reserve room for the older summary even when recent analyses are long;
    # recent turns are condensed proportionally below instead of pushing
    # the summary (and the linking facts in it) out entirely.
    summary_budget = max(1500, max_chars - min(recent_chars, int(max_chars * 0.72)))
    summary = _summarize_older(older, summary_budget)
    if summary:
        messages.append({'role': 'system', 'content': summary})

    recent_budget = max(1200, max_chars - len(summary))
    for entry in recent:
        content = entry['content']
        if recent_chars > recent_budget:
            cap = max(350, int(len(content) * recent_budget / recent_chars))
        else:
            cap = max(1200, int(max_chars * 0.45))
        if len(content) > cap:
            prefix = f"[{_turn_label(entry)} — نص مختصر مع الحفاظ على النقاط المهمة]\n"
            content = prefix + _condense_turn(entry, max(120, cap - len(prefix)))
        elif entry.get('kind') in ('attachment', 'attachment_analysis', 'voice', 'record_action'):
            content = f"[{_turn_label(entry)}]\n{content}"
        messages.append({'role': entry['role'], 'content': content})
    return messages


def history_context_text(history: Any, max_chars: int = 6000) -> str:
    """Plain-text context for attachment analysis prompts."""
    messages = compact_history(history, max_chars=max_chars, recent_limit=12)
    parts = []
    for message in messages[1:]:  # skip the generic instruction
        if message['role'] == 'system':
            parts.append(message['content'])
        else:
            speaker = 'المستخدم' if message['role'] == 'user' else 'المساعد'
            parts.append(f"{speaker}: {message['content']}")
    return '\n'.join(parts)[:max_chars].rstrip()


def is_summary_request(text: str) -> bool:
    normalized = _normalized_for_compare(text)
    return any(phrase in normalized for phrase in (
        'لخص', 'ملخص المحادثة', 'ملخص الحالة', 'لخصلي', 'لخص لي',
        'summarize', 'summary of',
    ))
