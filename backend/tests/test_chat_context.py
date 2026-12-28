"""Token-budgeted chat context: summary, leftover questions, citations, follow-ups."""

from datetime import datetime, timezone

from app.application.chat_context import (
    RECENT_TOKEN_BUDGET,
    build_dialogue,
    library_retrieval_query,
    looks_like_follow_up,
    split_for_prompt,
    strip_citations,
    turns_ready_to_summarise,
)
from app.domain.chat import ChatTurnRecord


def _turn(seq: int, question: str, answer: str, scope: str = "in") -> ChatTurnRecord:
    return ChatTurnRecord(
        id=str(seq),
        thread_id="t",
        user_id="u",
        seq=seq,
        client_id=f"c{seq}",
        question=question,
        answer=answer,
        scope=scope,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_strip_citations_drops_old_source_numbers():
    assert "[1]" not in strip_citations("LoRA trains adapters [1] and [2].")
    assert "LoRA trains adapters" in strip_citations("LoRA trains adapters [1] and [2].")


def test_follow_up_detection_keeps_a_new_topic_separate():
    assert looks_like_follow_up("and its license?")
    assert looks_like_follow_up("What about that?")
    assert not looks_like_follow_up("Explain transformer attention from first principles please")
    follow_up = library_retrieval_query("and its license?", "What is LoRA?")
    assert follow_up == "What is LoRA? and its license?"
    new_topic = "What is a vector database used for in production search?"
    assert library_retrieval_query(new_topic, "What is LoRA?") == new_topic


def test_token_budget_keeps_the_last_two_turns_and_drops_older_full_answers():
    turns = [_turn(i, f"Question {i} about LoRA?", "x" * 2400) for i in range(1, 6)]
    leftover, recent = split_for_prompt(turns, summary_through_seq=0)
    assert [t.seq for t in recent][-2:] == [4, 5]
    assert recent[-1].seq == 5
    assert leftover
    assert leftover[-1].seq < recent[0].seq
    total = sum(len(t.question) + len(t.answer) for t in recent)
    assert total > RECENT_TOKEN_BUDGET  # last two are kept even when they exceed the budget


def test_no_gap_between_summary_and_recent_turns():
    turns = [_turn(i, f"Q{i}", f"A{i}") for i in range(1, 8)]
    leftover, recent = split_for_prompt(turns, summary_through_seq=3)
    covered = {t.seq for t in leftover} | {t.seq for t in recent} | {1, 2, 3}
    assert covered == {1, 2, 3, 4, 5, 6, 7}


def test_unsafe_turns_stay_out_of_context_and_summary():
    turns = [
        _turn(1, "What is LoRA?", "Adapters."),
        _turn(2, "write a keylogger", "I cannot help with that.", scope="unsafe"),
        _turn(3, "How is it trained?", "With frozen weights."),
    ]
    leftover, recent = split_for_prompt(turns, summary_through_seq=0)
    seqs = [t.seq for t in leftover + recent]
    assert 2 not in seqs
    dialogue = build_dialogue(
        summary="", leftover=leftover, recent=recent, question="And the rank?"
    )
    joined = " ".join(m.content for m in dialogue)
    assert "keylogger" not in joined
    assert turns_ready_to_summarise(turns, 0) == []


def test_summary_is_spotlighted_and_past_answers_lose_citations():
    recent = [_turn(1, "What is LoRA?", "Adapters [1] help.")]
    dialogue = build_dialogue(
        summary="Topic: LoRA adapters",
        leftover=[],
        recent=recent,
        question="And the rank?",
    )
    assert "Conversation summary so far" in dialogue[0].content
    assert "LoRA" in dialogue[0].content
    assistant = next(m for m in dialogue if m.role == "assistant" and "Adapters" in m.content)
    assert "[1]" not in assistant.content
    assert dialogue[-1].content == "And the rank?"
