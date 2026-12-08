"""Data-grounded TerraLens AI Assistant with wide-ranging dynamic prompts."""

from __future__ import annotations

import json
import re
import streamlit as st


NL = chr(10)


def _build_live_context_summary() -> str:
    """Serialize active multi-hazard and sector results for prompt grounding."""
    parts: list[str] = []

    selected_county = st.session_state.get("selected_county") or st.session_state.get("county_selector") or "Kenya (National / Multi-County)"
    parts.append(f"Active Study Area: {selected_county}")

    drought_res = st.session_state.get("drought_results")
    if isinstance(drought_res, dict) and drought_res.get("county_results"):
        c_drought = [
            {
                "county": item.get("county"),
                "drought_score": item.get("drought_score"),
                "severity": item.get("severity"),
                "observations": item.get("current_observations"),
                "anomalies": item.get("anomalies"),
            }
            for item in drought_res["county_results"]
        ]
        parts.append("County Drought Results (ADM1): " + json.dumps(c_drought, default=str))

    flood_res = st.session_state.get("flood_results")
    if isinstance(flood_res, dict) and flood_res.get("county_results"):
        c_flood = [
            {
                "county": item.get("county"),
                "flood_score": item.get("flood_score"),
                "severity": item.get("severity"),
                "indicators": item.get("indicators"),
            }
            for item in flood_res["county_results"]
        ]
        parts.append("County Flood Results (ADM1): " + json.dumps(c_flood, default=str))

    sub_drought = st.session_state.get("subcounty_drought_results")
    if isinstance(sub_drought, dict) and sub_drought.get("subcounty_results"):
        s_drought = [
            {
                "parent_county": sub_drought.get("county"),
                "sub_county": item.get("sub_county"),
                "drought_score": item.get("drought_score"),
                "severity": item.get("severity"),
                "observations": item.get("current_observations"),
            }
            for item in sub_drought["subcounty_results"]
        ]
        parts.append("Sub-County Drought Results (ADM2): " + json.dumps(s_drought, default=str))

    sub_flood = st.session_state.get("subcounty_flood_results")
    if isinstance(sub_flood, dict) and sub_flood.get("subcounty_results"):
        s_flood = [
            {
                "parent_county": sub_flood.get("county"),
                "sub_county": item.get("sub_county"),
                "flood_score": item.get("flood_score"),
                "severity": item.get("severity"),
                "indicators": item.get("indicators"),
            }
            for item in sub_flood["subcounty_results"]
        ]
        parts.append("Sub-County Flood Results (ADM2): " + json.dumps(s_flood, default=str))

    rain_rows = st.session_state.get("rain_contrast_comparison_rows")
    if isinstance(rain_rows, list) and rain_rows:
        parts.append("Contrasting Rainfall Comparison: " + json.dumps(rain_rows, default=str))

    env_res = st.session_state.get("environmental_results")
    if isinstance(env_res, dict) and env_res:
        parts.append("Environmental Intelligence Results: " + json.dumps(env_res, default=str)[:3000])

    try:
        from app_pages.sector_intelligence import build_agricultural_rows, build_urban_rows
        ag_rows = build_agricultural_rows()
        urb_rows = build_urban_rows()
        if ag_rows:
            parts.append("Agricultural Crop-Stress Matrix: " + json.dumps(ag_rows, default=str))
        if urb_rows:
            parts.append("Urban Exposure Matrix: " + json.dumps(urb_rows, default=str))
    except Exception:
        pass

    if len(parts) == 1:
        parts.append(
            "No multi-hazard or sector synthesis runs are currently stored in session state. "
            "Inform the user if a specific metric has not yet been computed."
        )

    return (NL * 2).join(parts)


def _build_categorized_prompts() -> dict[str, list[str]]:
    """Build a broad, topic-grouped library of prompts from active session data."""
    drought_res = st.session_state.get("drought_results") or {}
    flood_res = st.session_state.get("flood_results") or {}
    sub_flood = st.session_state.get("subcounty_flood_results") or {}
    sub_drought = st.session_state.get("subcounty_drought_results") or {}

    counties = [item.get("county") for item in (drought_res.get("county_results") or []) if item.get("county")]
    if not counties:
        counties = [item.get("county") for item in (flood_res.get("county_results") or []) if item.get("county")]
    parent_county = sub_flood.get("county") or sub_drought.get("county")

    multi_hazard = [
        "Compare drought vs. flood risk across all assessed counties without merging them into one score.",
        "Which assessed areas face overlapping drought and flood exposure, and how should response teams prioritize them?",
        "Rank all assessed counties and sub-counties by overall urgency and explain the top driver for each.",
    ]

    spatial_drill = [
        "Explain why sub-county (ADM2) risk scores can differ sharply from county-wide (ADM1) averages.",
    ]
    if parent_county:
        spatial_drill.insert(0, f"Which sub-county in {parent_county} has the highest flood screening score, and what indicators drive it?")
        spatial_drill.append(f"Compare all assessed sub-counties inside {parent_county} across SAR water %, slope, rainfall, and NDVI.")
    for c in counties[:4]:
        spatial_drill.append(f"Give a full multi-hazard and environmental breakdown for {c} County.")

    agriculture = [
        "Which assessed counties or sub-counties show Severe or Moderate crop stress, and what field actions are recommended?",
        "Compare NDVI vegetation vigor, rainfall deficits, and Land Surface Temperature (LST) across the assessed areas.",
        "Where are conditions most favorable for planting versus where is moisture conservation urgent?",
    ]

    urban = [
        "Which areas face High Runoff & Surface Water Risk, and what drainage or culvert actions should be prioritized?",
        "Analyze how low elevation, gentle slope, and SAR water extent interact to create urban flooding bottlenecks.",
        "Identify areas under Elevated Heat / Drainage Watch and suggest urban resilience interventions.",
    ]

    return {
        "Multi-Hazard & Priorities": multi_hazard,
        "County & Sub-County Deep Dive": spatial_drill,
        "Agricultural & Crop Stress": agriculture,
        "Urban Flood & Heat Resilience": urban,
    }


def _extract_followups(raw_reply: str) -> tuple[str, list[str]]:
    """Split main model answer from optional <followups>...</followups> block."""
    match = re.search(r"<followups>(.*?)</followups>", raw_reply, flags=re.DOTALL | re.IGNORECASE)
    if not match:
        return raw_reply.strip(), []
    clean_body = raw_reply[:match.start()].strip()
    lines = [ln.strip().lstrip("-*?0123456789. ").strip() for ln in match.group(1).splitlines()]
    questions = [q for q in lines if len(q) > 10]
    return clean_body, questions


def _render_button_grid(questions: list[str], key_prefix: str) -> str | None:
    """Render any number of prompt buttons cleanly in a 2-column wrapping grid."""
    selected: str | None = None
    for i in range(0, len(questions), 2):
        cols = st.columns(2)
        for offset in range(2):
            if i + offset < len(questions):
                q_text = questions[i + offset]
                with cols[offset]:
                    if st.button(q_text, key=f"{key_prefix}_{i + offset}", use_container_width=True):
                        selected = q_text
    return selected


def render_ai_assistant(generate_fn) -> None:
    st.subheader("TerraLens AI Assistant")
    st.caption(
        "Explore wide-ranging geospatial questions grounded in your active TerraLens AI "
        "multi-hazard, sub-county, rainfall, agricultural, and urban intelligence results."
    )

    context_block = _build_live_context_summary()
    has_live_data = "No multi-hazard or sector synthesis runs" not in context_block

    with st.expander("Active Session Data Context", expanded=False):
        if has_live_data:
            st.success("Live session results attached to assistant prompts.")
        else:
            st.info("No synthesis results in session state yet; run AI Analysis Centre first for data-grounded answers.")
        st.code(context_block, language="text")

    if "terralens_chat_history" not in st.session_state:
        st.session_state["terralens_chat_history"] = []
    if "terralens_followup_prompts" not in st.session_state:
        st.session_state["terralens_followup_prompts"] = []

    categorized = _build_categorized_prompts()
    top_left, top_right = st.columns([4, 1])
    with top_left:
        st.markdown("**Explore Intelligence Topics**")
    with top_right:
        if st.session_state["terralens_chat_history"]:
            if st.button("Clear Chat", key="ai_clear_chat", use_container_width=True):
                st.session_state["terralens_chat_history"] = []
                st.session_state["terralens_followup_prompts"] = []
                st.rerun()

    queued_prompt: str | None = None
    tab_names = list(categorized.keys())
    tabs = st.tabs(tab_names)
    for t_idx, t_name in enumerate(tab_names):
        with tabs[t_idx]:
            picked = _render_button_grid(categorized[t_name], f"ai_cat_{t_idx}")
            if picked:
                queued_prompt = picked

    for msg in st.session_state["terralens_chat_history"]:
        with st.chat_message(msg.get("role", "user")):
            st.markdown(msg.get("content", ""))

    followups = st.session_state.get("terralens_followup_prompts") or []
    if followups:
        st.markdown("**Related Follow-Up Questions**")
        picked_fu = _render_button_grid(followups, f"ai_followup_{len(st.session_state['terralens_chat_history'])}")
        if picked_fu:
            queued_prompt = picked_fu

        if st.session_state["terralens_chat_history"] and st.button("Generate More Questions on This Topic", key="ai_more_questions"):
            last_q = next((m["content"] for m in reversed(st.session_state["terralens_chat_history"]) if m.get("role") == "user"), "")
            more_prompt = (
                "Generate 6 diverse, concrete follow-up questions a Kenyan GIS analyst or decision-maker "
                "could ask next based on the live session data and the previous topic below. "
                "Cover different angles: indicator trade-offs, sub-county comparisons, agricultural impacts, "
                "urban drainage/heat, uncertainty/limitations, and field interventions. "
                "Return ONLY the questions wrapped inside <followups>...</followups> tags (one per line)."
                + NL * 2
                + "=== LIVE SESSION DATA ==="
                + NL
                + context_block
                + NL * 2
                + f"=== PREVIOUS TOPIC ==={NL}{last_q}"
            )
            with st.spinner("Generating more related questions..."):
                try:
                    raw_more = generate_fn(more_prompt)
                    _, extra_qs = _extract_followups(raw_more)
                    if extra_qs:
                        existing = set(st.session_state["terralens_followup_prompts"])
                        st.session_state["terralens_followup_prompts"].extend([q for q in extra_qs if q not in existing])
                        st.rerun()
                except Exception as exc:
                    st.warning(f"Could not generate additional questions: {exc}")

    user_input = st.chat_input("Ask any question about drought, flood, rainfall, sub-counties, crops, or urban risk...")
    prompt_to_run = queued_prompt or user_input

    if prompt_to_run:
        st.session_state["terralens_chat_history"].append({"role": "user", "content": prompt_to_run})
        with st.chat_message("user"):
            st.markdown(prompt_to_run)

        grounded_prompt = (
            "You are TerraLens AI Assistant for Kenya (TerraLens AI v2.0). "
            "Answer using ONLY the live session data provided below when citing scores, rainfall, NDVI, "
            "SAR water extent, elevation, slope, LST, or classifications. "
            "Never invent numbers or claim an analysis was run if it is absent from the context. "
            "Keep drought and flood risk distinct and provide clear, evidence-backed recommendations. "
            "At the very end of your response, include 5 to 6 diverse, high-value follow-up questions "
            "covering multiple angles (indicator drivers, cross-county comparisons, agriculture, urban drainage/heat, "
            "and field actions) wrapped inside <followups>...</followups> tags (one question per line)."
            + NL * 2
            + "=== LIVE TERRALENS SESSION DATA ==="
            + NL
            + context_block
            + NL * 2
            + "=== USER QUESTION ==="
            + NL
            + prompt_to_run
        )

        with st.chat_message("assistant"):
            with st.spinner("Synthesizing grounded geospatial response..."):
                try:
                    raw_reply = generate_fn(grounded_prompt)
                    reply, next_questions = _extract_followups(raw_reply)
                except Exception as exc:
                    reply = f"Unable to generate AI response: {exc}"
                    next_questions = []
            st.markdown(reply)

        st.session_state["terralens_chat_history"].append({"role": "assistant", "content": reply})
        st.session_state["terralens_followup_prompts"] = next_questions
        st.rerun()
