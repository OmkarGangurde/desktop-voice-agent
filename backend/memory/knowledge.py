"""Lightweight offline RAG knowledge base for Mama (creator, resume, capabilities & rules).

Zero PyTorch / zero external vector DB — uses fast (<2 ms) token-overlap + IDF
weighting so Mama accurately answers questions about its creator Omkar Sunil
Gangurde, its own PC-operator capabilities, and its strict safety constraints
both offline and online. Personal contact chunks carry ``private=True`` so callers
keep those queries strictly local on Ollama.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class KnowledgeChunk:
    id: str
    topic: str
    text: str
    keywords: tuple[str, ...]
    private: bool = False


KNOWLEDGE_BASE: tuple[KnowledgeChunk, ...] = (
    KnowledgeChunk(
        id="creator_identity",
        topic="creator",
        text=(
            "Mama was created by Omkar Sunil Gangurde as a personal hobby project. "
            "Omkar is a final-year B.Tech Computer Science and Engineering student (Class of 2027, 8.10 CGPA) "
            "at G H Raisoni University, Amravati, Maharashtra, based in Pune, Maharashtra, India. "
            "He specializes in full-stack web architecture, production AI/ML systems, and data pipelines."
        ),
        keywords=("creator", "created", "built", "made", "developer", "author", "owner", "omkar", "gangurde", "who", "hobby", "student", "btech", "cse"),
    ),
    KnowledgeChunk(
        id="creator_education",
        topic="education",
        text=(
            "Omkar's Education: Bachelor of Technology (B.Tech) in Computer Science and Engineering at "
            "G H Raisoni University, Amravati, Maharashtra (Aug 2023 – May 2027), CGPA 8.10 / 10.0. "
            "Relevant coursework: Data Structures & Algorithms, DBMS, Machine Learning, Data Analysis, "
            "Operating Systems, Computer Networks, and Object-Oriented Programming."
        ),
        keywords=("education", "college", "university", "raisoni", "amravati", "degree", "cgpa", "grade", "coursework", "study", "omkar", "graduation", "2027"),
    ),
    KnowledgeChunk(
        id="creator_skills",
        topic="skills",
        text=(
            "Omkar's Technical Skills — Languages: Python, TypeScript, JavaScript, SQL. "
            "Full-Stack & APIs: React.js, Next.js (14/15), Node.js, Express.js, FastAPI, GraphQL, REST APIs, Tailwind CSS. "
            "AI/ML & Data: Scikit-Learn, TensorFlow, PyTorch, Keras, OpenCV, Pandas, NumPy, Gemini AI, Ollama, RAG, FAISS, BM25. "
            "Databases & Tools: PostgreSQL (Neon Serverless), MySQL, MongoDB, Redis, IndexedDB, Git, GitHub, Vercel."
        ),
        keywords=("skills", "tech", "stack", "languages", "python", "typescript", "react", "nextjs", "fastapi", "ollama", "rag", "faiss", "bm25", "postgresql", "pytorch", "omkar"),
    ),
    KnowledgeChunk(
        id="creator_projects_ai",
        topic="projects",
        text=(
            "Omkar's Flagship AI Projects: "
            "(1) Qwen Chat Studio (Nov 2026) — Full-stack conversational AI platform (Next.js 15, TypeScript, Neon PostgreSQL, "
            "Ollama/Kaggle GPU serving Qwen 3.8 27B & DeepSeek, Auth.js v5, IndexedDB) scaling to 520+ daily inference sessions, "
            "with multi-tier real-time web grounding and automated .docx export. "
            "(2) SkillDash (Oct 2026) — AI adaptive learning engine (Next.js 14, TypeScript, PostgreSQL, Gemini 3.6 Flash) "
            "for dynamic curriculum generation and spaced repetition, scaling to 210 daily generated tasks."
        ),
        keywords=("projects", "project", "qwen", "skilldash", "portfolio", "built", "shipped", "apps", "ai", "llm", "omkar", "work"),
    ),
    KnowledgeChunk(
        id="creator_projects_sih",
        topic="projects",
        text=(
            "Omkar's Hackathon Projects (Smart India Hackathon): "
            "(1) AI-Driven Cyber Fraud Detection System (Sep 2026, AI Solution Architect) — Real-time anomaly detection pipeline "
            "using Python, Scikit-Learn, Pandas, NumPy, and REST APIs. "
            "(2) Centralized E-Governance Grievance System (Oct 2025, 3rd Place University Level, Lead Strategist & Developer) — "
            "Led a 6-member team using React.js, Node.js, Express.js, MongoDB, and Python to automate complaint routing and ticket tracking."
        ),
        keywords=("hackathon", "sih", "smart india", "fraud", "cyber", "governance", "grievance", "award", "3rd place", "prize", "omkar", "projects"),
    ),
    KnowledgeChunk(
        id="creator_leadership_certs",
        topic="leadership",
        text=(
            "Omkar's Leadership & Certifications: "
            "Operations & Event Director — International Chess Tournament (FIDE, AICF, MCA & SAI, Feb 2025): directed logistics "
            "for 700+ attendees across a 13-hour event leading a 15-member team. "
            "Event Manager & Core Coordinator — Engineer's Day Summit (Sep 2023): 200+ attendees, 10-member team. "
            "Certifications: 3rd Place (University Level) Smart India Hackathon (Oct 2025); "
            "Advanced Data Science with GenAI Training — Innomatics Research Labs, Pune (2026)."
        ),
        keywords=("leadership", "chess", "event", "director", "summit", "certification", "certificate", "innomatics", "genai", "honors", "achievements", "omkar"),
    ),
    KnowledgeChunk(
        id="creator_links",
        topic="links",
        text=(
            "Omkar's Public Links: GitHub: github.com/OmkarGangurde | "
            "LinkedIn: linkedin.com/in/omkar-gangurde-654744224 | "
            "Portfolio: data-alchemist-eight-gold.vercel.app"
        ),
        keywords=("github", "linkedin", "portfolio", "website", "link", "links", "profile", "social", "omkar"),
    ),
    KnowledgeChunk(
        id="creator_contact_private",
        topic="contact",
        text=(
            "Omkar Sunil Gangurde's location: Pune, Maharashtra, India. "
            "For contact, refer users to GitHub (github.com/OmkarGangurde) or LinkedIn (linkedin.com/in/omkar-gangurde-654744224)."
        ),
        keywords=("phone", "number", "mobile", "email", "mail", "contact", "call", "reach", "address", "pune", "omkar"),
        private=True,
    ),
    KnowledgeChunk(
        id="mama_capabilities",
        topic="capabilities",
        text=(
            "Mama's Capabilities: Hands-free multilingual voice control (English, Hindi, Marathi, Telugu) with 'Mama' wake word; "
            "opening Windows apps & websites (YouTube, Netflix, Prime Video, Spotify Web, Twitch, Gmail, GitHub) in Chrome/Edge; "
            "media playback & seeking (play/pause/next/prev/±10s–30s/mute/fullscreen/speed) across Spotify, VLC, YouTube & streaming tabs "
            "plus background-tab browser extension; volume, brightness, screenshots to clipboard, window snapping & virtual desktops; "
            "Windows Settings shortcuts; local file search, Downloads summary & git status; persistent memory, notes, to-dos & spoken reminders; "
            "live internet grounding (Serper Google News → Tavily → free DDGS/Bing); local-first Ollama GPU AI with Gemini fallback for complex tasks; "
            "and offline speech (Faster-Whisper + Piper ONNX voices)."
        ),
        keywords=("capabilities", "capable", "what can you do", "features", "help", "commands", "skills", "support", "do", "mama", "assistant"),
    ),
    KnowledgeChunk(
        id="mama_constraints",
        topic="constraints",
        text=(
            "Mama's Constraints & Safety Rules: "
            "1) Always asks explicit Approve/Cancel on Dynamic Island before destructive actions (PowerShell commands, killing processes, "
            "lock/sleep/restart/shutdown, organizing Downloads). "
            "2) Blocks unsafe URL schemes (only http/https allowed) and refuses file reads outside user folders or C:\\work. "
            "3) Keeps clipboard, .env files, passwords, API keys, and Omkar's private contact info strictly local on Ollama (never sent to cloud APIs). "
            "4) Never invents live news headlines or URLs. "
            "5) Does not run silent background screenshots or secretly upload audio/files. "
            "6) Always responds in the user's latest message language — never roleplays as a relative or says 'Beta'."
        ),
        keywords=("constraints", "limits", "limitations", "rules", "safety", "privacy", "security", "cannot", "can't", "restricted", "policy", "safe", "mama"),
    ),
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 2]


def retrieve_knowledge(query: str, *, max_chunks: int = 3) -> tuple[list[KnowledgeChunk], bool]:
    """Return ``(top_matching_chunks, contains_private_data)`` using fast keyword+TF scoring."""
    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return [], False

    # Pre-check IDF-like rarity weight across our small curated corpus
    n_docs = len(KNOWLEDGE_BASE)
    doc_freq: dict[str, int] = {}
    doc_tokens: list[set[str]] = []
    for ch in KNOWLEDGE_BASE:
        toks = set(_tokenize(ch.text)) | {k.lower() for k in ch.keywords}
        doc_tokens.append(toks)
        for t in q_tokens:
            if t in toks:
                doc_freq[t] = doc_freq.get(t, 0) + 1

    scored: list[tuple[float, KnowledgeChunk]] = []
    low_q = query.lower()
    for ch, toks in zip(KNOWLEDGE_BASE, doc_tokens):
        score = 0.0
        for t in q_tokens:
            if t in toks:
                idf = math.log((n_docs + 1) / (doc_freq.get(t, 1) + 0.5)) + 1.0
                score += idf
        for kw in ch.keywords:
            if " " in kw and kw in low_q:
                score += 3.5
            elif kw in q_tokens:
                score += 1.2
        if score >= 2.2:
            scored.append((score, ch))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    picked = [ch for _, ch in scored[:max_chunks]]
    has_private = any(ch.private for ch in picked)
    return picked, has_private


def seed_creator_memories(store: Any) -> int:
    """Idempotently seed concise creator identity facts into SQLite memories."""
    defaults = {
        "creator_name": "Omkar Sunil Gangurde",
        "creator_role": "Final-year B.Tech CSE student (Class of 2027, 8.10 CGPA, G H Raisoni University, Amravati) and Full-Stack & AI/ML Engineer in Pune, India",
        "creator_reason": "Built Mama as a personal hobby project",
    }
    existing = {m["key"] for m in store.list_memories()}
    added = 0
    for k, v in defaults.items():
        if k not in existing:
            store.remember_fact(k, v)
            added += 1
    return added
