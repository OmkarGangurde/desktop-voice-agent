"""Unit tests for Mama's offline RAG knowledge base (creator, resume, capabilities, privacy)."""

from __future__ import annotations

from pathlib import Path

from backend.memory.knowledge import retrieve_knowledge, seed_creator_memories
from backend.memory.store import AppStore


def test_creator_and_resume_rag_retrieval() -> None:
    chunks, private = retrieve_knowledge("Who created you?")
    assert any("Omkar Sunil Gangurde" in c.text for c in chunks)
    assert private is False

    proj_chunks, _ = retrieve_knowledge("What are Omkar's AI projects like Qwen Chat Studio?")
    assert any("Qwen Chat Studio" in c.text for c in proj_chunks)

    edu_chunks, _ = retrieve_knowledge("Where does Omkar study and what is his CGPA?")
    assert any("8.10" in c.text and "Raisoni" in c.text for c in edu_chunks)

    cap_chunks, _ = retrieve_knowledge("What are your capabilities and limitations?")
    topics = {c.topic for c in cap_chunks}
    assert "capabilities" in topics or "constraints" in topics

    priv_chunks, has_private = retrieve_knowledge("What is Omkar's phone number and email?")
    assert has_private is True
    assert any("github.com/OmkarGangurde" in c.text for c in priv_chunks)
    assert all("9325908442" not in c.text for c in priv_chunks)


def test_seed_creator_memories_idempotent(tmp_path: Path) -> None:
    st = AppStore(db_path=tmp_path / "mem.sqlite")
    added1 = seed_creator_memories(st)
    assert added1 == 3
    added2 = seed_creator_memories(st)
    assert added2 == 0
    keys = {m["key"] for m in st.list_memories()}
    assert {"creator_name", "creator_role", "creator_reason"}.issubset(keys)
