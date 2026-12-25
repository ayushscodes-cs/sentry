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
import voMeta from "./voMeta.json";

const FPS = 30;

const C = {
  canvas: "#F7F6F2",
  surface: "#FFFFFF",
  subtle: "#F2F0EA",
  border: "#E4E2DD",
  borderStrong: "#D1CEC7",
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
  sans: "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Inter', 'Segoe UI', Roboto, sans-serif",
};

interface CaptionCue {
  start_sec: number;
  end_sec: number;
  text: string;
}

interface ChapterMeta {
  id: string;
  title: string;
  file: string;
  duration_sec: number;
  cues: CaptionCue[];
}

export const SCENES = (voMeta.chapters as ChapterMeta[]).map((ch) => ({
  ...ch,
  durationInFrames: Math.ceil((ch.duration_sec + 0.5) * FPS),
}));

export const TOTAL_DURATION_FRAMES = SCENES.reduce(
  (sum, s) => sum + s.durationInFrames,
  0
);

/**
 * Apple-inspired editorial browser window frame that cleanly crops out
 * OS taskbars and raw Chrome tab bars from full-screen captures.
 */
const EditorialWindow: React.FC<{
  url: string;
  badge?: string;
  badgeColor?: string;
  cropTopPct?: number;
  cropBottomPct?: number;
  aspectRatio?: string;
  maxHeight?: number;
  darkChrome?: boolean;
  children: React.ReactNode;
}> = ({
  url,
  badge,
  badgeColor = C.ok,
  cropTopPct = 0,
  cropBottomPct = 0,
  aspectRatio = "16 / 10",
  maxHeight,
  darkChrome = false,
  children,
}) => {
    const barBg = darkChrome ? "#1C1B22" : "#FAF9F6";
    const barBorder = darkChrome ? "#2E2C38" : C.border;
    const pillBg = darkChrome ? "#262430" : C.surface;
    const pillTxt = darkChrome ? "#D4D4D8" : C.muted;

    return (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          width: "100%",
          backgroundColor: darkChrome ? "#14131A" : C.surface,
          border: `1px solid ${darkChrome ? "#2E2C38" : C.borderStrong}`,
          borderRadius: 12,
          overflow: "hidden",
        }}
      >
        {/* Apple macOS-style minimal title bar */}
        <div
          style={{
            height: 36,
            backgroundColor: barBg,
            borderBottom: `1px solid ${barBorder}`,
            padding: "0 14px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexShrink: 0,
          }}
        >
          <div style={{ display: "flex", gap: 7, alignItems: "center" }}>
            <div style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: "#FF5F56" }} />
            <div style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: "#FFBD2E" }} />
            <div style={{ width: 10, height: 10, borderRadius: "50%", backgroundColor: "#27C93F" }} />
          </div>

          <div
            style={{
              fontFamily: C.mono,
              fontSize: 12,
              color: pillTxt,
              backgroundColor: pillBg,
              border: `1px solid ${barBorder}`,
              borderRadius: 6,
              padding: "2px 14px",
              maxWidth: "70%",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {url}
          </div>

          <div
            style={{
              fontFamily: C.mono,
              fontSize: 11,
              fontWeight: 700,
              color: badge ? badgeColor : "transparent",
              letterSpacing: "0.06em",
              minWidth: 52,
              textAlign: "right",
            }}
          >
            {badge || "LIVE"}
          </div>
        </div>

        {/* Exact 16:8.3 viewport cropping ONLY top Chrome tabs + bottom Windows taskbar, keeping 100% width unclipped */}
        <div
          style={{
            position: "relative",
            width: "100%",
            aspectRatio: maxHeight ? undefined : aspectRatio,
            height: maxHeight,
            overflow: "hidden",
            backgroundColor: darkChrome ? "#1A1721" : C.canvas,
          }}
        >
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              top: `-${cropTopPct}%`,
              bottom: `-${cropBottomPct}%`,
            }}
          >
            {children}
          </div>
        </div>
      </div>
    );
  };

const SyncedCaptionBar: React.FC<{ cues: CaptionCue[] }> = ({ cues }) => {
  const frame = useCurrentFrame();
  const sec = frame / FPS;
  const active =
    cues.find((c) => sec >= c.start_sec - 0.1 && sec <= c.end_sec + 0.35) ||
    cues[cues.length - 1];

  return (
    <div
      style={{
        position: "absolute",
        left: 72,
        right: 72,
        bottom: 24,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          backgroundColor: "rgba(24, 24, 27, 0.94)",
          color: "#FFFFFF",
          border: "1px solid rgba(255,255,255,0.12)",
          borderRadius: 8,
          padding: "13px 26px",
          fontSize: 24,
          fontWeight: 600,
          letterSpacing: "-0.01em",
          lineHeight: 1.3,
          textAlign: "center",
          maxWidth: 1520,
        }}
      >
        {active ? active.text : ""}
      </div>
    </div>
  );
};

const ChromeFrame: React.FC<{
  chapterLabel: string;
  cues: CaptionCue[];
  sceneIndex: number;
  children: React.ReactNode;
}> = ({ chapterLabel, cues, sceneIndex, children }) => {
  const frame = useCurrentFrame();
  const bodyFade = interpolate(frame, [0, 6], [0.92, 1], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: C.canvas,
        fontFamily: C.sans,
        color: C.text,
        padding: "36px 56px 98px",
        display: "flex",
        flexDirection: "column",
        opacity: 1,
      }}
    >
      {/* Top editorial bar */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          borderBottom: `1px solid ${C.border}`,
          paddingBottom: 12,
          marginBottom: 20,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 11, height: 11, borderRadius: "50%", backgroundColor: C.accent }} />
          <span style={{ fontSize: 21, fontWeight: 700, letterSpacing: "-0.025em" }}>GridGuard</span>
          <span
            style={{
              fontFamily: C.mono,
              fontSize: 13,
              letterSpacing: "0.08em",
              color: C.muted,
              backgroundColor: C.subtle,
              border: `1px solid ${C.border}`,
              padding: "3px 10px",
              borderRadius: 4,
            }}
          >
            SENTRY AGENT TRACING · MCP 2.3
          </span>
        </div>
        <div
          style={{
            fontFamily: C.mono,
            fontSize: 14,
            fontWeight: 700,
            letterSpacing: "0.08em",
            color: C.accent,
          }}
        >
          {chapterLabel} ({sceneIndex + 1}/{SCENES.length})
        </div>
      </div>

      {/* Scene body */}
      <div style={{ flex: 1, display: "flex", minHeight: 0, opacity: bodyFade }}>{children}</div>

      {/* Live phrase-synced captions */}
      <SyncedCaptionBar cues={cues} />
    </AbsoluteFill>
  );
};

const Scene1Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 18 } });

  return (
    <div style={{ display: "flex", gap: 32, width: "100%", alignItems: "center" }}>
      <div style={{ flex: "0 0 40%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 20 }}>
        <div
          style={{
            fontFamily: C.mono,
            fontSize: 13.5,
            fontWeight: 700,
            letterSpacing: "0.08em",
            color: C.bad,
            backgroundColor: C.badBg,
            border: "1px solid #FECACA",
            padding: "6px 12px",
            borderRadius: 5,
            alignSelf: "flex-start",
          }}
        >
          HTTP 200 OK · 58.76 HZ BLACKOUT
        </div>
        <h1 style={{ fontSize: 52, lineHeight: 1.08, fontWeight: 800, letterSpacing: "-0.03em", margin: 0 }}>
          When an AI Agent Lies With HTTP 200.
        </h1>
        <p style={{ fontSize: 20, color: C.muted, lineHeight: 1.45, margin: 0 }}>
          A 3-agent microgrid dispatch team grounded in real ENTSO-E / OPSD European hourly grid telemetry — debugged end-to-end with Sentry Agent Tracing.
        </p>
        <div style={{ display: "flex", gap: 12, marginTop: 4 }}>
          {[
            ["40", "OPSD SCENARIOS"],
            ["48", "LIVE TRACES"],
            ["2", "LLM PROVIDERS"],
          ].map(([num, lbl]) => (
            <div
              key={lbl}
              style={{
                backgroundColor: C.surface,
                border: `1px solid ${C.border}`,
                borderRadius: 6,
                padding: "11px 14px",
                flex: 1,
              }}
            >
              <div style={{ fontSize: 28, fontWeight: 800, color: C.text }}>{num}</div>
              <div style={{ fontFamily: C.mono, fontSize: 10.5, color: C.muted, marginTop: 2 }}>{lbl}</div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ flex: 1, transform: `scale(${interpolate(pop, [0, 1], [0.97, 1])})` }}>
        <EditorialWindow url="gridguard-control-room.onrender.com" badge="LIVE" cropTopPct={0} cropBottomPct={0} aspectRatio="16 / 10">
          <Img
            src={staticFile("control_room_v1_blackout.png")}
            style={{ width: "100%", height: "100%", objectFit: "contain" }}
          />
        </EditorialWindow>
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
    <div style={{ display: "flex", gap: 28, width: "100%", alignItems: "center" }}>
      <div style={{ flex: "0 0 40%", display: "flex", flexDirection: "column", gap: 11, justifyContent: "center" }}>
        <div style={{ fontFamily: C.mono, fontSize: 12.5, color: C.muted, fontWeight: 700, letterSpacing: "0.08em" }}>
          UNIFIED CROSS-PROCESS SPAN HIERARCHY
        </div>
        {steps.map(([op, desc], i) => {
          const opOpacity = interpolate(frame, [i * 10, i * 10 + 14], [0.2, 1], {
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
                borderRadius: 6,
                padding: "10px 14px",
              }}
            >
              <div style={{ fontFamily: C.mono, fontSize: 14.5, fontWeight: 700, color: C.text }}>{op}</div>
              <div style={{ fontSize: 14.5, color: C.muted, marginTop: 2 }}>{desc}</div>
            </div>
          );
        })}
      </div>

      <div style={{ flex: 1 }}>
        <EditorialWindow
          url="ayush-h1.sentry.io/explore/traces/trace/34e24b559d4e/"
          badge="V2.0.0"
          badgeColor="#34D399"
          darkChrome
          cropTopPct={0}
          cropBottomPct={0}
          maxHeight={760}
        >
          <Img
            src={staticFile("sentry_v2_clean_waterfall.png")}
            style={{ width: "100%", height: "100%", objectFit: "contain", backgroundColor: "#1A1721" }}
          />
        </EditorialWindow>
      </div>
    </div>
  );
};

const Scene3V1Bug: React.FC = () => {
  return (
    <div style={{ display: "flex", gap: 28, width: "100%", alignItems: "center" }}>
      <div style={{ flex: "0 0 60%" }}>
        <EditorialWindow
          url="ayush-h1.sentry.io/explore/traces/trace/04cdecf5102b/"
          badge="V1 FAIL"
          badgeColor="#F87171"
          darkChrome
          cropTopPct={0}
          cropBottomPct={0}
          aspectRatio="16 / 10"
        >
          <Img
            src={staticFile("sentry_v1_starvation.png")}
            style={{ width: "100%", height: "100%", objectFit: "contain", backgroundColor: "#1A1721" }}
          />
        </EditorialWindow>
      </div>

      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 16, justifyContent: "center" }}>
        <div style={{ fontFamily: C.mono, fontSize: 13, fontWeight: 700, color: C.bad, letterSpacing: "0.08em" }}>
          WHAT SENTRY AI SPANS EXPOSED
        </div>
        <div style={{ fontSize: 34, fontWeight: 800, letterSpacing: "-0.025em", lineHeight: 1.14 }}>
          92.0% of Output Tokens Burned in Hidden Reasoning
        </div>
        <div
          style={{
            backgroundColor: C.surface,
            border: `1px solid ${C.border}`,
            borderRadius: 8,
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
            ["Hidden Reasoning Output", "30,216 / 32,854 (92.0%)", C.bad],
          ].map(([k, v, col]) => (
            <div key={k} style={{ display: "flex", justifyContent: "space-between", fontSize: 16.5 }}>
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
    ["v2.0.0-b (Composite MCP)", "100%", "0", "9,644 (-43%)", "Composite MCP tools + budget gate + reasoning cap"],
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20, width: "100%", justifyContent: "center" }}>
      <div>
        <div style={{ fontFamily: C.mono, fontSize: 13, fontWeight: 700, color: C.warn, letterSpacing: "0.08em" }}>
          HONEST ENGINEERING ITERATION
        </div>
        <h2 style={{ fontSize: 38, fontWeight: 800, letterSpacing: "-0.025em", margin: "4px 0 0" }}>
          What Our First Fix Made Worse — And How Traces Fixed It
        </h2>
      </div>

      <div
        style={{
          backgroundColor: C.surface,
          border: `1px solid ${C.border}`,
          borderRadius: 10,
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

      <div style={{ display: "flex", gap: 18 }}>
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
          <div style={{ fontSize: 27, fontWeight: 800, color: C.ok, marginTop: 4 }}>
            -74.9% Tokens · 4.6x Faster · 14 → 4 MCP Calls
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
          <div style={{ fontSize: 27, fontWeight: 800, color: C.accent, marginTop: 4 }}>
            Deterministic Physics (1.0/0.0) vs Live LLM-as-Judge
          </div>
        </div>
      </div>
    </div>
  );
};

const Scene5LiveDemo: React.FC = () => {
  const frame = useCurrentFrame();
  const zoomA = interpolate(frame, [0, 650], [1.0, 1.04], { extrapolateRight: "clamp" });
  const zoomB = interpolate(frame, [0, 650], [1.02, 1.0], { extrapolateRight: "clamp" });

  return (
    <div style={{ display: "flex", gap: 24, width: "100%", alignItems: "center" }}>
      <div style={{ flex: 1 }}>
        <EditorialWindow url="gridguard-control-room.onrender.com" badge="V2 FIXED" cropTopPct={0} cropBottomPct={0} aspectRatio="16 / 10">
          <OffthreadVideo
            src={staticFile("control_room_beat2.mp4")}
            style={{ width: "100%", height: "100%", objectFit: "contain", backgroundColor: C.canvas, transform: `scale(${zoomA})` }}
          />
        </EditorialWindow>
      </div>

      <div style={{ flex: 1 }}>
        <EditorialWindow
          url="ayushscodes-cs.github.io/sentry/replay/"
          badge="REPLAY"
          badgeColor={C.accent}
          cropTopPct={0}
          cropBottomPct={0}
          aspectRatio="16 / 10"
        >
          <Img
            src={staticFile("replay_editorial.png")}
            style={{ width: "100%", height: "100%", objectFit: "contain", transform: `scale(${zoomB})` }}
          />
        </EditorialWindow>
      </div>
    </div>
  );
};

const Scene6Results: React.FC = () => {
  const kpis = [
    ["19/19", "100% Pass on v2.0.0-b (Eval, 2020 Holdout & Gemini)", C.ok],
    ["-74.9%", "Multi-Turn Token Reduction (MTM-01)", C.accent],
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
              borderRadius: 10,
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
          borderRadius: 10,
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

export const GridGuardCover: React.FC = () => {
  return (
    <AbsoluteFill
      style={{
        backgroundColor: C.canvas,
        fontFamily: C.sans,
        color: C.text,
        padding: "40px 52px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      {/* Top editorial header */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          borderBottom: `1px solid ${C.border}`,
          paddingBottom: 14,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 12, height: 12, borderRadius: "50%", backgroundColor: C.accent }} />
          <span style={{ fontSize: 22, fontWeight: 800, letterSpacing: "-0.025em" }}>GridGuard</span>
          <span
            style={{
              fontFamily: C.mono,
              fontSize: 12,
              fontWeight: 700,
              letterSpacing: "0.08em",
              color: C.muted,
              backgroundColor: C.subtle,
              border: `1px solid ${C.border}`,
              padding: "4px 10px",
              borderRadius: 4,
            }}
          >
            SENTRY AGENT TRACING · STREAMABLE-HTTP MCP
          </span>
        </div>
        <div
          style={{
            fontFamily: C.mono,
            fontSize: 12,
            fontWeight: 700,
            color: C.bad,
            backgroundColor: C.badBg,
            border: "1px solid #FECACA",
            padding: "5px 11px",
            borderRadius: 4,
            letterSpacing: "0.06em",
          }}
        >
          HTTP 200 OK · 58.76 HZ BLACKOUT
        </div>
      </div>

      {/* Main split */}
      <div style={{ display: "flex", gap: 36, alignItems: "center", flex: 1, marginTop: 18 }}>
        <div style={{ flex: "0 0 46%", display: "flex", flexDirection: "column", gap: 18 }}>
          <h1
            style={{
              fontSize: 54,
              lineHeight: 1.04,
              fontWeight: 800,
              letterSpacing: "-0.035em",
              margin: 0,
            }}
          >
            When an AI Agent Lies With{" "}
            <span style={{ color: C.accent }}>HTTP 200</span>.
          </h1>
          <p style={{ fontSize: 19, color: C.muted, lineHeight: 1.4, margin: 0 }}>
            Debugging a 3-agent city microgrid &amp; cross-process MCP server with Sentry SDK 3.1.0 on real European grid telemetry.
          </p>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10, marginTop: 4 }}>
            {[
              ["92% → 0%", "STARVATION", C.bad],
              ["-74.9%", "TOKENS", C.accent],
              ["19 / 19", "V2 PASS", C.ok],
            ].map(([val, lbl, col]) => (
              <div
                key={lbl}
                style={{
                  backgroundColor: C.surface,
                  border: `1px solid ${C.borderStrong}`,
                  borderRadius: 6,
                  padding: "10px 12px",
                }}
              >
                <div style={{ fontSize: 24, fontWeight: 800, color: col, letterSpacing: "-0.02em" }}>{val}</div>
                <div style={{ fontFamily: C.mono, fontSize: 10.5, fontWeight: 700, color: C.muted, marginTop: 2 }}>
                  {lbl}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ flex: 1 }}>
          <EditorialWindow url="gridguard-control-room.onrender.com" badge="LIVE" cropTopPct={0} cropBottomPct={0} aspectRatio="16 / 10">
            <Img
              src={staticFile("control_room_v1_blackout.png")}
              style={{ width: "100%", height: "100%", objectFit: "contain" }}
            />
          </EditorialWindow>
        </div>
      </div>

      {/* Bottom strip */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          borderTop: `1px solid ${C.border}`,
          paddingTop: 12,
          fontFamily: C.mono,
          fontSize: 12,
          color: C.muted,
        }}
      >
        <span>3 AGENTS · DUAL GEN_AI.DECIDE · GROQ + GOOGLE GEMINI · OPSD 2019/2020</span>
        <span style={{ color: C.text, fontWeight: 700 }}>github.com/ayushscodes-cs/sentry</span>
      </div>
    </AbsoluteFill>
  );
};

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
            <Audio src={staticFile(scene.file)} />
            <ChromeFrame chapterLabel={scene.title} cues={scene.cues} sceneIndex={idx}>
              <Comp />
            </ChromeFrame>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
