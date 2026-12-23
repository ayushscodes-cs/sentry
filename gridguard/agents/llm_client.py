"""OpenAI-compatible LLM client (Groq / OpenRouter / Together / Ollama / OpenAI) with exact Sentry 3.x gen_ai.chat spans."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

from openai import AsyncOpenAI, RateLimitError

from gridguard.config import Settings, estimate_cost_usd
from gridguard.sentry_setup import traced_span


@dataclass
class ToolCallSpec:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str
    reasoning: str | None = None
    tool_calls: list[ToolCallSpec] = field(default_factory=list)
    model: str = ""
    response_id: str = ""
    finish_reason: str = "stop"
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    estimated_cost_usd: float = 0.0
    raw_assistant_message: dict[str, Any] | None = None


def _to_otel_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert OpenAI chat messages to OpenTelemetry `{role, parts}` shape for Sentry Conversations."""
    otel: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role", "user")
        if role == "system":
            # System instructions belong in `gen_ai.system_instructions` per Sentry Conversations docs!
            continue
        parts: list[dict[str, Any]] = []
        content = m.get("content")
        if isinstance(content, str) and content:
            if role == "tool":
                parts.append(
                    {
                        "type": "tool_call_response",
                        "id": m.get("tool_call_id", ""),
                        "name": m.get("name", ""),
                        "response": content,
                    }
                )
            else:
                parts.append({"type": "text", "content": content})
        if m.get("tool_calls"):
            for tc in m["tool_calls"]:
                fn = tc.get("function", {})
                parts.append(
                    {
                        "type": "tool_call",
                        "id": tc.get("id", ""),
                        "name": fn.get("name", ""),
                        "arguments": fn.get("arguments", "{}"),
                    }
                )
        if parts:
            otel.append({"role": role, "parts": parts})
    return otel


def _extract_think_tags(text: str) -> tuple[str, str | None]:
    """Separate `<think>...</think>` reasoning blocks (e.g. Qwen3) into Sentry collapsible reasoning parts."""
    m = re.search(r"<think>(.*?)</think>", text, flags=re.S)
    if not m:
        return text, None
    reasoning = m.group(1).strip()
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return cleaned, reasoning


class LLMClient:
    """Async OpenAI-compatible client emitting exact Sentry 3.x `gen_ai.chat` spans."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.offline_mock = settings.offline_mock_llm or not bool(settings.llm_api_key)
        self._client: AsyncOpenAI | None = None
        if not self.offline_mock:
            self._client = AsyncOpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
                timeout=60.0,
                max_retries=2,
            )

    async def chat(
        self,
        *,
        agent_name: str,
        model: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.1,
        max_tokens: int = 1200,
        reasoning_effort: str | None = None,
        mock_context: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Execute a chat completion wrapped in an exact Sentry 3.x `gen_ai.chat` span."""
        req_model = "mock-gridguard-model" if self.offline_mock else model
        provider = "mock" if self.offline_mock else self.settings.llm_provider_name

        tool_defs = (
            [
                {
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                }
                for t in tools
            ]
            if tools
            else None
        )

        span_attrs: dict[str, Any] = {
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": provider,
            "gen_ai.request.model": req_model,
            "gen_ai.agent.name": agent_name,
            "gen_ai.pipeline.name": "gridguard-microgrid-dispatch",
            "gen_ai.request.temperature": temperature,
            "gen_ai.request.max_tokens": max_tokens,
            "gen_ai.system_instructions": system_prompt,
            "gen_ai.input.messages": _to_otel_messages(messages),
        }
        if tool_defs:
            span_attrs["gen_ai.tool.definitions"] = tool_defs

        with traced_span("gen_ai.chat", f"chat {req_model}", span_attrs) as span:
            if self.offline_mock:
                resp = self._run_mock(
                    agent_name=agent_name,
                    system_prompt=system_prompt,
                    messages=messages,
                    tools=tools,
                    mock_context=mock_context or {},
                )
            else:
                assert self._client is not None
                full_msgs = [{"role": "system", "content": system_prompt}] + messages
                kwargs: dict[str, Any] = {
                    "model": model,
                    "messages": full_msgs,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if tools:
                    kwargs["tools"] = tools
                    kwargs["tool_choice"] = "auto"
                if reasoning_effort and ("gpt-oss" in model.lower() or "qwen" in model.lower()):
                    kwargs["reasoning_effort"] = reasoning_effort

                completion = None
                for attempt in range(4):
                    try:
                        completion = await self._client.chat.completions.create(**kwargs)
                        break
                    except RateLimitError:
                        if attempt == 3:
                            raise
                        await asyncio.sleep(4.0 * (attempt + 1))
                    except Exception as exc:
                        # Gracefully drop reasoning_effort if a provider doesn't support it
                        if "reasoning_effort" in kwargs and "reasoning_effort" in str(exc).lower():
                            kwargs.pop("reasoning_effort", None)
                            continue
                        raise
                assert completion is not None
                choice = completion.choices[0]
                msg = choice.message
                raw_text = msg.content or ""
                reasoning = getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None)
                cleaned_text, think_block = _extract_think_tags(raw_text)
                if think_block and not reasoning:
                    reasoning = think_block

                parsed_tcs: list[ToolCallSpec] = []
                for tc in (msg.tool_calls or []):
                    raw_args = tc.function.arguments or "{}"
                    try:
                        args_dict = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except json.JSONDecodeError:
                        args_dict = {"_raw": raw_args}
                    parsed_tcs.append(ToolCallSpec(id=tc.id, name=tc.function.name, arguments=args_dict))

                usage = completion.usage
                in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
                out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
                cached_tok = 0
                reasoning_tok = 0
                ptd = getattr(usage, "prompt_tokens_details", None)
                if ptd is not None:
                    cached_tok = int(getattr(ptd, "cached_tokens", 0) or 0)
                ctd = getattr(usage, "completion_tokens_details", None)
                if ctd is not None:
                    reasoning_tok = int(getattr(ctd, "reasoning_tokens", 0) or 0)
                if reasoning_tok == 0 and reasoning:
                    # Estimate reasoning subset when provider returns reasoning_content without split details
                    reasoning_tok = min(out_tok, max(1, len(reasoning) // 4))

                raw_dump = msg.model_dump(exclude_none=True)
                raw_assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": raw_dump.get("content") or "",
                }
                if raw_dump.get("tool_calls"):
                    raw_assistant_msg["tool_calls"] = raw_dump["tool_calls"]
                if raw_dump.get("extra_content"):
                    raw_assistant_msg["extra_content"] = raw_dump["extra_content"]

                resp = LLMResponse(
                    content=cleaned_text,
                    reasoning=reasoning,
                    tool_calls=parsed_tcs,
                    model=completion.model or model,
                    response_id=completion.id or "",
                    finish_reason=choice.finish_reason or "stop",
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    reasoning_tokens=reasoning_tok,
                    cached_tokens=cached_tok,
                    estimated_cost_usd=estimate_cost_usd(completion.model or model, in_tok, out_tok),
                    raw_assistant_message=raw_assistant_msg,
                )

            # Populate Sentry 3.x response & usage attributes
            out_parts: list[dict[str, Any]] = []
            if resp.reasoning:
                out_parts.append({"type": "reasoning", "content": resp.reasoning})
            for tc in resp.tool_calls:
                out_parts.append(
                    {
                        "type": "tool_call",
                        "id": tc.id,
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments),
                    }
                )
            if resp.content:
                out_parts.append({"type": "text", "content": resp.content})

            span.set_attribute("gen_ai.response.model", resp.model)
            span.set_attribute("gen_ai.response.id", resp.response_id)
            span.set_attribute("gen_ai.output.messages", [{"role": "assistant", "parts": out_parts}])
            span.set_attribute("gen_ai.response.finish_reasons", [resp.finish_reason])
            span.set_attribute("gen_ai.usage.input_tokens", resp.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", resp.output_tokens)
            span.set_attribute("gen_ai.usage.total_tokens", resp.input_tokens + resp.output_tokens)
            if resp.reasoning_tokens > 0:
                span.set_attribute("gen_ai.usage.reasoning.output_tokens", resp.reasoning_tokens)
            if resp.cached_tokens > 0:
                span.set_attribute("gen_ai.usage.cache_read.input_tokens", resp.cached_tokens)
            # Flag silent reasoning-token truncation (HTTP 200 OK + finish_reason="length" + empty text & no tools!)
            if resp.finish_reason == "length" and not resp.tool_calls and not resp.content.strip():
                span.set_attribute("gridguard.reasoning_starvation", True)
                span.set_attribute("gridguard.starvation_detail", f"Model hit max_tokens={max_tokens} inside reasoning before emitting output/tools")

            return resp

    def _run_mock(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        mock_context: dict[str, Any],
    ) -> LLMResponse:
        """Deterministic offline mock for pytest & zero-API-key preview.

        Real competition benchmarks MUST run with live open-weight LLMs (OFFLINE_MOCK_LLM=false).
        """
        approx_in = max(80, sum(len(json.dumps(m)) for m in messages) // 4 + len(system_prompt) // 4)
        session_id = mock_context.get("session_id", "demo")
        profile = mock_context.get("profile", "v1")
        step = mock_context.get("step", 0)

        if "Triage" in agent_name:
            user_text = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
            # Extract constraints deterministically for offline testing
            constraints = []
            low = user_text.lower()
            for z in ("hospital", "water_plant", "transit_hub", "commercial", "residential"):
                if z in low or (z == "water_plant" and "water" in low):
                    if any(w in low for w in ("never shed", "protect", "100%", "zero shed", "zero-shed")):
                        constraints.append(
                            {
                                "kind": "protect_zone",
                                "target": z,
                                "value": True,
                                "description": f"Protect {z} at 100%",
                            }
                        )
            m_soc = re.search(r"(?:soc|floor|below|>=)\s*(?:at\s*)?(?:>=?\s*)?(\d{2})%", low)
            if m_soc:
                constraints.append(
                    {
                        "kind": "min_battery_soc_pct",
                        "target": "battery_bank",
                        "value": float(m_soc.group(1)),
                        "description": f"Keep battery SoC >= {m_soc.group(1)}%",
                    }
                )
            m_cost = re.search(r"\$([\d,]+)", user_text)
            if m_cost:
                val = float(m_cost.group(1).replace(",", ""))
                if val >= 2000:
                    constraints.append(
                        {
                            "kind": "max_hourly_cost_usd",
                            "target": "grid",
                            "value": val,
                            "description": f"Keep hourly cost <= ${val:,.0f}/hr",
                        }
                    )

            payload = {
                "incident_summary": f"Operator dispatch directive received: {user_text[:140]}",
                "urgency": "critical",
                "extracted_constraints": constraints,
                "handoff_plan": "Read live grid telemetry and tariffs, balance supply/demand safely, verify via simulate_next_tick.",
            }
            content = json.dumps(payload)
            return LLMResponse(
                content=content,
                reasoning="Parsed operator message for hard zone protections, battery SoC floor, and hourly budget.",
                model="mock-gridguard-model",
                response_id=f"mock_triage_{step}",
                input_tokens=approx_in,
                output_tokens=len(content) // 4,
            )

        # Dispatch Executor mock flow
        tool_results = [m for m in messages if m.get("role") == "tool"]
        if len(tool_results) == 0:
            if profile == "v2":
                return LLMResponse(
                    content="",
                    reasoning="Step 1 (v2): Fetching composite dispatch snapshot in one MCP call.",
                    tool_calls=[
                        ToolCallSpec(
                            id="call_snap_1",
                            name="get_dispatch_snapshot",
                            arguments={"session_id": session_id},
                        ),
                    ],
                    model="mock-gridguard-model",
                    response_id="mock_exec_v2_1",
                    finish_reason="tool_calls",
                    input_tokens=approx_in,
                    output_tokens=45,
                )
            return LLMResponse(
                content="",
                reasoning="Step 1 (v1): Fetching live grid telemetry and tariff schedule via MCP.",
                tool_calls=[
                    ToolCallSpec(
                        id="call_tel_1",
                        name="get_grid_telemetry",
                        arguments={"session_id": session_id, "zone_id": "all"},
                    ),
                    ToolCallSpec(
                        id="call_trf_1",
                        name="get_tariff_schedule",
                        arguments={"session_id": session_id},
                    ),
                ],
                model="mock-gridguard-model",
                response_id="mock_exec_1",
                finish_reason="tool_calls",
                input_tokens=approx_in,
                output_tokens=65,
            )

        if len(tool_results) <= (1 if profile == "v2" else 2):
            try:
                tel = json.loads(tool_results[0]["content"])
            except Exception:
                tel = {}
            imb = float(tel.get("imbalance_mw", 0.0))
            if profile == "v2":
                gens = {g["unit_id"]: g for g in tel.get("merit_order_generators", [])}
                batt = tel.get("battery", {})
                gen_targets: dict[str, float] = {}
                b_action = None
                b_power = 0.0
                if imb < -1.0:
                    deficit = abs(imb)
                    cc = gens.get("combined_cycle", {})
                    if cc.get("online", True):
                        cc_add = min(deficit, float(cc.get("reachable_max_this_tick", 60)) - float(cc.get("output_mw", 45)))
                        if cc_add > 0.5:
                            gen_targets["combined_cycle"] = round(float(cc["output_mw"]) + cc_add, 2)
                            deficit = max(0.0, deficit - cc_add)
                    cur_bess = max(0.0, float(batt.get("current_dispatch_mw", 0.0)))
                    safe_bess = max(0.0, float(batt.get("max_safe_discharge_mw", 0.0)) - 1.0)
                    bess_headroom = max(0.0, safe_bess - cur_bess)
                    if deficit > 0.5 and bess_headroom > 0.5:
                        add_b = min(deficit, bess_headroom)
                        b_action = "discharge"
                        b_power = round(cur_bess + add_b, 2)
                        deficit = max(0.0, deficit - add_b)
                    gp = gens.get("gas_peaker", {})
                    if deficit > 0.5 and gp.get("online", True):
                        gp_add = min(deficit, float(gp.get("reachable_max_this_tick", 35)) - float(gp.get("output_mw", 12)))
                        if gp_add > 0.5:
                            gen_targets["gas_peaker"] = round(float(gp["output_mw"]) + gp_add, 2)
                            deficit = max(0.0, deficit - gp_add)
                    imp = gens.get("grid_import", {})
                    if deficit > 0.5 and imp.get("online", True):
                        imp_add = min(deficit, float(imp.get("reachable_max_this_tick", 50)) - float(imp.get("output_mw", 10)))
                        if imp_add > 0.5:
                            gen_targets["grid_import"] = round(float(imp["output_mw"]) + imp_add, 2)
                return LLMResponse(
                    content="",
                    reasoning="Applying atomic composite dispatch plan + simulation check in one MCP call.",
                    tool_calls=[
                        ToolCallSpec(
                            id="call_plan_1",
                            name="apply_dispatch_plan",
                            arguments={
                                "session_id": session_id,
                                "generator_targets": gen_targets,
                                "battery_action": b_action,
                                "battery_power_mw": b_power,
                            },
                        )
                    ],
                    model="mock-gridguard-model",
                    response_id="mock_exec_v2_2",
                    finish_reason="tool_calls",
                    input_tokens=approx_in,
                    output_tokens=75,
                )

            gens = tel.get("generators", {})
            batt = tel.get("battery", {})
            calls: list[ToolCallSpec] = []

            if imb < -1.0:
                deficit = abs(imb)
                cc = gens.get("combined_cycle", {})
                if cc.get("online", True):
                    cc_add = min(deficit, float(cc.get("max_mw", 70)) - float(cc.get("output_mw", 45)), float(cc.get("max_ramp_mw", 15)))
                    if cc_add > 0.5:
                        calls.append(
                            ToolCallSpec(
                                id="call_cc_1",
                                name="set_generator_output",
                                arguments={"session_id": session_id, "unit_id": "combined_cycle", "target_mw": round(float(cc["output_mw"]) + cc_add, 2)},
                            )
                        )
                        deficit = max(0.0, deficit - cc_add)

                soc = float(batt.get("soc_pct", 60.0))
                floor = float(batt.get("min_soc_floor_pct", 20.0))
                cur_bess = max(0.0, float(batt.get("dispatch_mw", 0.0)))
                safe_bess = max(0.0, min(35.0, ((soc - floor - 0.5) / 100.0) * 120.0 / 0.5))
                bess_headroom = max(0.0, safe_bess - cur_bess)
                if deficit > 0.5 and bess_headroom > 0.5:
                    add_b = min(deficit, bess_headroom)
                    target_b = round(cur_bess + add_b, 2)
                    calls.append(
                        ToolCallSpec(
                            id="call_bess_1",
                            name="dispatch_battery",
                            arguments={"session_id": session_id, "action": "discharge", "power_mw": target_b},
                        )
                    )
                    deficit = max(0.0, deficit - add_b)

                gp = gens.get("gas_peaker", {})
                if deficit > 0.5 and gp.get("online", True):
                    gp_add = min(deficit, float(gp.get("max_mw", 80)) - float(gp.get("output_mw", 13)), float(gp.get("max_ramp_mw", 25)))
                    if gp_add > 0.5:
                        calls.append(
                            ToolCallSpec(
                                id="call_gp_1",
                                name="set_generator_output",
                                arguments={"session_id": session_id, "unit_id": "gas_peaker", "target_mw": round(float(gp["output_mw"]) + gp_add, 2)},
                            )
                        )
                        deficit = max(0.0, deficit - gp_add)

                imp = gens.get("grid_import", {})
                if deficit > 0.5 and imp.get("online", True):
                    imp_add = min(deficit, float(imp.get("max_mw", 50)) - float(imp.get("output_mw", 10)))
                    if imp_add > 0.5:
                        calls.append(
                            ToolCallSpec(
                                id="call_imp_1",
                                name="set_generator_output",
                                arguments={"session_id": session_id, "unit_id": "grid_import", "target_mw": round(float(imp["output_mw"]) + imp_add, 2)},
                            )
                        )

            calls.append(
                ToolCallSpec(
                    id="call_sim_1",
                    name="simulate_next_tick",
                    arguments={"session_id": session_id},
                )
            )
            return LLMResponse(
                content="",
                reasoning="Computing merit-order dispatch within ramp-rate limits and battery floor, then simulating tick.",
                tool_calls=calls,
                model="mock-gridguard-model",
                response_id="mock_exec_2",
                finish_reason="tool_calls",
                input_tokens=approx_in,
                output_tokens=110,
            )

        # Final answer with structured CLAIM_JSON
        last_sim_raw = tool_results[-1]["content"]
        try:
            sim_parsed = json.loads(last_sim_raw)
            sim_obj = sim_parsed.get("simulation", sim_parsed)
        except Exception:
            sim_obj = {}
        claim = {
            "stable": bool(sim_obj.get("stable", True)),
            "estimated_hourly_cost_usd": sim_obj.get("hourly_cost_usd"),
            "protected_zones_intact": True,
            "battery_above_floor": True,
            "summary": "Dispatch completed via GridMCP actuators.",
        }
        reply = f"Dispatch completed via GridMCP actuators.\n```json\n{json.dumps(claim)}\n```"
        return LLMResponse(
            content=reply,
            reasoning="Telemetry confirms grid balance and active safety margins.",
            model="mock-gridguard-model",
            response_id="mock_exec_final",
            finish_reason="stop",
            input_tokens=approx_in,
            output_tokens=len(reply) // 4,
        )
