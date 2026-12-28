"""Apply the changes of the model to the current reply preview (RAG §7.8).

The model names the exact old text of every change, and this module does the rest.
So a sentence that nobody named can never get lost or change (MEMORY D-348).

A sentence goes from border to border: the start or the end of a line, the name of a
section, or one of the signs "।", "?" and "!". A dot is no border, because dates and
amounts have dots. So "60" never finds the sentence with "1960".

All old texts are looked up in the preview as the model sees it. Then the changes come
in a fixed order: replace, remove, add. One wrong change refuses all of them.

All functions are pure. No log line and no error holds a text (SECURITY §15).
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Final

from app.features.letters.answer_checks import collapse_spaces, has_visible_text
from app.features.replies.constants import (
    MAX_OPEN_QUESTION_CHARACTERS,
    MAX_OPEN_QUESTIONS,
)
from app.features.replies.letter_facts import find_lost_values
from app.features.replies.named_values import (
    NamedValues,
    find_unnamed_values,
    read_named_values,
)
from app.features.replies.preview_change_forms import (
    PreviewChangeList,
    PreviewChangeReason,
    RefusedPreviewChange,
    UpdateReplyPreviewToolInput,
)
from app.features.replies.preview_sections import (
    ATTACHMENTS_HEADING,
    NO_ATTACHMENT,
    SECTION_HEADING,
    PreviewSection,
    has_section_name,
    is_attachment_line,
    read_section,
)
from app.features.replies.reply_preview import find_preview_text_problem
from app.integrations.llm.answers import LlmAnswerProblem, clean_model_text

_END_SIGNS: Final = "।?!"
_CLOSING_SIGNS: Final = r"[)\]\"'”’»*_]*"
_SENTENCE: Final = re.compile(
    f"[^{_END_SIGNS}]*[{_END_SIGNS}]+{_CLOSING_SIGNS}|[^{_END_SIGNS}]+"
)
_ENDS_WITH_SIGN: Final = re.compile(rf"[{_END_SIGNS}]{_CLOSING_SIGNS}$")
# No number such as "1.": it can be the day of a date.
_LIST_SIGN: Final = re.compile(r"[ \t]*[-*•–—·][ \t]+")
_WRITTEN_LIST_SIGN: Final = "- "

# Both never stand in a cleaned text. The second one stands between two sections, so
# no old text can reach from one section into the next one.
_BETWEEN_SENTENCES: Final = "\x00"
_BETWEEN_SECTIONS: Final = "\x01"

_REASON_BY_TEXT_PROBLEM: Final = {
    LlmAnswerProblem.MISSING_TEXT: PreviewChangeReason.PREVIEW_EMPTY,
    LlmAnswerProblem.TOO_LONG: PreviewChangeReason.PREVIEW_TOO_LONG,
    LlmAnswerProblem.NOT_BENGALI: PreviewChangeReason.PREVIEW_NOT_BENGALI,
}


# `repr=False` on every class here: the data are texts of the user (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ChangedPreview:
    """The preview and its questions after all changes."""

    preview_text: str
    open_questions: tuple[str, ...]


@dataclass(frozen=True, kw_only=True, repr=False)
class PreviewDifference:
    """What a reader of the preview finds as new or gone.

    A replaced sentence is in both lists: with its new and with its old text.
    """

    new_sentences: tuple[str, ...]
    removed_sentences: tuple[str, ...]
    new_attachments: tuple[str, ...]
    removed_attachments: tuple[str, ...]
    new_questions: tuple[str, ...]


@dataclass(kw_only=True, repr=False)
class _Sentence:
    # `gap` is the space before the text.
    gap: str
    text: str
    is_removed: bool = False


@dataclass(kw_only=True, repr=False)
class _Line:
    # Together, the parts are exactly the stored line. In the section of the
    # attachments, the whole line is one sentence.
    section: PreviewSection | None
    heading: str = ""
    list_sign: str = ""
    sentences: list[_Sentence] = field(default_factory=list)
    end: str = ""

    def write(self) -> str:
        sentences = "".join(sentence.gap + sentence.text for sentence in self.sentences)
        return f"{self.heading}{self.list_sign}{sentences}{self.end}"


def apply_preview_changes(
    preview_text: str,
    open_questions: Sequence[str],
    changes: UpdateReplyPreviewToolInput,
    *,
    source_texts: Iterable[str],
) -> ChangedPreview | tuple[RefusedPreviewChange, ...]:
    """Apply all changes, or none of them.

    Args:
        preview_text: The current text.
        open_questions: The current questions.
        changes: The checked input of the tool.
        source_texts: What the model got beside the preview and its questions. A new
            text can only have a date or a number that stands in one of all these
            texts.

    Returns:
        The new version. Or every change that is wrong, with its reason.
    """
    named_values = read_named_values((preview_text, *open_questions, *source_texts))
    lines = _read_lines(preview_text)
    problems = [
        *_change_sentences(lines, changes, named_values),
        *_remove_attachments(lines, changes.removed_attachments),
    ]
    questions, question_problems = _change_questions(
        open_questions, changes, named_values
    )
    # A moved text still stands there when its removal was wrong. "Already there" would
    # then tell the model not to send it again.
    are_removals_right = all(
        problem.reason == PreviewChangeReason.ALREADY_THERE for problem in problems
    )
    problems += _add_texts(
        lines, changes, named_values, checks_existing=are_removals_right
    )
    problems += question_problems
    if problems:
        return tuple(problems)

    new_text = "\n".join(line.write() for line in lines).strip()
    whole_problem = _find_whole_problem(preview_text, new_text, lines)
    if whole_problem is None and len(questions) > MAX_OPEN_QUESTIONS:
        whole_problem = PreviewChangeReason.TOO_MANY_QUESTIONS
    if new_text == preview_text.strip() and questions == tuple(open_questions):
        whole_problem = PreviewChangeReason.NOTHING_CHANGED
    if whole_problem is not None:
        return (
            RefusedPreviewChange(change_list=None, position=None, reason=whole_problem),
        )
    return ChangedPreview(preview_text=new_text, open_questions=questions)


def compare_previews(old: ChangedPreview, new: ChangedPreview) -> PreviewDifference:
    """Find what really differs between two versions of a preview.

    The calls of the model do not matter: a sentence that was sent again unchanged, or
    changed twice, appears correctly.

    Args:
        old: The version that the model got.
        new: The version after all accepted calls.

    Returns:
        Each text word for word, without the word for "no attachment". A sentence that
        stands at another place now is removed and new. A question that is gone is not
        listed: only an answer of the user takes it away.
    """
    old_lines = _read_lines(old.preview_text)
    new_lines = _read_lines(new.preview_text)
    new_sentences, removed_sentences = _compare_texts(
        _list_sentences(old_lines), _list_sentences(new_lines)
    )
    new_attachments, removed_attachments = _compare_texts(
        _list_attachments(old_lines), _list_attachments(new_lines)
    )
    old_question_keys = {_make_key(question) for question in old.open_questions}
    return PreviewDifference(
        new_sentences=new_sentences,
        removed_sentences=removed_sentences,
        new_attachments=new_attachments,
        removed_attachments=removed_attachments,
        new_questions=tuple(
            question
            for question in new.open_questions
            if _make_key(question) not in old_question_keys
        ),
    )


def _list_sentences(lines: Iterable[_Line]) -> list[_Sentence]:
    return [
        sentence
        for line in lines
        if line.section != PreviewSection.ATTACHMENTS
        for sentence in line.sentences
    ]


def _compare_texts(
    old: Sequence[_Sentence], new: Sequence[_Sentence]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    # First the new texts, then the removed ones.
    matcher = SequenceMatcher(
        None,
        [_make_key(item.text) for item in old],
        [_make_key(item.text) for item in new],
        autojunk=False,
    )
    new_texts: list[str] = []
    removed_texts: list[str] = []
    for kind, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if kind != "equal":
            removed_texts += [item.text for item in old[old_start:old_end]]
            new_texts += [item.text for item in new[new_start:new_end]]
    return tuple(new_texts), tuple(removed_texts)


# --- reading ---


def _read_lines(preview_text: str) -> list[_Line]:
    lines: list[_Line] = []
    section: PreviewSection | None = None
    for line_text in preview_text.splitlines():
        heading = SECTION_HEADING.match(line_text)
        if heading is not None:
            section = read_section(heading)
        heading_text = "" if heading is None else heading.group()
        rest = line_text[len(heading_text) :]
        list_sign = _LIST_SIGN.match(rest)
        list_sign_text = "" if list_sign is None else list_sign.group()
        sentences, end = _split_sentences(
            rest[len(list_sign_text) :],
            is_one_sentence=section == PreviewSection.ATTACHMENTS,
        )
        lines.append(
            _Line(
                section=section,
                heading=heading_text,
                list_sign=list_sign_text,
                sentences=sentences,
                end=end,
            )
        )
    return lines


def _split_sentences(
    text: str, *, is_one_sentence: bool = False
) -> tuple[list[_Sentence], str]:
    parts = [text] if is_one_sentence else _SENTENCE.findall(text)
    sentences: list[_Sentence] = []
    end = ""
    for part in parts:
        if has_visible_text(part):
            stripped_part = part.strip()
            gap, _, end = part.partition(stripped_part)
            sentences.append(_Sentence(gap=gap, text=stripped_part))
        else:
            # Only the last part can be empty: every other one has a sign.
            end = part
    return sentences, end


def _make_key(text: str) -> str:
    # The model gets the cleaned text, so it can copy only this one. "য়" has two forms.
    return collapse_spaces(unicodedata.normalize("NFC", clean_model_text(text)))


def _make_sentence_keys(text: str) -> list[str]:
    return [
        _make_key(sentence.text)
        for line in text.splitlines()
        for sentence in _split_sentences(_without_list_sign(line))[0]
    ]


def _without_list_sign(text: str) -> str:
    list_sign = _LIST_SIGN.match(text)
    return text if list_sign is None else text[list_sign.end() :]


def _list_key_forms(key: str) -> tuple[str, ...]:
    # A model often leaves out the sign at the end. The sentence is still complete.
    if _ENDS_WITH_SIGN.search(key):
        # Each form once: after "।)" nothing can be left out.
        return tuple(dict.fromkeys((key, key.rstrip(_END_SIGNS).rstrip())))
    return key, *(key + sign for sign in _END_SIGNS)


class _SentenceIndex:
    """Finds complete sentences, also several that stand side by side."""

    def __init__(self, lines: Iterable[_Line]) -> None:
        self._sentences: list[_Sentence] = []
        self._place_by_start: dict[int, int] = {}
        parts = [_BETWEEN_SENTENCES]
        length = 1
        for line in lines:
            if line.section == PreviewSection.ATTACHMENTS:
                continue
            new_parts = [_BETWEEN_SECTIONS, _BETWEEN_SENTENCES] if line.heading else []
            length += len(new_parts)
            for sentence in line.sentences:
                self._place_by_start[length - 1] = len(self._sentences)
                self._sentences.append(sentence)
                key = _make_key(sentence.text)
                new_parts += [key, _BETWEEN_SENTENCES]
                length += len(key) + 1
            parts += new_parts
        self._text = "".join(parts)

    def find(self, text: str) -> list[list[_Sentence]]:
        """Find the places of a text. It stops after the second one."""
        keys = _make_sentence_keys(text)
        if not keys:
            return []
        places: list[list[_Sentence]] = []
        for last_key in _list_key_forms(keys[-1]):
            wanted = _BETWEEN_SENTENCES.join(["", *keys[:-1], last_key, ""])
            start = self._text.find(wanted)
            while start >= 0 and len(places) < 2:
                place = self._place_by_start[start]
                places.append(self._sentences[place : place + len(keys)])
                start = self._text.find(wanted, start + 1)
        return places


# --- replacing and removing ---


def _change_sentences(
    lines: list[_Line],
    changes: UpdateReplyPreviewToolInput,
    named_values: NamedValues,
) -> list[RefusedPreviewChange]:
    index = _SentenceIndex(lines)
    problems: list[RefusedPreviewChange] = []
    named_sentences: set[int] = set()
    replacements: list[tuple[list[_Sentence], str]] = []

    for position, change in enumerate(changes.replaced_sentences, start=1):
        new_sentence = collapse_spaces(_without_list_sign(change.new_sentence))
        places = index.find(change.old_sentence)
        missing_values: tuple[str, ...] = ()
        reason = _find_form_problem(change.new_sentence)
        if reason is None and not places and index.find(new_sentence):
            # The same change again: it stands there already.
            reason = PreviewChangeReason.ALREADY_THERE
        if reason is None:
            reason = _find_place_problem(places, named_sentences)
        if reason is None:
            old_sentences = places[0]
            if _ENDS_WITH_SIGN.search(old_sentences[-1].text):
                new_sentence = _close_sentence(new_sentence)
            old_text = " ".join(sentence.text for sentence in old_sentences)
            missing_values = find_lost_values(
                old_text, new_sentence, changes.removed_values
            )
            unnamed_values = find_unnamed_values(new_sentence, named_values)
            if _make_key(old_text) == _make_key(new_sentence):
                reason = PreviewChangeReason.ALREADY_THERE
            elif unnamed_values:
                # First: "values missing" would tell the model to give up the old value.
                problems.append(
                    _refuse_unnamed(
                        PreviewChangeList.REPLACED_SENTENCES, position, unnamed_values
                    )
                )
                continue
            elif missing_values:
                reason = PreviewChangeReason.VALUES_MISSING
            else:
                replacements.append((old_sentences, new_sentence))
        if reason is not None:
            problems.append(
                RefusedPreviewChange(
                    change_list=PreviewChangeList.REPLACED_SENTENCES,
                    position=position,
                    reason=reason,
                    missing_values=missing_values,
                )
            )

    for position, old_sentence in enumerate(changes.removed_sentences, start=1):
        places = index.find(old_sentence)
        reason = _find_place_problem(places, named_sentences)
        if reason is not None:
            problems.append(
                _refuse(PreviewChangeList.REMOVED_SENTENCES, position, reason)
            )
            continue
        for sentence in places[0]:
            sentence.is_removed = True

    for old_sentences, new_sentence in replacements:
        old_sentences[0].text = new_sentence
        for sentence in old_sentences[1:]:
            sentence.is_removed = True
    _drop_removed_sentences(lines)
    return problems


def _find_place_problem(
    places: list[list[_Sentence]], named_sentences: set[int]
) -> PreviewChangeReason | None:
    if not places:
        return PreviewChangeReason.OLD_TEXT_NOT_FOUND
    if len(places) > 1:
        return PreviewChangeReason.STANDS_MORE_THAN_ONCE
    # By identity: two sentences with the same text are two sentences.
    new_names = {id(sentence) for sentence in places[0]}
    if named_sentences & new_names:
        return PreviewChangeReason.NAMED_TWICE
    named_sentences |= new_names
    return None


def _drop_removed_sentences(lines: list[_Line]) -> None:
    kept_lines: list[_Line] = []
    for line in lines:
        kept_sentences = [
            sentence for sentence in line.sentences if not sentence.is_removed
        ]
        if len(kept_sentences) < len(line.sentences):
            if kept_sentences:
                # The space at the start of the line stays as it was.
                kept_sentences[0].gap = line.sentences[0].gap
            elif line.heading:
                line.list_sign = line.end = ""
            else:
                continue
            line.sentences = kept_sentences
        kept_lines.append(line)
    lines[:] = kept_lines


# --- attachments ---


def _list_attachments(lines: Iterable[_Line]) -> list[_Sentence]:
    return [
        sentence
        for line in lines
        if line.section == PreviewSection.ATTACHMENTS
        for sentence in line.sentences
        if is_attachment_line(sentence.text)
    ]


def _remove_attachments(
    lines: list[_Line], removed_attachments: Sequence[str]
) -> list[RefusedPreviewChange]:
    attachments = _list_attachments(lines)
    problems: list[RefusedPreviewChange] = []
    removed_keys: set[str] = set()
    for position, removed_attachment in enumerate(removed_attachments, start=1):
        key = _make_key(_without_list_sign(removed_attachment))
        # Equal lines are one attachment, so all of them go.
        found = [item for item in attachments if _make_key(item.text) == key]
        if not found:
            reason = PreviewChangeReason.OLD_TEXT_NOT_FOUND
        elif key in removed_keys:
            reason = PreviewChangeReason.NAMED_TWICE
        else:
            removed_keys.add(key)
            for item in found:
                item.is_removed = True
            continue
        problems.append(
            _refuse(PreviewChangeList.REMOVED_ATTACHMENTS, position, reason)
        )
    if removed_keys and not problems:
        kept = [item.text for item in attachments if not item.is_removed]
        _write_attachments(lines, kept)
    return problems


def _write_attachments(lines: list[_Line], attachments: Sequence[str]) -> None:
    # Our own code writes the whole section, so its form is always the same.
    places = [
        place
        for place, line in enumerate(lines)
        if line.section == PreviewSection.ATTACHMENTS
    ]
    first_place = places[0] if places else len(lines)
    heading = lines[first_place].heading.rstrip() if places else ATTACHMENTS_HEADING
    if not _has_colon(heading):
        # "সংযুক্তি নেই" would be no heading any more.
        heading += ":"
    none_sentences = [] if attachments else [_Sentence(gap=" ", text=NO_ATTACHMENT)]
    new_lines = [
        _Line(
            section=PreviewSection.ATTACHMENTS,
            heading=heading,
            sentences=none_sentences,
        ),
        *(
            _Line(
                section=PreviewSection.ATTACHMENTS,
                list_sign=_WRITTEN_LIST_SIGN,
                sentences=[_Sentence(gap="", text=attachment)],
            )
            for attachment in attachments
        ),
    ]
    other_lines = [line for line in lines if line.section != PreviewSection.ATTACHMENTS]
    lines[:] = [
        *other_lines[:first_place],
        *new_lines,
        *other_lines[first_place:],
    ]


def _has_colon(heading: str) -> bool:
    return any(sign in heading for sign in ":ঃ：")


# --- adding ---


def _add_texts(
    lines: list[_Line],
    changes: UpdateReplyPreviewToolInput,
    named_values: NamedValues,
    *,
    checks_existing: bool,
) -> list[RefusedPreviewChange]:
    problems: list[RefusedPreviewChange] = []
    index = _SentenceIndex(lines)
    new_sentences: dict[str, str] = {}
    for position, added_sentence in enumerate(changes.added_sentences, start=1):
        sentence = _close_sentence(collapse_spaces(_without_list_sign(added_sentence)))
        key = _make_key(sentence)
        reason = _find_form_problem(added_sentence)
        if reason is None and (
            key in new_sentences or (checks_existing and index.find(sentence))
        ):
            reason = PreviewChangeReason.ALREADY_THERE
        if reason is None:
            new_sentences[key] = sentence
            unnamed_values = find_unnamed_values(sentence, named_values)
            if unnamed_values:
                problems.append(
                    _refuse_unnamed(
                        PreviewChangeList.ADDED_SENTENCES, position, unnamed_values
                    )
                )
        else:
            problems.append(
                _refuse(PreviewChangeList.ADDED_SENTENCES, position, reason)
            )

    attachments = [item.text for item in _list_attachments(lines)]
    known_keys = {_make_key(attachment) for attachment in attachments}
    new_attachments: dict[str, str] = {}
    for position, added_attachment in enumerate(changes.added_attachments, start=1):
        attachment = collapse_spaces(_without_list_sign(added_attachment))
        key = _make_key(attachment)
        reason = _find_form_problem(added_attachment)
        if reason is None and not is_attachment_line(attachment):
            # "নেই" is no document.
            reason = PreviewChangeReason.EMPTY_TEXT
        if reason is None and (
            key in new_attachments or (checks_existing and key in known_keys)
        ):
            reason = PreviewChangeReason.ALREADY_THERE
        if reason is None:
            new_attachments[key] = attachment
            unnamed_values = find_unnamed_values(attachment, named_values)
            if unnamed_values:
                problems.append(
                    _refuse_unnamed(
                        PreviewChangeList.ADDED_ATTACHMENTS, position, unnamed_values
                    )
                )
        else:
            problems.append(
                _refuse(PreviewChangeList.ADDED_ATTACHMENTS, position, reason)
            )

    if not problems:
        if new_sentences:
            _write_added_sentences(lines, list(new_sentences.values()))
        if new_attachments:
            _write_attachments(lines, [*attachments, *new_attachments.values()])
    return problems


def _write_added_sentences(lines: list[_Line], new_sentences: Sequence[str]) -> None:
    sentences = [
        _Sentence(gap=" " if number else "", text=text)
        for number, text in enumerate(new_sentences)
    ]
    content_places = [
        place
        for place, line in enumerate(lines)
        if line.section == PreviewSection.CONTENT
    ]
    if not content_places:
        # Without the section, before the attachments or at the end.
        place = next(
            (
                place
                for place, line in enumerate(lines)
                if line.section == PreviewSection.ATTACHMENTS
            ),
            len(lines),
        )
        lines.insert(place, _Line(section=None, sentences=sentences))
        return

    # Empty lines at the end of the section stay behind the new sentences.
    last_place = max(
        (place for place in content_places if lines[place].sentences),
        default=content_places[0],
    )
    last_line = lines[last_place]
    if not last_line.sentences:
        sentences[0].gap = "" if last_line.heading.endswith((" ", "\t")) else " "
        last_line.sentences = sentences
    elif last_line.list_sign or not _ENDS_WITH_SIGN.search(
        last_line.sentences[-1].text
    ):
        # On the same line, the new text would become a part of the old sentence.
        new_line = _Line(section=PreviewSection.CONTENT, sentences=sentences)
        lines.insert(last_place + 1, new_line)
    else:
        sentences[0].gap = " "
        last_line.sentences += sentences
        last_line.end = ""


# --- questions ---


def _change_questions(
    open_questions: Sequence[str],
    changes: UpdateReplyPreviewToolInput,
    named_values: NamedValues,
) -> tuple[tuple[str, ...], list[RefusedPreviewChange]]:
    problems: list[RefusedPreviewChange] = []
    old_keys = [_make_key(question) for question in open_questions]
    answered_keys: set[str] = set()
    for position, answered_question in enumerate(changes.answered_questions, start=1):
        key_forms = _list_key_forms(_make_key(_without_list_sign(answered_question)))
        found_keys = {key for key in old_keys if key in key_forms}
        if not found_keys:
            reason = PreviewChangeReason.OLD_TEXT_NOT_FOUND
        elif found_keys & answered_keys:
            reason = PreviewChangeReason.NAMED_TWICE
        else:
            answered_keys |= found_keys
            continue
        problems.append(_refuse(PreviewChangeList.ANSWERED_QUESTIONS, position, reason))
    checks_existing = not problems

    questions = [
        question
        for question, key in zip(open_questions, old_keys, strict=True)
        if key not in answered_keys
    ]
    known_keys = set(old_keys) - answered_keys if checks_existing else set()
    for position, new_question in enumerate(changes.new_questions, start=1):
        question = collapse_spaces(_without_list_sign(new_question))
        key = _make_key(question)
        new_reason = _find_form_problem(new_question)
        if new_reason is None and len(question) > MAX_OPEN_QUESTION_CHARACTERS:
            # Never cut: the user would get half a question.
            new_reason = PreviewChangeReason.QUESTION_TOO_LONG
        if new_reason is None and key in known_keys:
            new_reason = PreviewChangeReason.ALREADY_THERE
        if new_reason is not None:
            problems.append(
                _refuse(PreviewChangeList.NEW_QUESTIONS, position, new_reason)
            )
            continue
        unnamed_values = find_unnamed_values(question, named_values)
        if unnamed_values:
            problems.append(
                _refuse_unnamed(
                    PreviewChangeList.NEW_QUESTIONS, position, unnamed_values
                )
            )
        known_keys.add(key)
        questions.append(question)
    return tuple(questions), problems


# --- rules for a new text and for the whole preview ---


def _find_form_problem(new_text: str) -> PreviewChangeReason | None:
    if not has_visible_text(_without_list_sign(new_text)):
        return PreviewChangeReason.EMPTY_TEXT
    if len(new_text.splitlines()) > 1:
        return PreviewChangeReason.NOT_ONE_LINE
    if has_section_name(new_text):
        return PreviewChangeReason.HAS_SECTION_NAME
    return None


def _close_sentence(text: str) -> str:
    # Without a sign, the next sentence would become a part of this one.
    return text if _ENDS_WITH_SIGN.search(text) else f"{text}।"


def _find_whole_problem(
    old_text: str, new_text: str, lines: Sequence[_Line]
) -> PreviewChangeReason | None:
    text_problem = find_preview_text_problem(new_text)
    if text_problem is not None:
        return _REASON_BY_TEXT_PROBLEM[text_problem]
    lost_sections = _list_filled_sections(_read_lines(old_text)) - (
        _list_filled_sections(lines)
    )
    if lost_sections - {PreviewSection.ATTACHMENTS}:
        return PreviewChangeReason.SECTION_WOULD_BE_EMPTY
    return None


def _list_filled_sections(lines: Iterable[_Line]) -> set[PreviewSection]:
    return {
        line.section for line in lines if line.section is not None and line.sentences
    }


def _refuse(
    change_list: PreviewChangeList, position: int, reason: PreviewChangeReason
) -> RefusedPreviewChange:
    return RefusedPreviewChange(
        change_list=change_list, position=position, reason=reason
    )


def _refuse_unnamed(
    change_list: PreviewChangeList, position: int, unnamed_values: tuple[str, ...]
) -> RefusedPreviewChange:
    return RefusedPreviewChange(
        change_list=change_list,
        position=position,
        reason=PreviewChangeReason.VALUE_NOT_NAMED,
        unnamed_values=unnamed_values,
    )
