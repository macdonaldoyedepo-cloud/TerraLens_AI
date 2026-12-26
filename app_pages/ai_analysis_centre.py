"""AI Analysis Centre renderer for TerraLens AI."""



from __future__ import annotations



import copy

from datetime import date

import streamlit as st



ALL_KENYA_COUNTIES = [

    "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo-Marakwet", "Embu",

    "Garissa", "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho",

    "Kiambu", "Kilifi", "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale",

    "Laikipia", "Lamu", "Machakos", "Makueni", "Mandera", "Marsabit",

    "Meru", "Migori", "Mombasa", "Murang'a", "Nairobi", "Nakuru", "Nandi",

    "Narok", "Nyamira", "Nyandarua", "Nyeri", "Samburu", "Siaya",

    "Taita-Taveta", "Tana River", "Tharaka-Nithi", "Trans Nzoia",

    "Turkana", "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",

]





@st.cache_data(ttl=3600, show_spinner=False)


def _show_chirps_clamping_banner(*payloads):
    """Show an info banner when any hazard result payload was clamped to CHIRPS v3 availability."""
    clamped = set()
    for pl in payloads:
        if not isinstance(pl, dict):
            continue
        if pl.get("chirps_clamped_to"):
            clamped.add(str(pl["chirps_clamped_to"]))
        for key in ("county_results", "subcounty_results"):
            rows = pl.get(key)
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and row.get("chirps_clamped_to"):
                        clamped.add(str(row["chirps_clamped_to"]))
    if clamped:
        dates_str = ", ".join(sorted(clamped))
        st.info(
            f"Requested end date exceeded CHIRPS v3 availability; rainfall-based end date "
            f"was automatically clamped to {dates_str}."
        )

def _cached_subcounty_names(county: str) -> list[str]:

    from gee_engine import get_kenya_subcounty_names

    return get_kenya_subcounty_names(county)





@st.cache_data(ttl=3600, show_spinner=False)

def _cached_county_geojson() -> dict | None:

    from gee_engine import get_kenya_admin_areas_geojson

    return get_kenya_admin_areas_geojson(max_error=1000)





@st.cache_data(ttl=3600, show_spinner=False)

def _cached_subcounty_geojson(county: str) -> dict | None:

    from gee_engine import get_kenya_subcounty_geojson

    return get_kenya_subcounty_geojson(county, max_error=1000)





def _score_color(score: float | None) -> str:

    if score is None:

        return "#9e9e9e"

    if score >= 60:

        return "#d73027"

    if score >= 40:

        return "#fc8d59"

    if score >= 20:

        return "#fee08b"

    return "#66bd63"





def _render_multi_hazard_map(

    drought_res: dict | None,

    flood_res: dict | None,

    sub_drought_res: dict | None,

    sub_flood_res: dict | None,

    drill_county: str,

) -> None:

    import folium

    from streamlit_folium import st_folium



    st.markdown("### Interactive Multi-Hazard Map Inspector")

    st.caption(

        "Switch between Satellite Imagery, Street Map, and Light Canvas basemaps, "

        "inspect drought/flood risk overlays, and review area-level satellite drivers."

    )



    available_layers = []

    _show_chirps_clamping_banner(drought_res, flood_res)

    if isinstance(drought_res, dict) and drought_res.get("county_results"):

        available_layers.append("County Drought Score")

    if isinstance(flood_res, dict) and flood_res.get("county_results"):

        available_layers.append("County Flood Score")

    if (isinstance(sub_drought_res, dict) and sub_drought_res.get("subcounty_results")) or (

        isinstance(sub_flood_res, dict) and sub_flood_res.get("subcounty_results")

    ):

        available_layers.append(f"Sub-County Drill-Down ({drill_county})")



    if not available_layers:

        st.info(

            "Run County Drought & Flood Synthesis or Sub-County Drill-Down above "

            "to render risk scores on the interactive map."

        )

        return



    col_l1, col_l2 = st.columns([2, 1])

    with col_l1:

        chosen_layer = st.selectbox(

            "Map risk overlay",

            options=available_layers,

            key="ai_map_risk_overlay_select",

        )

    with col_l2:

        basemap_choice = st.selectbox(

            "Basemap layer",

            options=["Satellite Imagery", "OpenStreetMap", "Topo Map"],

            index=0,

            key="ai_map_basemap_select",

        )



    is_subcounty = chosen_layer.startswith("Sub-County Drill-Down")

    is_flood = "Flood" in chosen_layer

    lookup: dict[str, dict[str, object]] = {}

    summary_cards: list[dict[str, object]] = []



    if is_subcounty:

        raw_gj = _cached_subcounty_geojson(drill_county)

        center_lat, center_lon, zoom_start = -0.0917, 34.7680, 10

        d_map: dict[str, dict] = {}

        f_map: dict[str, dict] = {}

        if isinstance(sub_drought_res, dict):

            for item in sub_drought_res.get("subcounty_results") or []:

                sc_name = str(item.get("sub_county") or "").strip()

                if sc_name:

                    d_map[sc_name.lower()] = item

                    obs = item.get("current_observations") or {}

                    lookup.setdefault(sc_name.lower(), {})["drought_score"] = item.get("drought_score")

                    lookup[sc_name.lower()]["drought_severity"] = item.get("severity")

                    lookup[sc_name.lower()]["rainfall_mm"] = obs.get("rainfall_mm")

        if isinstance(sub_flood_res, dict):

            for item in sub_flood_res.get("subcounty_results") or []:

                sc_name = str(item.get("sub_county") or "").strip()

                if sc_name:

                    f_map[sc_name.lower()] = item

                    ind = item.get("indicators") or {}

                    lookup.setdefault(sc_name.lower(), {})["flood_score"] = item.get("flood_score")

                    lookup[sc_name.lower()]["flood_severity"] = item.get("severity")

                    lookup[sc_name.lower()]["rainfall_mm"] = (

                        lookup[sc_name.lower()].get("rainfall_mm") or ind.get("rainfall_mm")

                    )

        all_keys = sorted(set(d_map.keys()) | set(f_map.keys()))

        for k in all_keys:

            d_it = d_map.get(k, {})

            f_it = f_map.get(k, {})

            d_obs = d_it.get("current_observations") or {}

            f_ind = f_it.get("indicators") or {}

            summary_cards.append(

                {

                    "Area": d_it.get("sub_county") or f_it.get("sub_county") or k.title(),

                    "Drought Score": d_it.get("drought_score"),

                    "Flood Score": f_it.get("flood_score"),

                    "Rainfall (mm)": d_obs.get("rainfall_mm") if d_obs.get("rainfall_mm") is not None else f_ind.get("rainfall_mm"),

                    "NDVI": d_obs.get("ndvi"),

                    "LST (°C)": d_obs.get("lst_celsius"),
                    "Missing": ", ".join(item.get("missing_indicators") or []) or "None",

                    "SAR Water (%)": f_ind.get("sar_water_pct"),

                    "Primary Driver": d_it.get("primary_driver") or f_it.get("primary_driver") or "N/A",

                }

            )

    else:

        raw_gj = _cached_county_geojson()

        center_lat, center_lon, zoom_start = 0.35, 37.8, 6

        d_map = {}

        f_map = {}

        if isinstance(drought_res, dict):

            for item in drought_res.get("county_results") or []:

                c_name = str(item.get("county") or "").strip()

                if c_name:

                    d_map[c_name.lower()] = item

                    obs = item.get("current_observations") or {}

                    lookup.setdefault(c_name.lower(), {})["drought_score"] = item.get("drought_score")

                    lookup[c_name.lower()]["drought_severity"] = item.get("severity")

                    lookup[c_name.lower()]["rainfall_mm"] = obs.get("rainfall_mm")

        if isinstance(flood_res, dict):

            for item in flood_res.get("county_results") or []:

                c_name = str(item.get("county") or "").strip()

                if c_name:

                    f_map[c_name.lower()] = item

                    ind = item.get("indicators") or {}

                    lookup.setdefault(c_name.lower(), {})["flood_score"] = item.get("flood_score")

                    lookup[c_name.lower()]["flood_severity"] = item.get("severity")

                    lookup[c_name.lower()]["rainfall_mm"] = (

                        lookup[c_name.lower()].get("rainfall_mm") or ind.get("rainfall_mm")

                    )

        all_keys = sorted(set(d_map.keys()) | set(f_map.keys()))

        for k in all_keys:

            d_it = d_map.get(k, {})

            f_it = f_map.get(k, {})

            d_obs = d_it.get("current_observations") or {}

            f_ind = f_it.get("indicators") or {}

            summary_cards.append(

                {

                    "Area": d_it.get("county") or f_it.get("county") or k.title(),

                    "Drought Score": d_it.get("drought_score"),

                    "Flood Score": f_it.get("flood_score"),

                    "Rainfall (mm)": d_obs.get("rainfall_mm") if d_obs.get("rainfall_mm") is not None else f_ind.get("rainfall_mm"),

                    "NDVI": d_obs.get("ndvi"),

                    "LST (°C)": d_obs.get("lst_celsius"),

                    "SAR Water (%)": f_ind.get("sar_water_pct"),

                    "Primary Driver": d_it.get("primary_driver") or f_it.get("primary_driver") or "N/A",

                }

            )



    if not isinstance(raw_gj, dict) or not raw_gj.get("features"):

        st.warning("Boundary GeoJSON was not available for this selection.")

        return



    gj = copy.deepcopy(raw_gj)

    matched_count = 0

    def _norm_area(val: object) -> str:

        s = str(val or "").strip().lower()

        if s.endswith(" county"):

            s = s[: -len(" county")].strip()

        return s



    norm_lookup: dict[str, dict[str, object]] = {

        _norm_area(k): v for k, v in lookup.items() if _norm_area(k)

    }



    for feat in gj.get("features", []):

        props = feat.setdefault("properties", {})

        area_label = (

            props.get("GAUL2_NAME")

            or props.get("GAUL1_NAME")

            or props.get("shapeName")

            or props.get("ADM2_NAME")

            or props.get("ADM1_NAME")

            or props.get("name")

            or props.get("county")

            or "Area"

        )

        key_name = _norm_area(area_label)

        metrics = norm_lookup.get(key_name, {})



        d_sc = metrics.get("drought_score")

        f_sc = metrics.get("flood_score")

        rain_val = metrics.get("rainfall_mm")



        active_score = f_sc if is_flood else d_sc

        if active_score is not None:

            matched_count += 1

        active_sev = (

            metrics.get("flood_severity") if is_flood else metrics.get("drought_severity")

        ) or ("Scored" if active_score is not None else "Not in current run")



        props["_area_label"] = str(area_label)

        props["_score_text"] = f"{float(active_score):.2f}" if active_score is not None else "N/A"

        props["_severity_text"] = str(active_sev)

        props["_rain_text"] = f"{float(rain_val):.1f} mm" if rain_val is not None else "N/A"

        props["_fill_color"] = _score_color(

            float(active_score) if active_score is not None else None

        )



    m = folium.Map(

        location=[center_lat, center_lon],

        zoom_start=zoom_start,

        tiles=None,

    )



    folium.TileLayer(

        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",

        attr="Esri WorldImagery",

        name="Satellite Imagery",

        overlay=False,

        control=True,

        show=(basemap_choice == "Satellite Imagery"),

    ).add_to(m)



    folium.TileLayer(

        tiles="OpenStreetMap",

        name="OpenStreetMap",

        overlay=False,

        control=True,

        show=(basemap_choice == "OpenStreetMap"),

    ).add_to(m)






    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Esri WorldTopoMap",
        name="Topo Map",
        overlay=False,
        control=True,
        show=(basemap_choice == "Topo Map"),
    ).add_to(m)

    folium.GeoJson(

        gj,

        name=chosen_layer,

        style_function=lambda feature: {

            "fillColor": feature["properties"].get("_fill_color", "#9e9e9e"),

            "color": "#ffffff" if basemap_choice == "Satellite Imagery" else "#1f2937",

            "weight": 1.6 if feature["properties"].get("_score_text") != "N/A" else 0.8,

            "fillOpacity": 0.68 if feature["properties"].get("_score_text") != "N/A" else 0.18,

        },

        highlight_function=lambda feature: {

            "weight": 2.8,

            "color": "#00ffff",

            "fillOpacity": 0.85,

        },

        tooltip=folium.GeoJsonTooltip(

            fields=["_area_label", "_score_text", "_severity_text", "_rain_text"],

            aliases=["Area:", "Risk Score:", "Severity:", "Rainfall:"],

            localize=False,

            sticky=True,

        ),

        popup=folium.GeoJsonPopup(

            fields=["_area_label", "_score_text", "_severity_text", "_rain_text"],

            aliases=["Area", "Risk Score", "Severity", "Rainfall"],

            localize=False,

        ),

    ).add_to(m)



    folium.LayerControl(collapsed=False).add_to(m)



    st_folium(

        m,

        width=950,

        height=480,

        returned_objects=[],

        key=f"ai_multi_hazard_map_{chosen_layer}_{basemap_choice}",

    )



    st.caption(

        f"Matched {matched_count} scored boundary polygon(s) in current overlay | "

        "Legend: Green (< 20 Low) | Yellow (20?39 Moderate) | "

        "Orange (40?59 High) | Red (>= 60 Severe) | Grey (Unscored)"

    )



    if summary_cards:

        st.markdown("#### Assessed Area Drivers & Satellite Indicators")

        st.dataframe(summary_cards, hide_index=True)





def render_ai_analysis_centre() -> None:

    st.subheader("AI Analysis Centre")

    st.caption(

        "Synthesize contrasting rainfall, county & sub-county drought/flood risk, "

        "and environmental indicators across Kenya."

    )



    ai_rows = st.session_state.get("rain_contrast_comparison_rows") or []

    rf_res = st.session_state.get("county_rainfall_results")
    # TERRALENS_RF_MISSING_GUARD_V2
    if isinstance(rf_res, dict) and int(rf_res.get("missing_county_count") or 0) > 0:
        st.caption(f"Rainfall batch note: {int(rf_res.get('missing_county_count'))} county/counties missing data.")

    drought_res = st.session_state.get("drought_results")

    flood_res = st.session_state.get("flood_results")

    sub_drought_res = st.session_state.get("subcounty_drought_results")

    sub_flood_res = st.session_state.get("subcounty_flood_results")

    env_res = st.session_state.get("environmental_results")



    compared_counties = [

        r["County"] for r in ai_rows if isinstance(r, dict) and r.get("County")

    ]



    if isinstance(ai_rows, list) and len(ai_rows) >= 2:

        st.markdown("### 1. Contrasting Counties Rainfall Synthesis")

        st.dataframe(ai_rows, hide_index=True)



        valid_ai = [r for r in ai_rows if r.get("Accumulated Rainfall (mm)") is not None]

        if len(valid_ai) >= 2:

            sorted_ai = sorted(valid_ai, key=lambda x: x["Accumulated Rainfall (mm)"])

            driest, wettest = sorted_ai[0], sorted_ai[-1]

            spread = round(

                float(wettest["Accumulated Rainfall (mm)"])

                - float(driest["Accumulated Rainfall (mm)"]),

                2,

            )

            c1, c2, c3 = st.columns(3)

            c1.metric(

                "Wettest compared county",

                wettest["County"],

                f"{wettest['Accumulated Rainfall (mm)']} mm",

            )

            c2.metric(

                "Driest compared county",

                driest["County"],

                f"{driest['Accumulated Rainfall (mm)']} mm",

            )

            c3.metric("Rainfall contrast spread", f"{spread} mm")

    else:

        st.info(

            "No contrasting county comparison rows found yet. Run Contrasting Counties "

            "Rainfall Comparison in Rainfall Intelligence first."

        )



    st.divider()

    st.markdown("### 2. County-Level Multi-Hazard Synthesis (Drought & Flood)")

    st.caption(

        "Default dates align with the latest complete CHIRPS v3 station-blended window "

        "(October 2026) so rainfall, drought, and flood scores compute cleanly."

    )



    col_d1, col_d2 = st.columns(2)

    with col_d1:

        hz_start = st.date_input(

            "Assessment start date",

            value=date(2026, 10, 1),

            key="ai_chirps_hz_start",

        )

    with col_d2:

        hz_end = st.date_input(

            "Assessment end date",

            value=date(2026, 10, 31),

            key="ai_chirps_hz_end",

        )



    default_presets = compared_counties if compared_counties else ["Kisumu", "Turkana", "Nyeri"]



    selection_mode = st.radio(

        "County selection source",

        options=["Contrasting target counties", "Choose my own counties"],

        horizontal=True,

        key="ai_county_selection_mode",

    )



    if selection_mode == "Choose my own counties":

        target_counties = st.multiselect(

            "Select counties for drought & flood synthesis",

            options=ALL_KENYA_COUNTIES,

            default=[c for c in default_presets if c in ALL_KENYA_COUNTIES],

            key="ai_custom_counties_multiselect",

        )

    else:

        target_counties = default_presets



    if target_counties:

        st.caption(f"Selected counties ({len(target_counties)}): {', '.join(target_counties)}")

    else:

        st.warning("Select at least one county before running drought and flood synthesis.")



    if st.button(

        "Run County Drought & Flood Synthesis",

        type="primary",

        disabled=len(target_counties) == 0,

        key="run_ai_multi_hazard_btn",

    ):

        prog = st.progress(0.0, text="Running multi-county drought & flood engines...")

        try:

            from drought_engine import assess_multiple_counties_drought

            from flood_engine import assess_multiple_counties_flood



            prog.progress(0.25, text="Evaluating multi-county drought risk...")

            d_out = assess_multiple_counties_drought(

                counties=target_counties,

                start_date=hz_start.isoformat(),

                end_date=hz_end.isoformat(),

            )

            st.session_state["drought_results"] = d_out

            drought_res = d_out



            prog.progress(0.7, text="Evaluating multi-county flood risk...")

            f_out = assess_multiple_counties_flood(

                counties=target_counties,

                start_date=hz_start.isoformat(),

                end_date=hz_end.isoformat(),

            )

            if isinstance(f_out, dict) and not f_out.get("county") and len(target_counties) == 1:
                f_out = {**f_out, "county": target_counties[0]}
            st.session_state["flood_results"] = f_out

            flood_res = f_out

            prog.empty()

            st.success("County drought and flood synthesis completed.")

        except Exception as exc:

            prog.empty()

            st.error(f"Multi-hazard synthesis error: {exc}")



    if isinstance(drought_res, dict) and drought_res.get("county_results"):

        st.markdown("#### County Drought Risk Summary")

        d_scores = [

            float(x["drought_score"])

            for x in drought_res["county_results"]

            if isinstance(x, dict) and x.get("drought_score") is not None

        ]

        if d_scores:

            k1, k2 = st.columns(2)

            k1.metric("Mean County Drought Score", f"{sum(d_scores) / len(d_scores):.2f}")

            k2.metric("Counties Scored", f"{len(d_scores)} / {len(drought_res['county_results'])}")

        d_rows = []

        for item in drought_res["county_results"]:

            obs = item.get("current_observations") or {}

            anom = item.get("anomalies") or {}

            d_rows.append(

                {

                    "County": item.get("county"),

                    "Status": item.get("status"),

                    "Drought Score": item.get("drought_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": obs.get("rainfall_mm"),
                    "Rainfall SPI (z)": anom.get("rainfall_spi_z"),

                    "NDVI": obs.get("ndvi"),

                    "NDVI Anomaly": anom.get("ndvi_anomaly"),

                    "LST (°C)": obs.get("lst_celsius"),

                }

            )

        st.dataframe(d_rows, hide_index=True)

        with st.expander("Inspect raw county drought JSON", expanded=False):

            st.json(drought_res)
        first_county = next(
            (r for r in (drought_res.get("county_results") or []) if isinstance(r, dict)),
            {},
        )
        if first_county.get("data_transparency") or first_county.get("methodology_note"):
            with st.expander("Data transparency & scientific notes", expanded=False):
                if first_county.get("methodology_note"):
                    st.caption(first_county["methodology_note"])
                if first_county.get("data_transparency"):
                    st.json(first_county["data_transparency"])



    if isinstance(flood_res, dict) and flood_res.get("county_results"):

        st.markdown("#### County Flood Risk Summary")

        f_scores = [

            float(x["flood_score"])

            for x in flood_res["county_results"]

            if isinstance(x, dict) and x.get("flood_score") is not None

        ]

        if f_scores:

            fk1, fk2 = st.columns(2)

            fk1.metric("Mean County Flood Score", f"{sum(f_scores) / len(f_scores):.2f}")

            fk2.metric("Counties Scored", f"{len(f_scores)} / {len(flood_res['county_results'])}")

        f_rows = []

        for item in flood_res["county_results"]:

            ind = item.get("indicators") or {}

            f_rows.append(

                {

                    "County": item.get("county"),

                    "Status": item.get("status"),

                    "Flood Score": item.get("flood_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "SAR Water (%)": ind.get("sar_water_pct"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                    "Mean Slope (°)": ind.get("mean_slope_deg"),

                }

            )

        st.dataframe(f_rows, hide_index=True)

        with st.expander("Inspect raw county flood JSON", expanded=False):

            st.json(flood_res)



    st.divider()

    active_drill_county = (

        st.session_state.get("ai_subcounty_parent_county")

        or (sub_drought_res.get("county") if isinstance(sub_drought_res, dict) else None)

        or (sub_flood_res.get("county") if isinstance(sub_flood_res, dict) else None)

        or (env_res.get("study_area") if isinstance(env_res, dict) else None)

        or "Kisumu"

    )

    try:

        _render_multi_hazard_map(

            drought_res=drought_res,

            flood_res=flood_res,

            sub_drought_res=sub_drought_res,

            sub_flood_res=sub_flood_res,

            drill_county=str(active_drill_county),

        )

    except Exception as map_exc:

        st.error(f"Interactive map render error: {map_exc}")



    st.divider()

    st.markdown("### 3. Sub-County Spatial Drill-Down (ADM2 Level)")

    st.caption(

        "Select a county to load its official administrative sub-counties and compare "

        "localized drought and flood hazard indicators."

    )



    drill_county = st.selectbox(

        "Parent county for sub-county drill-down",

        options=ALL_KENYA_COUNTIES,

        index=ALL_KENYA_COUNTIES.index("Kisumu"),

        key="ai_subcounty_parent_county",

    )



    try:

        available_subs = _cached_subcounty_names(drill_county)

    except Exception as exc:

        available_subs = []

        st.warning(f"Could not load sub-counties for {drill_county}: {exc}")



    if available_subs:

        sub_scope = st.radio(

            "Sub-county selection mode",

            options=["Choose specific sub-counties", "All sub-counties in county"],

            horizontal=True,

            key="ai_subcounty_scope_mode",

        )

        if sub_scope == "Choose specific sub-counties":

            picked_subs = st.multiselect(

                f"Select sub-counties in {drill_county}",

                options=available_subs,

                default=available_subs[: min(3, len(available_subs))],

                key="ai_subcounty_multiselect",

            )

        else:

            picked_subs = available_subs



        st.caption(f"Target sub-counties ({len(picked_subs)}): {', '.join(picked_subs)}")



        if st.button(

            f"Run Sub-County Drill-Down for {drill_county}",

            type="primary",

            disabled=len(picked_subs) == 0,

            key="run_ai_subcounty_drilldown_btn",

        ):

            s_prog = st.progress(0.0, text=f"Running sub-county analysis for {drill_county}...")

            try:

                from drought_engine import assess_county_subcounties_drought

                from flood_engine import assess_area_flood



                s_prog.progress(0.25, text="Assessing sub-county drought risk...")

                sd_out = assess_county_subcounties_drought(

                    county=drill_county,

                    sub_counties=picked_subs,

                    start_date=hz_start.isoformat(),

                    end_date=hz_end.isoformat(),

                )

                st.session_state["subcounty_drought_results"] = sd_out

                sub_drought_res = sd_out



                sf_list = []

                for idx, sc in enumerate(picked_subs):

                    frac = 0.5 + (0.45 * ((idx + 1) / max(1, len(picked_subs))))

                    s_prog.progress(frac, text=f"Assessing sub-county flood risk: {sc}...")

                    sf_list.append(

                        assess_area_flood(

                            county=drill_county,

                            sub_county=sc,

                            start_date=hz_start.isoformat(),

                            end_date=hz_end.isoformat(),

                        )

                    )

                st.session_state["subcounty_flood_results"] = {

                    "county": drill_county,

                    "start_date": hz_start.isoformat(),

                    "end_date": hz_end.isoformat(),

                    "subcounty_results": sf_list,

                }

                sub_flood_res = st.session_state["subcounty_flood_results"]

                s_prog.empty()

                st.success(f"Sub-county drill-down completed for {drill_county}.")

            except Exception as exc:

                s_prog.empty()

                st.error(f"Sub-county drill-down error: {exc}")



    _show_chirps_clamping_banner(sub_drought_res, sub_flood_res)

    if isinstance(sub_drought_res, dict) and sub_drought_res.get("subcounty_results"):

        st.markdown("#### Sub-County Drought Breakdown")

        sd_rows = []

        for item in sub_drought_res["subcounty_results"]:

            obs = item.get("current_observations") or {}

            sd_rows.append(

                {

                    "Sub-County": item.get("sub_county"),

                    "Status": item.get("status"),

                    "Drought Score": item.get("drought_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": obs.get("rainfall_mm"),

                    "NDVI": obs.get("ndvi"),

                    "LST (°C)": obs.get("lst_celsius"),

                }

            )

        st.dataframe(sd_rows, hide_index=True)



    if isinstance(sub_flood_res, dict) and sub_flood_res.get("subcounty_results"):

        st.markdown("#### Sub-County Flood Breakdown")

        sf_rows = []

        for item in sub_flood_res["subcounty_results"]:

            ind = item.get("indicators") or {}

            sf_rows.append(

                {

                    "Sub-County": item.get("sub_county"),

                    "Status": item.get("status"),

                    "Flood Score": item.get("flood_score"),

                    "Severity": item.get("severity"),

                    "Rainfall (mm)": ind.get("rainfall_mm"),

                    "SAR Water (%)": ind.get("sar_water_pct"),

                    "Mean Elevation (m)": ind.get("mean_elevation_m"),

                }

            )

        st.dataframe(sf_rows, hide_index=True)



    st.divider()

    m1, m2, m3, m4 = st.columns(4)

    m1.metric("County drought", "Loaded" if drought_res else "Pending")

    m2.metric("County flood", "Loaded" if flood_res else "Pending")

    m3.metric("Sub-county drill-down", "Loaded" if (sub_drought_res or sub_flood_res) else "Pending")

    m4.metric("Environmental", "Loaded" if env_res else "Pending")



    if isinstance(env_res, dict) and env_res:

        with st.expander("Environmental intelligence summary", expanded=False):

            st.write(

                f"**Study Area:** {env_res.get('study_area', 'N/A')} | "

                f"**Period:** {env_res.get('start_date', 'N/A')} to {env_res.get('end_date', 'N/A')}"

            )

            st.json(

                {

                    "indices": env_res.get("indices"),

                    "temperature": env_res.get("temperature"),

                }

            )



    if isinstance(rf_res, dict) and rf_res:

        with st.expander("National rainfall metadata", expanded=False):

            st.json({k: v for k, v in rf_res.items() if k != "county_statistics"})
    _render_multi_hazard_priority_matrix()



def _render_multi_hazard_priority_matrix() -> None:
    """Side-by-side multi-hazard ranking and infrastructure exposure view."""
    from hotspot_engine import rank_multi_hazard_hotspots
    from exposure_engine import assess_infrastructure_exposure

    drought_res = st.session_state.get("drought_results") or {}
    flood_res = st.session_state.get("flood_results") or {}
    sub_drought = st.session_state.get("subcounty_drought_results") or {}
    sub_flood = st.session_state.get("subcounty_flood_results") or {}
    asset_layer = st.session_state.get("infrastructure_assets")

    county_ranked = rank_multi_hazard_hotspots(
        drought_res.get("county_results") or [],
        flood_res.get("county_results") or [],
        admin_level="county",
        name_keys=("county", "study_area", "name"),
    )

    parent = sub_flood.get("county") or sub_drought.get("county") or ""
    sub_ranked = rank_multi_hazard_hotspots(
        sub_drought.get("subcounty_results") or [],
        sub_flood.get("subcounty_results") or [],
        admin_level="sub_county",
        name_keys=("sub_county", "subcounty", "name"),
    )

    county_exposure = assess_infrastructure_exposure(
        drought_res.get("county_results") or [],
        flood_res.get("county_results") or [],
        admin_level="county",
        assets_source=asset_layer,
    )
    sub_exposure = assess_infrastructure_exposure(
        sub_drought.get("subcounty_results") or [],
        sub_flood.get("subcounty_results") or [],
        admin_level="sub_county",
        assets_source=asset_layer,
    )

    _prov_county = (
        drought_res.get("county")
        or flood_res.get("county")
        or sub_drought.get("county")
        or sub_flood.get("county")
    )
    _prov_start = (
        drought_res.get("start_date")
        or flood_res.get("start_date")
        or sub_drought.get("start_date")
        or sub_flood.get("start_date")
    )
    _prov_end = (
        drought_res.get("end_date")
        or flood_res.get("end_date")
        or sub_drought.get("end_date")
        or sub_flood.get("end_date")
    )
    st.session_state["hotspot_results"] = {
        "county": county_ranked,
        "sub_county": sub_ranked,
        "scope_county": _prov_county,
        "start_date": _prov_start,
        "end_date": _prov_end,
    }
    st.session_state["exposure_results"] = {
        "county": county_exposure,
        "sub_county": sub_exposure,
        "scope_county": _prov_county,
        "start_date": _prov_start,
        "end_date": _prov_end,
    }

    d_county_map = {r.get("county"): r for r in (drought_res.get("county_results") or []) if r.get("county")}
    f_county_map = {r.get("county"): r for r in (flood_res.get("county_results") or []) if r.get("county")}
    d_sub_map = {r.get("sub_county"): r for r in (sub_drought.get("subcounty_results") or []) if r.get("sub_county")}
    f_sub_map = {r.get("sub_county"): r for r in (sub_flood.get("subcounty_results") or []) if r.get("sub_county")}

    rows: list[dict[str, object]] = []
    for item in county_ranked["ranked_locations"]:
        cname = item["location_name"]
        d_item = d_county_map.get(cname, {})
        f_item = f_county_map.get(cname, {})
        rows.append({
            "Admin Unit": f"{cname} (County)",
            "Level": "ADM1",
            "Hotspot Regime": item["hotspot_regime"],
            "Overlap Status": item["overlap_status"],
            "Drought Score": item["drought_score"],
            "Drought Severity": item["drought_severity"],
            "Flood Score": item["flood_score"],
            "Flood Severity": item["flood_severity"],
            "Confidence": f"{d_item.get('data_confidence', '-')} / {f_item.get('data_confidence', '-')}",
            "_compound": 1 if item["is_compound_high"] else 0,
            "_peak": item["peak_hazard_score"] if item["peak_hazard_score"] is not None else -1.0,
            "_overlap": item["overlap_floor_score"] if item["overlap_floor_score"] is not None else -1.0,
        })

    for item in sub_ranked["ranked_locations"]:
        sname = item["location_name"]
        d_item = d_sub_map.get(sname, {})
        f_item = f_sub_map.get(sname, {})
        rows.append({
            "Admin Unit": f"{sname} ({parent})" if parent else sname,
            "Level": "ADM2",
            "Hotspot Regime": item["hotspot_regime"],
            "Overlap Status": item["overlap_status"],
            "Drought Score": item["drought_score"],
            "Drought Severity": item["drought_severity"],
            "Flood Score": item["flood_score"],
            "Flood Severity": item["flood_severity"],
            "Confidence": f"{d_item.get('data_confidence', '-')} / {f_item.get('data_confidence', '-')}",
            "_compound": 1 if item["is_compound_high"] else 0,
            "_peak": item["peak_hazard_score"] if item["peak_hazard_score"] is not None else -1.0,
            "_overlap": item["overlap_floor_score"] if item["overlap_floor_score"] is not None else -1.0,
        })

    if not rows:
        st.info("Run County-Level Multi-Hazard Synthesis or Sub-County Spatial Drill-Down above to populate the Multi-Hazard Priority Matrix.")
        return

    rows.sort(
        key=lambda r: (r["_compound"], r["_peak"], r["_overlap"], str(r["Admin Unit"])),
        reverse=True,
    )
    for r in rows:
        r.pop("_compound", None)
        r.pop("_peak", None)
        r.pop("_overlap", None)

    st.subheader("4. Multi-Hazard Priority Matrix (Independent Hazard Comparison)")
    st.caption(
        "Ranks assessed counties (ADM1) and sub-counties (ADM2) by compound overlap and peak hazard severity "
        "while keeping Drought and Flood scores strictly separate."
    )

    m1, m2, m3, m4 = st.columns(4)
    compound_total = county_ranked["compound_hotspots_count"] + sub_ranked["compound_hotspots_count"]
    drought_dom_total = county_ranked["drought_dominant_count"] + sub_ranked["drought_dominant_count"]
    flood_dom_total = county_ranked["flood_dominant_count"] + sub_ranked["flood_dominant_count"]
    insuff_total = county_ranked["insufficient_data_count"] + sub_ranked["insufficient_data_count"]
    m1.metric("Compound Hotspots", compound_total)
    m2.metric("Drought-Dominant", drought_dom_total)
    m3.metric("Flood-Dominant", flood_dom_total)
    m4.metric("Insufficient Data", insuff_total)

    all_six_regimes = [
        "Compound Hotspot",
        "Compound Watch",
        "Drought-Dominant",
        "Flood-Dominant",
        "Low / Baseline",
        "Partial / Insufficient Data",
    ]
    if "hotspot_regime_filter" in st.session_state:
        existing_sel = [v for v in st.session_state["hotspot_regime_filter"] if v in all_six_regimes]
        if not existing_sel and len(st.session_state["hotspot_regime_filter"]) > 0:
            st.session_state["hotspot_regime_filter"] = list(all_six_regimes)
    selected_regimes = st.multiselect(
        "Filter by Hotspot Regime",
        options=all_six_regimes,
        default=all_six_regimes,
        key="hotspot_regime_filter_v21",
    )
    filtered_rows = [r for r in rows if str(r["Hotspot Regime"]) in selected_regimes] if selected_regimes else rows
    st.dataframe(filtered_rows, use_container_width=True, hide_index=True)
    # TERRALENS_HOTSPOT_EXPORT_V1
    if filtered_rows:
        import csv, io, json
        _exp_c1, _exp_c2, _exp_c3 = st.columns([1, 1, 2])
        _buf = io.StringIO()
        _writer = csv.DictWriter(_buf, fieldnames=list(filtered_rows[0].keys()))
        _writer.writeheader()
        _writer.writerows(filtered_rows)
        _exp_c1.download_button(
            "Export CSV",
            data=_buf.getvalue().encode('utf-8'),
            file_name="terralens_hotspot_priority_matrix.csv",
            mime="text/csv",
            key="export_hotspot_csv",
        )
        _exp_c2.download_button(
            "Export JSON",
            data=json.dumps(filtered_rows, indent=2, default=str).encode('utf-8'),
            file_name="terralens_hotspot_priority_matrix.json",
            mime="application/json",
            key="export_hotspot_json",
        )
        _exp_c3.caption(f"Exporting {len(filtered_rows)} filtered rows")

    exp_rows = list(county_exposure["exposure_rows"]) + list(sub_exposure["exposure_rows"])
    if exp_rows:
        st.subheader("5. Infrastructure & Accessibility Exposure (Roads, Health, Schools & Settlements)")
        high_exp = sum(1 for er in exp_rows if er.get("accessibility_status") == "High Access / Service Disruption Risk")
        mod_exp = sum(1 for er in exp_rows if er.get("accessibility_status") == "Moderate Access / Service Watch")
        low_exp = sum(1 for er in exp_rows if er.get("accessibility_status") == "Low Disruption Risk")
        insuff_exp = sum(1 for er in exp_rows if er.get("accessibility_status") == "Insufficient Data")
        ec1, ec2, ec3, ec4 = st.columns(4)
        ec1.metric("High Disruption", high_exp)
        ec2.metric("Moderate Watch", mod_exp)
        ec3.metric("Low Risk", low_exp)
        ec4.metric("Insufficient Data", insuff_exp)
        c_inv = (county_exposure.get("provenance") or {}).get("inventory_provided", county_exposure.get("has_asset_inventory", False))
        s_inv = (sub_exposure.get("provenance") or {}).get("inventory_provided", sub_exposure.get("has_asset_inventory", False))
        st.caption(f"Asset layers loaded - County: {'Yes' if c_inv else 'No (Insufficient Data)'} | Sub-county: {'Yes' if s_inv else 'No (Insufficient Data)'}")
        st.dataframe(
            [
                {
                    "Priority Rank": er["priority_rank"],
                    "Location": er["location_name"],
                    "Level": er["admin_level"],
                    "Hotspot Regime": er["hotspot_regime"],
                    "Flood Corridor Access": f"{er['flood_corridor_access_score']} ({er['flood_corridor_access_tier']})"
                    if er["flood_corridor_access_score"] is not None
                    else "Insufficient Data",
                    "Drought Settlement Stress": f"{er['drought_settlement_stress_score']} ({er['drought_settlement_stress_tier']})"
                    if er["drought_settlement_stress_score"] is not None
                    else "Insufficient Data",
                    "Accessibility Status": er["accessibility_status"],
                    "Asset Layer": er["asset_inventory_status"],
                }
                for er in exp_rows
            ],
            use_container_width=True,
            hide_index=True,
        )

    with st.expander("Hotspot & Exposure Provenance & Limitations", expanded=False):
        h_prov = county_ranked.get("provenance") or {}
        e_prov = county_exposure.get("provenance") or {}
        st.caption(
            f"Upstream engines: {', '.join(h_prov.get('upstream_engines', ['drought_engine.py', 'flood_engine.py']))} | "
            f"Boundaries: {h_prov.get('ward_boundary_source', 'kenya_wards.geojson')} | "
            f"Inventory provided: {e_prov.get('inventory_provided', False)}"
        )
        for note in (h_prov.get("limitations") or []) + (e_prov.get("limitations") or []):
            st.markdown(f"- {note}")

    # Sync sector session indicators for Dashboard status badges

    try:

        from app_pages.sector_intelligence import build_agricultural_rows, build_urban_rows

        ag = build_agricultural_rows()

        urb = build_urban_rows()

        if ag:

            st.session_state["agricultural_results"] = {"rows": ag, "count": len(ag)}

        if urb:

            st.session_state["urban_results"] = {"rows": urb, "count": len(urb)}

    except Exception:

        pass




