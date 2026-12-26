"""Reports Centre renderer for TerraLens AI."""



from __future__ import annotations
import re



import csv

import io

import json

from datetime import datetime

import streamlit as st



NL = chr(10)





def _md_table(rows: list[dict]) -> str:

    if not rows:

        return "_No records available._" + NL

    headers = list(rows[0].keys())

    lines = [

        "| " + " | ".join(str(h) for h in headers) + " |",

        "| " + " | ".join("---" for _ in headers) + " |",

    ]

    for row in rows:

        vals = [

            str(row.get(h, "N/A") if row.get(h) is not None else "N/A").replace("|", "/")

            for h in headers

        ]

        lines.append("| " + " | ".join(vals) + " |")

    return NL.join(lines) + NL





def _inline_md_html(raw: object) -> str:
    import html as _std_html
    import re as _std_re
    escaped = _std_html.escape(str(raw if raw is not None else ""))
    return _std_re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)

def _build_printable_html(md_body: str) -> str:

    """Render a styled, print-ready HTML executive briefing with KPI banner and clean typography."""

    import html as _html

    from datetime import datetime, timezone

    try:
        from datetime import datetime as _dt, timezone as _tz
        stamp = _dt.now(_tz.utc).strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        stamp = "UTC"
    try:
        from datetime import datetime as _dt, timezone as _tz
        stamp = _dt.now(_tz.utc).strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        stamp = "UTC"

    lines = str(md_body or "").splitlines()

    html_blocks: list[str] = []

    in_table = False

    for raw in lines:

        line = raw.strip()

        if not line:

            if in_table:

                html_blocks.append("</tbody></table>")

                in_table = False

            continue

        if "|" in line and not line.startswith(("#", "-", "*")):

            cells = [c.strip() for c in line.strip("|").split("|")]

            if all(set(c) <= {"-", ":"} for c in cells):

                continue

            if not in_table:

                html_blocks.append("<table><thead><tr>" + "".join(f"<th>{_inline_md_html(c)}</th>" for c in cells) + "</tr></thead><tbody>")

                in_table = True

            else:

                html_blocks.append("<tr>" + "".join(f"<td>{_inline_md_html(c)}</td>" for c in cells) + "</tr>")

            continue

        if in_table:

            html_blocks.append("</tbody></table>")

            in_table = False

        if line.startswith("### "):

            html_blocks.append(f"<h3>{_inline_md_html(line[4:])}</h3>")

        elif line.startswith("## "):

            html_blocks.append(f"<h2>{_inline_md_html(line[3:])}</h2>")

        elif line.startswith("# "):

            html_blocks.append(f"<h1>{_inline_md_html(line[2:])}</h1>")

        elif line.startswith(("- ", "* ")):

            html_blocks.append(f"<li>{_inline_md_html(line[2:])}</li>")

        else:

            html_blocks.append(f"<p>{_inline_md_html(line)}</p>")

    if in_table:

        html_blocks.append("</tbody></table>")

    _sep = NL if isinstance(NL, str) else "\n"
    body_html = _sep.join(html_blocks)

    return (

        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"

        "<title>TerraLens AI v2.1 — Kenya Geospatial Intelligence Briefing</title>"

        "<style>"

        "html,body{background:#ffffff !important;color:#0f172a !important;margin:0;padding:0;}body{font-family:'Segoe UI',Inter,Arial,sans-serif;max-width:980px;margin:16px auto;padding:24px 28px;border-radius:12px;box-shadow:0 4px 20px rgba(15,23,42,0.12);line-height:1.6;font-size:14px;}"

        "header{background:linear-gradient(135deg,#0f766e,#115e59);color:#ffffff !important;padding:20px 24px;border-radius:10px;margin-bottom:24px;}"

        "header h1{margin:0;font-size:22px;font-weight:700;color:#ffffff !important;} header .meta{font-size:12.5px;color:#ecfdf5 !important;margin-top:6px;}h1,h2,h3,p,li,strong{color:#0f172a;}h1{font-size:20px;font-weight:700;margin:18px 0 10px;}"

        "h2{color:#0f766e !important;border-bottom:2px solid #99f6e4;padding-bottom:5px;margin-top:26px;font-size:17px;font-weight:700;}"

        "h3{color:#1e293b !important;margin-top:16px;font-size:15px;font-weight:700;}"

        "table{width:100%;border-collapse:collapse;margin:14px 0;font-size:13px;background:#ffffff !important;}"

        "th{background:#0f766e !important;color:#ffffff !important;font-weight:600;text-align:left;padding:9px 10px;border:1px solid #0f766e;}"

        "td{padding:8px 10px;border:1px solid #cbd5e1;color:#0f172a !important;}tbody tr:nth-child(odd){background:#ffffff !important;}tbody tr:nth-child(even){background:#f1f5f9 !important;}"

        "li{margin:5px 0 5px 20px;color:#1e293b !important;} p{margin:8px 0;color:#1e293b !important;}"

        "@media print{body{margin:10px;} header{-webkit-print-color-adjust:exact;print-color-adjust:exact;}}"

        "</style></head><body>"

        f"<header><h1>TerraLens AI v2.1 — Kenya Multi-Hazard Executive Briefing</h1><div class=\"meta\">Generated: {stamp} | Google Earth Engine (Sentinel-1/2, Landsat 8/9, CHIRPS v3, SRTM, JRC GSW)</div></header>"

        f'<div class="report-card" style="background:#ffffff !important;color:#0f172a !important;padding:22px 26px;border-radius:10px;border:1px solid #cbd5e1;">{body_html}</div></body></html>'

    )





def render_reports_centre() -> None:

    st.subheader("Reports Centre")

    st.caption(

        "Review and export multi-county & sub-county rainfall, drought, flood, "

        "and environmental intelligence briefings."

    )



    ai_rows = st.session_state.get("rain_contrast_comparison_rows") or []

    drought_res = st.session_state.get("drought_results")

    flood_res = st.session_state.get("flood_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")

    sub_flood_res = st.session_state.get("subcounty_flood_results")

    env_res = st.session_state.get("environmental_results")
    rainfall_res = st.session_state.get("rainfall_results")
    _county_label = st.session_state.get("selected_study_area") or "All Kenya"
    _subcounty_label = st.session_state.get("selected_subcounty")
    active_study_area = (
        f"{_subcounty_label}, {_county_label}"
        if (
            _subcounty_label
            and _subcounty_label != "All sub-counties"
            and _county_label != "All Kenya"
        )
        else _county_label
    )



    d_rows: list[dict] = []

    if isinstance(drought_res, dict):

        for item in drought_res.get("county_results") or []:

            obs = item.get("current_observations") or {}

            anom = item.get("anomalies") or {}

            d_rows.append(

                {

                    "County": item.get("county"),

                    "Drought Score": item.get("drought_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": obs.get("rainfall_mm"),
                    "Rainfall SPI (z)": anom.get("rainfall_spi_z"),

                    "NDVI": obs.get("ndvi"),

                    "NDVI Anomaly": anom.get("ndvi_anomaly"),

                    "LST (°C)": obs.get("lst_celsius"),
                    "Missing": ", ".join(item.get("missing_indicators") or []) or "None",

                    "Primary Driver": item.get("primary_driver"),

                }

            )



    f_rows: list[dict] = []

    if isinstance(flood_res, dict):

        for item in flood_res.get("county_results") or []:

            ind = item.get("indicators") or {}

            f_rows.append(

                {

                    "County": item.get("county"),

                    "Flood Score": item.get("flood_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "SAR Water (%)": ind.get("sar_water_pct"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),
                    "Confidence": item.get("data_confidence"),
                    "Missing": ", ".join(item.get("missing_indicators") or []) or "None",

                    "Primary Driver": item.get("primary_driver"),

                }

            )



    sd_rows: list[dict] = []

    if isinstance(sub_drought_res, dict):

        parent_c = sub_drought_res.get("county", "County")

        for item in sub_drought_res.get("subcounty_results") or []:

            obs = item.get("current_observations") or {}

            sd_rows.append(

                {

                    "Parent County": parent_c,

                    "Sub-County": item.get("sub_county"),

                    "Drought Score": item.get("drought_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": obs.get("rainfall_mm"),

                    "NDVI": obs.get("ndvi"),

                    "LST (°C)": obs.get("lst_celsius"),

                    "Primary Driver": item.get("primary_driver"),

                }

            )



    sf_rows: list[dict] = []

    if isinstance(sub_flood_res, dict):

        parent_c = sub_flood_res.get("county", "County")

        for item in sub_flood_res.get("subcounty_results") or []:

            ind = item.get("indicators") or {}

            sf_rows.append(

                {

                    "Parent County": parent_c,

                    "Sub-County": item.get("sub_county"),

                    "Flood Score": item.get("flood_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "SAR Water (%)": ind.get("sar_water_pct"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Primary Driver": item.get("primary_driver"),

                }

            )



    if not any([ai_rows, d_rows, f_rows, sd_rows, sf_rows, env_res]):

        st.info(

            "No active synthesis outputs loaded yet. Run County Multi-Hazard Synthesis or "

            "Sub-County Drill-Down in AI Analysis Centre first, then return here to review and export."

        )

        return



    d_scores = [float(r["Drought Score"]) for r in d_rows if r.get("Drought Score") is not None]

    f_scores = [float(r["Flood Score"]) for r in f_rows if r.get("Flood Score") is not None]

    sub_count = max(len(sd_rows), len(sf_rows))



    k1, k2, k3, k4 = st.columns(4)

    k1.metric("Counties Assessed", str(max(len(d_rows), len(f_rows), len(ai_rows))))

    k2.metric(

        "Mean Drought Score",

        f"{sum(d_scores) / len(d_scores):.2f}" if d_scores else "N/A",

    )

    k3.metric(

        "Mean Flood Score",

        f"{sum(f_scores) / len(f_scores):.2f}" if f_scores else "N/A",

    )

    k4.metric("Sub-Counties Assessed", str(sub_count))



    st.divider()



    if d_rows:

        st.markdown("### 1. County-Level Drought Risk Assessment")

        st.dataframe(d_rows, hide_index=True)



    if f_rows:

        st.markdown("### 2. County-Level Flood Risk Assessment")

        st.dataframe(f_rows, hide_index=True)



    if sd_rows or sf_rows:

        drill_parent = (

            (sub_drought_res or {}).get("county")

            or (sub_flood_res or {}).get("county")

            or "Selected County"

        )

        st.markdown(f"### 3. Sub-County Spatial Drill-Down ({drill_parent})")

        if sd_rows:

            st.markdown("#### Sub-County Drought Indicators")

            st.dataframe(sd_rows, hide_index=True)

        if sf_rows:

            st.markdown("#### Sub-County Flood Indicators")

            st.dataframe(sf_rows, hide_index=True)



    if isinstance(ai_rows, list) and ai_rows:

        st.markdown("### 4. Contrasting Counties Rainfall Comparison")

        st.dataframe(ai_rows, hide_index=True)



    if isinstance(env_res, dict) and env_res:

        st.markdown("### 5. Environmental Intelligence Snapshot")

        st.json(

            {

                "study_area": env_res.get("study_area"),

                "start_date": env_res.get("start_date"),

                "end_date": env_res.get("end_date"),

                "indices": env_res.get("indices"),

                "temperature": env_res.get("temperature"),

            }

        )



    _rf_start = (rainfall_res or {}).get("start_date") if isinstance(rainfall_res, dict) else None
    _env_start = (env_res or {}).get("start_date") if isinstance(env_res, dict) else None
    window_start = (
        (drought_res or {}).get("start_date")
        or (flood_res or {}).get("start_date")
        or _env_start
        or _rf_start
        or "N/A"
    )
    _rf_end = (rainfall_res or {}).get("end_date") if isinstance(rainfall_res, dict) else None
    _env_end = (env_res or {}).get("end_date") if isinstance(env_res, dict) else None
    window_end = (
        (drought_res or {}).get("end_date")
        or (flood_res or {}).get("end_date")
        or _env_end
        or _rf_end
        or "N/A"
    )
    from datetime import timezone as _tz, timedelta as _td
    _eat_now = datetime.now(_tz.utc) + _td(hours=3)
    generated_at = _eat_now.strftime("%Y-%m-%d %H:%M EAT")



    md_parts = [

        "# TerraLens AI — Geospatial Multi-Hazard Intelligence Briefing" + NL,

        f"- **Generated:** {generated_at}" + NL,

        f"- **Assessment Window:** {window_start} to {window_end}" + NL,

        f"- **Counties Assessed:** {max(len(d_rows), len(f_rows), len(ai_rows))}" + NL,

        f"- **Sub-Counties Assessed:** {sub_count}" + NL + NL,

    ]



    if d_rows:

        md_parts.append("## 1. County-Level Drought Risk Assessment" + NL + NL)

        md_parts.append(_md_table(d_rows) + NL)



    if f_rows:

        md_parts.append("## 2. County-Level Flood Risk Assessment" + NL + NL)

        md_parts.append(_md_table(f_rows) + NL)



    if sd_rows:

        md_parts.append("## 3. Sub-County Drought Breakdown" + NL + NL)

        md_parts.append(_md_table(sd_rows) + NL)



    if sf_rows:

        md_parts.append("## 4. Sub-County Flood Breakdown" + NL + NL)

        md_parts.append(_md_table(sf_rows) + NL)



    if isinstance(ai_rows, list) and ai_rows:

        md_parts.append("## 5. Contrasting Counties Rainfall Comparison" + NL + NL)

        md_parts.append(_md_table(ai_rows) + NL)



    from app_pages.sector_intelligence import build_agricultural_rows, build_urban_rows

    ag_rows = build_agricultural_rows()

    urb_rows = build_urban_rows()



    if ag_rows:

        st.markdown("### 5. Agricultural & Crop-Stress Advisories")

        st.dataframe(ag_rows, hide_index=True)

        md_parts.append("## 5. Agricultural & Crop-Stress Advisories" + NL + NL)

        md_parts.append(_md_table(ag_rows) + NL)



    if urb_rows:

        st.markdown("### 6. Urban Flood & Thermal Exposure Advisories")

        st.dataframe(urb_rows, hide_index=True)

        md_parts.append("## 6. Urban Flood & Thermal Exposure Advisories" + NL + NL)

        md_parts.append(_md_table(urb_rows) + NL)



    md_report = "".join(md_parts)



    csv_buf = io.StringIO()

    writer = csv.writer(csv_buf)

    writer.writerow(

        [

            "Level",

            "Parent_County",

            "Area_Name",

            "Drought_Score",

            "Drought_Severity",

            "Flood_Score",

            "Flood_Severity",

            "Rainfall_mm",

            "NDVI",

            "LST_C",

            "SAR_Water_Pct",

            "Primary_Driver",

        ]

    )



    c_d_map = {str(r["County"]).lower(): r for r in d_rows if r.get("County")}

    c_f_map = {str(r["County"]).lower(): r for r in f_rows if r.get("County")}

    for cname in sorted(set(c_d_map.keys()) | set(c_f_map.keys())):

        dr = c_d_map.get(cname, {})

        fr = c_f_map.get(cname, {})

        writer.writerow(

            [

                "County (ADM1)",

                "Kenya",

                dr.get("County") or fr.get("County"),

                dr.get("Drought Score", ""),

                dr.get("Severity", ""),

                fr.get("Flood Score", ""),

                fr.get("Severity", ""),

                dr.get("Rainfall (mm)") if dr.get("Rainfall (mm)") is not None else fr.get("Rainfall (mm)", ""),

                dr.get("NDVI", ""),

                dr.get("LST (°C)", ""),

                fr.get("SAR Water (%)", ""),

                dr.get("Primary Driver") or fr.get("Primary Driver") or "",

            ]

        )



    s_d_map = {str(r["Sub-County"]).lower(): r for r in sd_rows if r.get("Sub-County")}

    s_f_map = {str(r["Sub-County"]).lower(): r for r in sf_rows if r.get("Sub-County")}

    for sname in sorted(set(s_d_map.keys()) | set(s_f_map.keys())):

        sdr = s_d_map.get(sname, {})

        sfr = s_f_map.get(sname, {})

        writer.writerow(

            [

                "Sub-County (ADM2)",

                sdr.get("Parent County") or sfr.get("Parent County") or "",

                sdr.get("Sub-County") or sfr.get("Sub-County"),

                sdr.get("Drought Score", ""),

                sdr.get("Severity", ""),

                sfr.get("Flood Score", ""),

                sfr.get("Severity", ""),

                sdr.get("Rainfall (mm)") if sdr.get("Rainfall (mm)") is not None else sfr.get("Rainfall (mm)", ""),

                sdr.get("NDVI", ""),

                sdr.get("LST (°C)", ""),

                sfr.get("SAR Water (%)", ""),

                sdr.get("Primary Driver") or sfr.get("Primary Driver") or "",

            ]

        )



    md_parts.extend(
        [
            "## Data Provenance, Coverage & Limitations" + NL + NL,
            "- **Primary Satellite Sources:** CHIRPS v3 Daily (`UCSB-CHC/CHIRPS/V3/DAILY_SAT`, ~5566 m), Sentinel-2 SR (`COPERNICUS/S2_SR_HARMONIZED`, 100 m reducer scale), Landsat 8/9 Collection 2 (`LANDSAT/LC08/C02/T1_L2`, `LANDSAT/LC09/C02/T1_L2`, 100 m reducer scale), Sentinel-1 SAR IW VV (30 m), SRTM DEM (90 m), and JRC Global Surface Water (>=50% permanent water mask)." + NL,
            "- **Coverage & Missing Data:** Observation counts and CHIRPS coverage ratios are reported per assessment window; missing or cloud-filtered observations are excluded rather than zero-padded." + NL,
            (
                lambda r: (
                    f"- **Active Rainfall Snapshot:** Area={active_study_area}; "
                    f"Avg={f'{float(r["average_rainfall_mm"]):.2f} mm' if r.get('average_rainfall_mm') is not None else 'N/A'}; "
                    f"Obs={r.get('image_count') if r.get('image_count') is not None else 'N/A'}; "
                    f"Coverage={(r.get('coverage_percentage') if r.get('coverage_percentage') is not None else r.get('valid_coverage_percentage')) if (r.get('coverage_percentage') is not None or r.get('valid_coverage_percentage') is not None) else 'N/A'}; "
                    f"MissingMonths={r.get('missing_month_count') if r.get('missing_month_count') is not None else 'N/A'}."
                    + NL
                    if isinstance(r, dict)
                    else ""
                )
            )(rainfall_res),
            "- **Key Limitations:** Satellite Land Surface Temperature measures surface skin temperature rather than near-surface air temperature; standardized rainfall anomaly (SPI z-score) requires sufficient historical baseline years; SAR flood screening requires validation against flood extents, ground truth, or river gauges." + NL + NL,
        ]
    )

    full_json_payload = {

        "generated_at": generated_at,

        "assessment_window": {"start_date": window_start, "end_date": window_end},

        "county_drought": drought_res,

        "county_flood": flood_res,

        "subcounty_drought": sub_drought_res,

        "subcounty_flood": sub_flood_res,

        "contrasting_rainfall": ai_rows,

        "study_area": active_study_area,

        "rainfall": rainfall_res,

        "environmental": env_res,

    }



    st.divider()

    st.markdown("### Export Intelligence Briefing")

    b1, b2, b3, b4 = st.columns(4)

    with b1:

        st.download_button(

            label="Download Markdown Briefing (.md)",

            data=md_report.encode("utf-8"),

            file_name=f"TerraLens_AI_Briefing_{window_start}_to_{window_end}.md",

            mime="text/markdown",

            type="primary",

            key="dl_reports_md_btn",

        )

    with b2:

        st.download_button(

            label="Download Combined Hazard CSV (.csv)",

            data=csv_buf.getvalue().encode("utf-8"),

            file_name=f"TerraLens_AI_MultiHazard_{window_start}_to_{window_end}.csv",

            mime="text/csv",

            key="dl_reports_csv_btn",

        )

    with b3:

        st.download_button(

            label="Download Full Session JSON (.json)",

            data=json.dumps(full_json_payload, indent=2, default=str).encode("utf-8"),

            file_name=f"TerraLens_AI_FullPayload_{window_start}_to_{window_end}.json",

            mime="application/json",

            key="dl_reports_json_btn",

        )

    with b4:

        st.download_button(

            label="Download Styled Report (HTML / PDF)",

            data=_build_printable_html(md_report).encode("utf-8"),

            file_name=f"TerraLens_AI_ExecutiveBriefing_{window_start}_to_{window_end}.html",

            mime="text/html",

            key="dl_reports_html_btn",

        )



    with st.expander("Preview Formatted Markdown Briefing", expanded=False):

        st.markdown(md_report)



    with st.expander("Preview Styled HTML Executive Briefing (Print to PDF)", expanded=True):

        import streamlit.components.v1 as _components

        _components.html(_build_printable_html(md_report), height=640, scrolling=True)



