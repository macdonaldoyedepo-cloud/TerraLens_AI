"""Agricultural and Urban sector intelligence renderers for TerraLens AI."""



from __future__ import annotations



import streamlit as st





def _classify_crop_stress(drought_score: float | None, ndvi: float | None, rain_mm: float | None) -> tuple[str, str]:

    sc = float(drought_score) if drought_score is not None else 0.0

    nv = float(ndvi) if ndvi is not None else 0.5

    if sc >= 50 or nv < 0.25:

        return (

            "Severe Crop Stress",

            "Prioritize drought-tolerant varieties, moisture conservation (mulching/ridging), and targeted irrigation.",

        )

    if sc >= 25 or nv < 0.40 or (rain_mm is not None and float(rain_mm) < 40.0):

        return (

            "Moderate Moisture Stress",

            "Monitor soil moisture and canopy vigor closely; stagger planting and optimize water allocation.",

        )

    return (

        "Favorable / Low Stress",

        "Vegetation vigor and moisture conditions support normal field operations and routine scouting.",

    )





def _classify_urban_exposure(flood_score: float | None, sar_pct: float | None, lst_c: float | None) -> tuple[str, str]:

    fsc = float(flood_score) if flood_score is not None else 0.0

    sar = float(sar_pct) if sar_pct is not None else 0.0

    temp = float(lst_c) if lst_c is not None else 0.0

    if fsc >= 50 or sar >= 8.0:

        return (

            "High Runoff & Surface Water Risk",

            "Clear storm drains and culverts, protect low-lying settlements/transport corridors, and issue flood alerts.",

        )

    if temp >= 36.0 or fsc >= 25:

        return (

            "Elevated Heat / Drainage Watch",

            "Track urban heat pockets and impervious runoff bottlenecks; expand shade/permeable surfaces.",

        )

    return (

        "Baseline Urban Conditions",

        "Maintain routine drainage clearance and urban microclimate monitoring.",

    )





def build_agricultural_rows() -> list[dict]:

    drought_res = st.session_state.get("drought_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")

    ai_rows = st.session_state.get("rain_contrast_comparison_rows") or []



    rain_lookup: dict[str, float] = {}

    if isinstance(ai_rows, list):

        for r in ai_rows:

            cname = str(r.get("County") or "").strip().lower()

            if cname and r.get("Accumulated Rainfall (mm)") is not None:

                rain_lookup[cname] = float(r["Accumulated Rainfall (mm)"])



    rows: list[dict] = []

    if isinstance(drought_res, dict):

        for item in drought_res.get("county_results") or []:

            obs = item.get("current_observations") or {}

            anom = item.get("anomalies") or {}

            cname = str(item.get("county") or "Unknown")

            d_sc = item.get("drought_score")

            ndvi_val = obs.get("ndvi")

            rain_val = obs.get("rainfall_mm") if obs.get("rainfall_mm") is not None else rain_lookup.get(cname.lower())

            stress_label, advisory = _classify_crop_stress(d_sc, ndvi_val, rain_val)

            rows.append(

                {

                    "Scale": "County (ADM1)",

                    "Area": cname,

                    "Drought Score": d_sc,

                    "NDVI": ndvi_val,

                    "NDVI Anomaly": anom.get("ndvi_anomaly"),

                    "Rainfall (mm)": rain_val,

                    "LST (°C)": obs.get("lst_celsius"),

                    "Crop Stress Status": stress_label,

                    "Recommended Action": advisory,

                }

            )



    if isinstance(sub_drought_res, dict):

        parent = sub_drought_res.get("county", "County")

        for item in sub_drought_res.get("subcounty_results") or []:

            obs = item.get("current_observations") or {}

            sc_name = str(item.get("sub_county") or "Unknown")

            d_sc = item.get("drought_score")

            ndvi_val = obs.get("ndvi")

            rain_val = obs.get("rainfall_mm")

            stress_label, advisory = _classify_crop_stress(d_sc, ndvi_val, rain_val)

            rows.append(

                {

                    "Scale": f"Sub-County ({parent})",

                    "Area": sc_name,

                    "Drought Score": d_sc,

                    "NDVI": ndvi_val,

                    "NDVI Anomaly": "N/A",

                    "Rainfall (mm)": rain_val,

                    "LST (°C)": obs.get("lst_celsius"),

                    "Crop Stress Status": stress_label,

                    "Recommended Action": advisory,

                }

            )

    return rows





def build_urban_rows() -> list[dict]:

    flood_res = st.session_state.get("flood_results")

    sub_flood_res = st.session_state.get("subcounty_flood_results")

    drought_res = st.session_state.get("drought_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")



    lst_lookup: dict[str, float] = {}

    if isinstance(drought_res, dict):

        for item in drought_res.get("county_results") or []:

            cname = str(item.get("county") or "").strip().lower()

            lst_v = (item.get("current_observations") or {}).get("lst_celsius")

            if cname and isinstance(lst_v, (int, float)):

                lst_lookup[cname] = float(lst_v)

    if isinstance(sub_drought_res, dict):

        for item in sub_drought_res.get("subcounty_results") or []:

            sname = str(item.get("sub_county") or "").strip().lower()

            lst_v = (item.get("current_observations") or {}).get("lst_celsius")

            if sname and isinstance(lst_v, (int, float)):

                lst_lookup[sname] = float(lst_v)



    rows: list[dict] = []

    if isinstance(flood_res, dict):

        for item in flood_res.get("county_results") or []:

            ind = item.get("indicators") or {}

            cname = str(item.get("county") or "Unknown")

            f_sc = item.get("flood_score")

            sar_val = ind.get("sar_water_pct")

            lst_val = lst_lookup.get(cname.lower())

            exp_label, advisory = _classify_urban_exposure(f_sc, sar_val, lst_val)

            rows.append(

                {

                    "Scale": "County (ADM1)",

                    "Area": cname,

                    "Flood Score": f_sc,

                    "SAR Water (%)": sar_val,

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),

                    "LST (°C)": lst_val if lst_val is not None else "N/A",

                    "Urban Exposure": exp_label,

                    "Recommended Action": advisory,

                }

            )



    if isinstance(sub_flood_res, dict):

        parent = sub_flood_res.get("county", "County")

        for item in sub_flood_res.get("subcounty_results") or []:

            ind = item.get("indicators") or {}

            sc_name = str(item.get("sub_county") or "Unknown")

            f_sc = item.get("flood_score")

            sar_val = ind.get("sar_water_pct")

            lst_val = lst_lookup.get(sc_name.lower())

            exp_label, advisory = _classify_urban_exposure(f_sc, sar_val, lst_val)

            rows.append(

                {

                    "Scale": f"Sub-County ({parent})",

                    "Area": sc_name,

                    "Flood Score": f_sc,

                    "SAR Water (%)": sar_val,

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),

                    "LST (°C)": lst_val if lst_val is not None else "N/A",

                    "Urban Exposure": exp_label,

                    "Recommended Action": advisory,

                }

            )

    return rows





def render_agricultural_intelligence() -> None:

    st.subheader("Agricultural Intelligence")

    st.caption(

        "Synthesize drought risk, NDVI vegetation vigor, rainfall, and land surface temperature "

        "into county and sub-county crop-stress advisories."

    )



    drought_res = st.session_state.get("drought_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")

    ai_rows = st.session_state.get("rain_contrast_comparison_rows") or []



    rain_lookup: dict[str, float] = {}

    if isinstance(ai_rows, list):

        for r in ai_rows:

            cname = str(r.get("County") or "").strip().lower()

            if cname and r.get("Accumulated Rainfall (mm)") is not None:

                rain_lookup[cname] = float(r["Accumulated Rainfall (mm)"])



    rows: list[dict] = []

    if isinstance(drought_res, dict):

        for item in drought_res.get("county_results") or []:

            obs = item.get("current_observations") or {}

            anom = item.get("anomalies") or {}

            cname = str(item.get("county") or "Unknown")

            d_sc = item.get("drought_score")

            ndvi_val = obs.get("ndvi")

            rain_val = obs.get("rainfall_mm")

            if rain_val is None:

                rain_val = rain_lookup.get(cname.lower())

            stress_label, advisory = _classify_crop_stress(d_sc, ndvi_val, rain_val)

            rows.append(

                {

                    "Scale": "County (ADM1)",

                    "Area": cname,

                    "Drought Score": d_sc,

                    "NDVI": ndvi_val,

                    "NDVI Anomaly": anom.get("ndvi_anomaly"),

                    "Rainfall (mm)": rain_val,

                    "LST (°C)": obs.get("lst_celsius"),

                    "Crop Stress Status": stress_label,

                    "Recommended Action": advisory,

                }

            )



    if isinstance(sub_drought_res, dict):

        parent = sub_drought_res.get("county", "County")

        for item in sub_drought_res.get("subcounty_results") or []:

            obs = item.get("current_observations") or {}

            sc_name = str(item.get("sub_county") or "Unknown")

            d_sc = item.get("drought_score")

            ndvi_val = obs.get("ndvi")

            rain_val = obs.get("rainfall_mm")

            stress_label, advisory = _classify_crop_stress(d_sc, ndvi_val, rain_val)

            rows.append(

                {

                    "Scale": f"Sub-County ({parent})",

                    "Area": sc_name,

                    "Drought Score": d_sc,

                    "NDVI": ndvi_val,

                    "NDVI Anomaly": "N/A",

                    "Rainfall (mm)": rain_val,

                    "LST (°C)": obs.get("lst_celsius"),

                    "Crop Stress Status": stress_label,

                    "Recommended Action": advisory,

                }

            )



    if not rows:

        st.info(

            "No drought or vegetation synthesis data in session state yet. "

            "Run County Drought & Flood Synthesis or Sub-County Drill-Down in AI Analysis Centre first."

        )

        return



    severe_cnt = sum(1 for r in rows if str(r.get("Crop Stress Status", "")).startswith("Severe"))

    mod_cnt = sum(1 for r in rows if str(r.get("Crop Stress Status", "")).startswith("Moderate"))

    ndvi_vals = [float(r["NDVI"]) for r in rows if isinstance(r.get("NDVI"), (int, float))]



    m1, m2, m3 = st.columns(3)

    m1.metric("Assessed Areas", str(len(rows)))

    m2.metric("Mean NDVI", f"{sum(ndvi_vals) / len(ndvi_vals):.3f}" if ndvi_vals else "N/A")

    m3.metric("Stressed Areas (Mod/Severe)", f"{mod_cnt + severe_cnt} ({severe_cnt} Severe)")



    st.divider()

    st.markdown("### Agricultural & Vegetation Stress Matrix")

    st.dataframe(rows, hide_index=True)



    st.markdown("### Priority Field Advisories")

    for r in rows:

        if r["Crop Stress Status"] != "Favorable / Low Stress":

            st.warning(

                f"**{r['Area']} ({r['Scale']}) - {r['Crop Stress Status']}:** {r['Recommended Action']}"

            )

    if mod_cnt + severe_cnt == 0:

        st.success("All assessed areas currently show Favorable / Low Stress vegetation indicators.")





def render_urban_intelligence() -> None:

    st.subheader("Urban Intelligence")

    st.caption(

        "Evaluate flood exposure, surface water extent (SAR), terrain slope/elevation, "

        "and land surface temperature (LST) across assessed counties and sub-counties."

    )



    flood_res = st.session_state.get("flood_results")

    sub_flood_res = st.session_state.get("subcounty_flood_results")

    drought_res = st.session_state.get("drought_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")



    lst_lookup: dict[str, float] = {}

    if isinstance(drought_res, dict):

        for item in drought_res.get("county_results") or []:

            cname = str(item.get("county") or "").strip().lower()

            lst_v = (item.get("current_observations") or {}).get("lst_celsius")

            if cname and isinstance(lst_v, (int, float)):

                lst_lookup[cname] = float(lst_v)

    if isinstance(sub_drought_res, dict):

        for item in sub_drought_res.get("subcounty_results") or []:

            sname = str(item.get("sub_county") or "").strip().lower()

            lst_v = (item.get("current_observations") or {}).get("lst_celsius")

            if sname and isinstance(lst_v, (int, float)):

                lst_lookup[sname] = float(lst_v)



    rows: list[dict] = []

    if isinstance(flood_res, dict):

        for item in flood_res.get("county_results") or []:

            ind = item.get("indicators") or {}

            cname = str(item.get("county") or "Unknown")

            f_sc = item.get("flood_score")

            sar_val = ind.get("sar_water_pct")

            lst_val = lst_lookup.get(cname.lower())

            exp_label, advisory = _classify_urban_exposure(f_sc, sar_val, lst_val)

            rows.append(

                {

                    "Scale": "County (ADM1)",

                    "Area": cname,

                    "Flood Score": f_sc,

                    "SAR Water (%)": sar_val,

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),

                    "LST (°C)": lst_val if lst_val is not None else "N/A",

                    "Urban Exposure": exp_label,

                    "Recommended Action": advisory,

                }

            )



    if isinstance(sub_flood_res, dict):

        parent = sub_flood_res.get("county", "County")

        for item in sub_flood_res.get("subcounty_results") or []:

            ind = item.get("indicators") or {}

            sc_name = str(item.get("sub_county") or "Unknown")

            f_sc = item.get("flood_score")

            sar_val = ind.get("sar_water_pct")

            lst_val = lst_lookup.get(sc_name.lower())

            exp_label, advisory = _classify_urban_exposure(f_sc, sar_val, lst_val)

            rows.append(

                {

                    "Scale": f"Sub-County ({parent})",

                    "Area": sc_name,

                    "Flood Score": f_sc,

                    "SAR Water (%)": sar_val,

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),

                    "LST (°C)": lst_val if lst_val is not None else "N/A",

                    "Urban Exposure": exp_label,

                    "Recommended Action": advisory,

                }

            )



    if not rows:

        st.info(

            "No flood or urban exposure data in session state yet. "

            "Run County Drought & Flood Synthesis or Sub-County Drill-Down in AI Analysis Centre first."

        )

        return



    high_cnt = sum(1 for r in rows if str(r.get("Urban Exposure", "")).startswith("High"))

    watch_cnt = sum(1 for r in rows if str(r.get("Urban Exposure", "")).startswith("Elevated"))

    f_scores = [float(r["Flood Score"]) for r in rows if isinstance(r.get("Flood Score"), (int, float))]



    m1, m2, m3 = st.columns(3)

    m1.metric("Assessed Areas", str(len(rows)))

    m2.metric("Mean Flood Score", f"{sum(f_scores) / len(f_scores):.2f}" if f_scores else "N/A")

    m3.metric("Elevated / High Risk Areas", f"{high_cnt + watch_cnt} ({high_cnt} High)")



    st.divider()

    st.markdown("### Urban Flood, Surface Water & Thermal Matrix")

    st.dataframe(rows, hide_index=True)



    st.markdown("### Urban Resilience Advisories")

    for r in rows:

        if r["Urban Exposure"] != "Baseline Urban Conditions":

            st.warning(

                f"**{r['Area']} ({r['Scale']}) - {r['Urban Exposure']}:** {r['Recommended Action']}"

            )

    if high_cnt + watch_cnt == 0:

        st.success("All assessed areas currently fall within Baseline Urban Conditions.")

    with st.expander("Sector Screening Scope & Limitations", expanded=False):
        st.markdown(
            "- Agricultural and urban classifications summarize session-state drought, flood, NDVI, SAR, and LST screening outputs; missing layers are not zero-padded.\n"
            "- Satellite LST reflects land surface skin temperature rather than near-surface air temperature; site-level engineering or agronomic checks are required before intervention."
        )

