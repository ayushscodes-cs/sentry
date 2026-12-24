"""Generate crisp neural voiceover MP3 chapters + exact phrase-synced subtitle cues via edge-tts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "remotion-demo" / "public"
VOICE = "en-US-AndrewNeural"

CHAPTERS = [
    {
        "id": "ch01_hook",
        "title": "01 · THE SILENT BLACKOUT",
        "text": (
            "An AI agent returned HTTP 200 OK and told operators the city power grid was balanced. "
            "In reality, two neighborhoods were in blackout at 58.9 Hertz. "
            "Here is how Sentry Agent Tracing exposed every hidden failure inside GridGuard, "
            "our multi-agent microgrid control room grounded in real European grid data."
        ),
    },
    {
        "id": "ch02_arch",
        "title": "02 · CROSS-PROCESS TRACING",
        "text": (
            "GridGuard runs a three-agent dispatch team—Triage, Dispatch Executor, and a dual Safety Auditor—"
            "talking to a separate-process Streamable HTTP MCP server backed by SQLite. "
            "Every operator turn emits one distributed Sentry trace linking agent spans, memory, handoffs, "
            "MCP tool calls, SQLite queries, and two gen_ai.decide verification spans."
        ),
    },
    {
        "id": "ch03_v1_bug",
        "title": "03 · BUG 1: REASONING STARVATION",
        "text": (
            "In our v1.0 baseline on real 2019 grid ramps, pass rate collapsed to 35 percent with 13 blackouts. "
            "Sentry's AI Spans immediately revealed why: gpt-oss-120b spent 92 percent of its output tokens "
            "on hidden reasoning, hit max tokens before emitting a single dispatch command, and still returned HTTP 200."
        ),
    },
    {
        "id": "ch04_regression",
        "title": "04 · HONEST REGRESSION & FIX",
        "text": (
            "Our first fix—v2.0.0-a—eliminated blackouts, but Sentry's token telemetry caught a brutal regression: "
            "sequential atomic MCP tools multiplied token usage by 2.8x and still violated hourly tariff caps. "
            "So in v2.0.0-b we shipped composite MCP tools, a deterministic budget gate, and capped reasoning effort."
        ),
    },
    {
        "id": "ch05_live_demo",
        "title": "05 · LIVE CONTROL ROOM & REPLAY",
        "text": (
            "Watch GridGuard v2 stabilize a live renewable cliff in our editorial control room: "
            "supply balances to 60.00 Hertz with zero blackouts, protected hospital load at 100 percent, "
            "and every span flowing live to Sentry across both Groq and Google Gemini. "
            "Judges can also inspect every recorded trace with zero API keys in our Replay Archive."
        ),
    },
    {
        "id": "ch06_results",
        "title": "06 · VERIFIED IMPACT",
        "text": (
            "Across real 2019 evaluation scenarios and blind 2020 holdout episodes, "
            "v2.0.0 achieved 100 percent pass rate across 19 completed turns, cut multi-turn tokens by 74 percent, "
            "sped up dispatch by 4.6x, and eliminated silent contradictions—all verified in Sentry Agent Tracing."
        ),
    },
]


def _group_words_into_cues(words: list[dict], max_words: int = 9) -> list[dict]:
    """Group WordBoundary events into clean, readable 6–9 word caption cues."""
    cues: list[dict] = []
    buf: list[dict] = []
    for w in words:
        buf.append(w)
        ends_clause = w["text"].endswith((".", ",", "—", ":", ";", "!", "?"))
        if len(buf) >= max_words or (ends_clause and len(buf) >= 5):
            cues.append(
                {
                    "start_sec": round(buf[0]["start"], 3),
                    "end_sec": round(buf[-1]["end"], 3),
                    "text": " ".join(x["text"] for x in buf),
                }
            )
            buf = []
    if buf:
        cues.append(
            {
                "start_sec": round(buf[0]["start"], 3),
                "end_sec": round(buf[-1]["end"], 3),
                "text": " ".join(x["text"] for x in buf),
            }
        )
    return cues


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = []
    for ch in CHAPTERS:
        out_path = OUT_DIR / f"{ch['id']}.mp3"
        comm = edge_tts.Communicate(ch["text"], VOICE, rate="+4%", boundary="WordBoundary")
        words: list[dict] = []
        audio_chunks = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                audio_chunks.extend(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                words.append({"text": chunk["text"], "start": start_s, "end": start_s + dur_s})

        out_path.write_bytes(audio_chunks)
        cues = _group_words_into_cues(words)
        dur = max((c["end_sec"] for c in cues), default=len(audio_chunks) / 6000.0) + 0.6
        meta.append(
            {
                "id": ch["id"],
                "title": ch["title"],
                "file": out_path.name,
                "duration_sec": round(dur, 2),
                "cues": cues,
            }
        )
        print(f"Generated {out_path.name}: {dur:.2f}s ({len(cues)} synced caption cues)")

    meta_path = OUT_DIR / "vo_meta.json"
    meta_path.write_text(
        json.dumps(
            {
                "voice": VOICE,
                "chapters": meta,
                "total_sec": round(sum(m["duration_sec"] for m in meta), 2),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Total VO duration: {sum(m['duration_sec'] for m in meta):.2f}s -> {meta_path}")


if __name__ == "__main__":
    asyncio.run(main())
