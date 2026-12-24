import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const FPS = 30;

const C = {
  canvas: "#F7F6F2",
  surface: "#FFFFFF",
  subtle: "#F2F0EA",
  border: "#E4E2DD",
  text: "#18181B",
  muted: "#52525B",
  accent: "#D95D39",
  ok: "#15803D",
  okBg: "#F0FDF4",
  bad: "#B91C1C",
  badBg: "#FEF2F2",
  warn: "#B45309",
  warnBg: "#FFFBEB",
  mono: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
  sans: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
};

export const SCENES = [
  {
    id: "ch01_hook",
    label: "01 · THE SILENT BLACKOUT",
    audio: "ch01_hook.mp3",
    durationInFrames: Math.ceil(21.2 * FPS),
    caption:
      "HTTP 200 OK hid a 58.9 Hz blackout — Sentry Agent Tracing exposed every silent failure inside GridGuard.",
  },
  {
    id: "ch02_arch",
    label: "02 · CROSS-PROCESS DISTRIBUTED TRACE",
    audio: "ch02_arch.mp3",
    durationInFrames: Math.ceil(24.3 * FPS),
    caption:
      "3 agents + separate-process Streamable-HTTP MCP + SQLite + dual gen_ai.decide in one unified Sentry trace.",
  },
  {
    id: "ch03_v1_bug",
    label: "03 · BUG 1: HIDDEN REASONING STARVATION",
    audio: "ch03_v1_bug.mp3",
    durationInFrames: Math.ceil(24.0 * FPS),
    caption:
      "v1.0.0 spent 92% of output tokens on hidden reasoning, returning empty HTTP 200 replies across 13 blackouts.",
  },
  {
    id: "ch04_regression",
    label: "04 · HONEST REGRESSION & COMPOSITE MCP FIX",
    audio: "ch04_regression.mp3",
    durationInFrames: Math.ceil(23.8 * FPS),
    caption:
      "v2.0.0-a fixed blackouts but caused a +2.8x token regression — v2.0.0-b solved both with composite MCP tools.",
  },
  {
    id: "ch05_live_demo",
    label: "05 · LIVE CONTROL ROOM & ZERO-KEY REPLAY",
    audio: "ch05_live_demo.mp3",
    durationInFrames: Math.ceil(22.6 * FPS),
    caption:
      "Live dispatch on Render (Groq + Google Gemini) paired with instant zero-key Benchmark Replay on GitHub Pages.",
  },
  {
    id: "ch06_results",
    label: "06 · VERIFIED IMPACT",
    audio: "ch06_results.mp3",
    durationInFrames: Math.ceil(19.5 * FPS),
    caption:
      "74.6% fewer tokens, 4.6x faster dispatch, zero blackouts, and zero silent contradictions across 2019 & 2020 OPSD data.",
  },
];

export const TOTAL_DURATION_FRAMES = SCENES.reduce(
  (sum, s) => sum + s.durationInFrames,
  0
);

const ChromeFrame: React.FC<{
  chapterLabel: string;
  caption: string;
  sceneIndex: number;
  children: React.ReactNode;
}> = ({ chapterLabel, caption, sceneIndex, children }) => {
  const frame = useCurrentFrame();
  const fade = interpolate(frame, [0, 12], [0, 1], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: C.canvas,
        fontFamily: C.sans,
        color: C.text,
        padding: "44px 64px 104px",
        display: "flex",
        flexDirection: "column",
        opacity: fade,
      }}
    >
      {/* Top editorial bar */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          borderBottom: `1px solid ${C.border}`,
          paddingBottom: 14,
          marginBottom: 24,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div
            style={{
              width: 12,
              height: 12,
              borderRadius: "50%",
              backgroundColor: C.accent,
            }}
          />
          <span
            style={{
              fontSize: 22,
              fontWeight: 700,
              letterSpacing: "-0.025em",
            }}
          >
            GridGuard
          </span>
          <span
            style={{
              fontFamily: C.mono,
              fontSize: 14,
              letterSpacing: "0.08em",
              color: C.muted,
              backgroundColor: C.subtle,
              border: `1px solid ${C.border}`,
              padding: "4px 10px",
              borderRadius: 4,
            }}
          >
            SENTRY AGENT TRACING CHALLENGE
          </span>
        </div>
        <div
          style={{
            fontFamily: C.mono,
            fontSize: 15,
            fontWeight: 700,
            letterSpacing: "0.08em",
            color: C.accent,
          }}
        >
          {chapterLabel} ({sceneIndex + 1}/{SCENES.length})
        </div>
      </div>

      {/* Scene body */}
      <div style={{ flex: 1, display: "flex", minHeight: 0 }}>{children}</div>

      {/* Bottom editorial caption bar */}
      <div
        style={{
          position: "absolute",
          left: 64,
          right: 64,
          bottom: 28,
          backgroundColor: C.text,
          color: "#FFFFFF",
          borderRadius: 6,
          padding: "14px 22px",
          fontSize: 21,
          fontWeight: 500,
          lineHeight: 1.35,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <span>{caption}</span>
        <span
          style={{
            fontFamily: C.mono,
            fontSize: 13,
            color: "#D4D4D8",
            marginLeft: 20,
            whiteSpace: "nowrap",
          }}
        >
          sentry-sdk 3.1.0 · mcp 2.3.0
        </span>
      </div>
    </AbsoluteFill>
  );
};

const Scene1Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 18 } });

  return (
    <div style={{ display: "flex", gap: 36, width: "100%", alignItems: "center" }}>
      <div style={{ flex: "0 0 43%", display: "flex", flexDirection: "column", gap: 22 }}>
        <div
          style={{
            fontFamily: C.mono,
            fontSize: 14,
            fontWeight: 700,
            letterSpacing: "0.08em",
            color: C.bad,
            backgroundColor: C.badBg,
            border: "1px solid #FECACA",
            padding: "6px 12px",
            borderRadius: 4,
            alignSelf: "flex-start",
          }}
        >
          HTTP 200 OK · 58.93 HZ BLACKOUT
        </div>
        <h1
          style={{
            fontSize: 54,
            lineHeight: 1.08,
            fontWeight: 800,
            letterSpacing: "-0.03em",
            margin: 0,
          }}
        >
          When an AI Agent Lies With HTTP 200.
        </h1>
        <p style={{ fontSize: 22, color: C.muted, lineHeight: 1.45, margin: 0 }}>
          A 3-agent microgrid dispatch team grounded in real ENTSO-E / OPSD European hourly grid telemetry — debugged end-to-end with Sentry Agent Tracing.
        </p>
        <div style={{ display: "flex", gap: 14, marginTop: 6 }}>
          {[
            ["40", "REAL OPSD SCENARIOS"],
            ["3", "AI AGENTS + MCP"],
            ["2", "LLM PROVIDERS"],
          ].map(([num, lbl]) => (
            <div
              key={lbl}
              style={{
                backgroundColor: C.surface,
                border: `1px solid ${C.border}`,
                borderRadius: 6,
                padding: "12px 16px",
                flex: 1,
              }}
            >
              <div style={{ fontSize: 30, fontWeight: 800, color: C.text }}>{num}</div>
              <div style={{ fontFamily: C.mono, fontSize: 11, color: C.muted, marginTop: 2 }}>{lbl}</div>
            </div>
          ))}
        </div>
      </div>

      <div
        style={{
          flex: 1,
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
          transform: `scale(${interpolate(pop, [0, 1], [0.96, 1])})`,
        }}
      >
        <Img
          src={staticFile("render_live_control_room.png")}
          style={{ width: "100%", height: "auto", display: "block" }}
        />
      </div>
    </div>
  );
};

const Scene2Arch: React.FC = () => {
  const frame = useCurrentFrame();
  const steps = [
    ["gen_ai.invoke_agent", "GridGuard Orchestrator (conversation.id + eval.*)"],
    ["gen_ai.memory.client", "search_memory / save_memory -> SQLite"],
    ["gen_ai.handoff", "Triage Agent -> Dispatch Executor"],
    ["gen_ai.execute_tool", "http.client POST /mcp/v2/ (sentry-trace propagated)"],
    ["mcp.server", "Separate-Process Starlette MCP Server -> db.sql.query"],
    ["gen_ai.decide (x2)", "Deterministic Physics Verifier vs Live LLM-as-Judge"],
  ];

  return (
    <div style={{ display: "flex", gap: 32, width: "100%", alignItems: "stretch" }}>
      <div style={{ flex: "0 0 42%", display: "flex", flexDirection: "column", gap: 12, justifyContent: "center" }}>
        <div style={{ fontFamily: C.mono, fontSize: 13, color: C.muted, fontWeight: 700, letterSpacing: "0.08em" }}>
          UNIFIED CROSS-PROCESS SPAN HIERARCHY
        </div>
        {steps.map(([op, desc], i) => {
          const opOpacity = interpolate(frame, [i * 10, i * 10 + 14], [0.15, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          return (
            <div
              key={op}
              style={{
                opacity: opOpacity,
                backgroundColor: C.surface,
                border: `1px solid ${C.border}`,
                borderLeft: `4px solid ${i === 3 || i === 4 ? C.accent : i === 5 ? C.ok : C.text}`,
                borderRadius: 5,
                padding: "11px 14px",
              }}
            >
              <div style={{ fontFamily: C.mono, fontSize: 15, fontWeight: 700, color: C.text }}>{op}</div>
              <div style={{ fontSize: 15, color: C.muted, marginTop: 2 }}>{desc}</div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          flex: 1,
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          style={{
            padding: "10px 16px",
            borderBottom: `1px solid ${C.border}`,
            fontFamily: C.mono,
            fontSize: 13,
            color: C.muted,
          }}
        >
          REAL SENTRY TRACE · 1ba3c633cc9b41958bd59678fccd21f1 · CROSS-PROCESS MCP WATERFALL
        </div>
        <Img
          src={staticFile("sentry_v2_cross_process.jpg")}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </div>
    </div>
  );
};

const Scene3V1Bug: React.FC = () => {
  return (
    <div style={{ display: "flex", gap: 32, width: "100%", alignItems: "stretch" }}>
      <div
        style={{
          flex: "0 0 60%",
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          style={{
            padding: "10px 16px",
            borderBottom: `1px solid ${C.border}`,
            fontFamily: C.mono,
            fontSize: 13,
            color: C.bad,
            fontWeight: 700,
          }}
        >
          V1.0.0 BASELINE FAIL · TRACE 04cdecf5102b4ad8b0f16c23d104a4fb
        </div>
        <Img
          src={staticFile("sentry_v1_starvation.jpg")}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </div>

      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 16, justifyContent: "center" }}>
        <div style={{ fontFamily: C.mono, fontSize: 13, fontWeight: 700, color: C.bad, letterSpacing: "0.08em" }}>
          WHAT SENTRY AI SPANS EXPOSED
        </div>
        <div style={{ fontSize: 34, fontWeight: 800, letterSpacing: "-0.025em", lineHeight: 1.15 }}>
          92.0% of Output Tokens Burned in Hidden Reasoning
        </div>
        <div
          style={{
            backgroundColor: C.surface,
            border: `1px solid ${C.border}`,
            borderRadius: 6,
            padding: 18,
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          {[
            ["v1.0.0 Pass Rate (gpt-oss-120b)", "35.0% (7 / 20 turns)", C.bad],
            ["Blackout Turns", "13 blackouts", C.bad],
            ["Reasoning Starvation Turns", "15 / 20 turns", C.warn],
            ["Hidden Reasoning Tokens (10-ep)", "30,216 / 32,854 (92.0%)", C.bad],
          ].map(([k, v, col]) => (
            <div key={k} style={{ display: "flex", justifyContent: "space-between", fontSize: 17 }}>
              <span style={{ color: C.muted }}>{k}</span>
              <span style={{ fontFamily: C.mono, fontWeight: 700, color: col }}>{v}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

const Scene4Regression: React.FC = () => {
  const rows = [
    ["v1.0.0 Baseline", "35.0%", "13", "11,109", "Reasoning starvation + silent blackouts"],
    ["v2.0.0-a (First Fix)", "75.0%", "0", "16,863 (+2.8x)", "HONEST REGRESSION: atomic tool staircase + budget fail"],
    ["v2.0.0-b (Composite MCP)", "100%", "0", "8,925 (-47%)", "Composite MCP tools + budget gate + reasoning cap"],
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 22, width: "100%", justifyContent: "center" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <div style={{ fontFamily: C.mono, fontSize: 13, fontWeight: 700, color: C.warn, letterSpacing: "0.08em" }}>
            HONEST ENGINEERING ITERATION
          </div>
          <h2 style={{ fontSize: 38, fontWeight: 800, letterSpacing: "-0.025em", margin: "4px 0 0" }}>
            What Our First Fix Made Worse — And How Traces Fixed It
          </h2>
        </div>
      </div>

      <div
        style={{
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
        }}
      >
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "260px 120px 130px 210px 1fr",
            backgroundColor: C.subtle,
            borderBottom: `1px solid ${C.border}`,
            padding: "14px 20px",
            fontFamily: C.mono,
            fontSize: 13,
            fontWeight: 700,
            color: C.muted,
          }}
        >
          <span>RELEASE</span>
          <span>PASS RATE</span>
          <span>BLACKOUTS</span>
          <span>AVG TOK / TURN</span>
          <span>TRACE DIAGNOSIS</span>
        </div>
        {rows.map(([rel, pass, blk, tok, note], idx) => (
          <div
            key={rel}
            style={{
              display: "grid",
              gridTemplateColumns: "260px 120px 130px 210px 1fr",
              padding: "18px 20px",
              borderBottom: idx < 2 ? `1px solid ${C.border}` : "none",
              backgroundColor: idx === 2 ? C.okBg : idx === 1 ? C.warnBg : C.surface,
              fontSize: 18,
              alignItems: "center",
            }}
          >
            <span style={{ fontFamily: C.mono, fontWeight: 700 }}>{rel}</span>
            <span style={{ fontFamily: C.mono, fontWeight: 800, color: idx === 2 ? C.ok : idx === 0 ? C.bad : C.warn }}>
              {pass}
            </span>
            <span style={{ fontFamily: C.mono, fontWeight: 700 }}>{blk}</span>
            <span style={{ fontFamily: C.mono, fontWeight: 700 }}>{tok}</span>
            <span style={{ fontSize: 16, color: C.text }}>{note}</span>
          </div>
        ))}
      </div>

      <div style={{ display: "flex", gap: 20 }}>
        <div
          style={{
            flex: 1,
            backgroundColor: C.surface,
            border: `1px solid ${C.border}`,
            borderRadius: 8,
            padding: "16px 20px",
          }}
        >
          <div style={{ fontFamily: C.mono, fontSize: 12, color: C.muted }}>SAME-SCENARIO DELTA · MTM-01 (TURNS 1–2)</div>
          <div style={{ fontSize: 28, fontWeight: 800, color: C.ok, marginTop: 4 }}>
            -74.6% Tokens · 4.6x Faster · 14 → 4 MCP Calls
          </div>
        </div>
        <div
          style={{
            flex: 1,
            backgroundColor: C.surface,
            border: `1px solid ${C.border}`,
            borderRadius: 8,
            padding: "16px 20px",
          }}
        >
          <div style={{ fontFamily: C.mono, fontSize: 12, color: C.muted }}>DUAL VERIFIER · GEN_AI.DECIDE</div>
          <div style={{ fontSize: 28, fontWeight: 800, color: C.accent, marginTop: 4 }}>
            Deterministic Physics (1.0/0.0) vs Live LLM-as-Judge
          </div>
        </div>
      </div>
    </div>
  );
};

const Scene5LiveDemo: React.FC = () => {
  return (
    <div style={{ display: "flex", gap: 24, width: "100%", alignItems: "stretch" }}>
      <div
        style={{
          flex: "0 0 60%",
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          style={{
            padding: "9px 14px",
            borderBottom: `1px solid ${C.border}`,
            fontFamily: C.mono,
            fontSize: 12.5,
            color: C.ok,
            fontWeight: 700,
          }}
        >
          LIVE CONTROL ROOM · gridguard-control-room.onrender.com
        </div>
        <div style={{ flex: 1, overflow: "hidden", backgroundColor: C.canvas }}>
          <OffthreadVideo
            src={staticFile("control_room_editorial.mp4")}
            muted
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </div>
      </div>

      <div
        style={{
          flex: 1,
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          style={{
            padding: "9px 14px",
            borderBottom: `1px solid ${C.border}`,
            fontFamily: C.mono,
            fontSize: 12.5,
            color: C.accent,
            fontWeight: 700,
          }}
        >
          ZERO-KEY REPLAY · ayushscodes-cs.github.io/sentry/replay/
        </div>
        <Img
          src={staticFile("replay_editorial.png")}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </div>
    </div>
  );
};

const Scene6Results: React.FC = () => {
  const kpis = [
    ["100%", "v2.0.0-b Pass Rate (Eval & 2020 Holdout)", C.ok],
    ["-74.6%", "Multi-Turn Token Reduction (MTM-01)", C.accent],
    ["4.6x", "Faster End-to-End Dispatch Latency", C.text],
    ["0", "Blackouts & Silent Contradictions in v2.0.0-b", C.ok],
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24, width: "100%", justifyContent: "center" }}>
      <h2 style={{ fontSize: 44, fontWeight: 800, letterSpacing: "-0.03em", margin: 0 }}>
        Verified End-to-End in Sentry Agent Tracing.
      </h2>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 16 }}>
        {kpis.map(([val, lbl, col]) => (
          <div
            key={lbl}
            style={{
              backgroundColor: C.surface,
              border: `1px solid ${C.border}`,
              borderRadius: 8,
              padding: "22px 20px",
            }}
          >
            <div style={{ fontSize: 48, fontWeight: 800, color: col, letterSpacing: "-0.03em" }}>{val}</div>
            <div style={{ fontSize: 16, color: C.muted, marginTop: 6, lineHeight: 1.35 }}>{lbl}</div>
          </div>
        ))}
      </div>

      <div
        style={{
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 8,
          padding: "20px 24px",
          display: "grid",
          gridTemplateColumns: "repeat(3, 1fr)",
          gap: 16,
          fontFamily: C.mono,
          fontSize: 15,
        }}
      >
        <div>
          <div style={{ fontSize: 12, color: C.muted }}>LIVE CONTROL ROOM</div>
          <div style={{ fontWeight: 700, color: C.accent, marginTop: 4 }}>gridguard-control-room.onrender.com</div>
        </div>
        <div>
          <div style={{ fontSize: 12, color: C.muted }}>ZERO-KEY REPLAY ARCHIVE</div>
          <div style={{ fontWeight: 700, color: C.accent, marginTop: 4 }}>ayushscodes-cs.github.io/sentry/replay/</div>
        </div>
        <div>
          <div style={{ fontSize: 12, color: C.muted }}>SOURCE CODE & FINDINGS</div>
          <div style={{ fontWeight: 700, color: C.text, marginTop: 4 }}>github.com/ayushscodes-cs/sentry</div>
        </div>
      </div>
    </div>
  );
};

const SCENE_COMPONENTS = [
  Scene1Hook,
  Scene2Arch,
  Scene3V1Bug,
  Scene4Regression,
  Scene5LiveDemo,
  Scene6Results,
];

export const GridGuardDemo: React.FC = () => {
  let cursor = 0;
  return (
    <AbsoluteFill style={{ backgroundColor: C.canvas }}>
      {SCENES.map((scene, idx) => {
        const from = cursor;
        cursor += scene.durationInFrames;
        const Comp = SCENE_COMPONENTS[idx];
        return (
          <Sequence key={scene.id} from={from} durationInFrames={scene.durationInFrames}>
            <Audio src={staticFile(scene.audio)} />
            <ChromeFrame chapterLabel={scene.label} caption={scene.caption} sceneIndex={idx}>
              <Comp />
            </ChromeFrame>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
