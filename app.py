
# ============================================================
# TERRALENS AI — APP.PY
# PART 2: APPLICATION FOUNDATION
# ============================================================

# ------------------------------------------------------------
# 1. IMPORT LIBRARIES
# ------------------------------------------------------------

import os
import time
import textwrap
import io
import json
import math
import requests

import pandas as pd
import streamlit as st
import folium

from datetime import date, datetime, timedelta

from dotenv import load_dotenv
from streamlit_folium import st_folium
from google import genai

from gee_engine import (
    initialize_earth_engine,
    get_kenya_county_names,
    get_kenya_subcounty_names,
    get_kenya_subcounty_geojson,
    get_kenya_admin_areas_geojson,
    get_study_area_geometry,
    get_study_area_map_info,
    get_sentinel2_map_layers,
    analyze_sentinel2_indices,
    get_land_surface_temperature,
    get_rainfall_analysis,
    get_monthly_rainfall_analysis,
    get_county_rainfall_statistics,
    get_point_rainfall,
    get_point_land_surface_temperature,
    get_point_spectral_indicators,
    get_latest_chirps_date
)
# ------------------------------------------------------------
# LOCATION IDENTIFICATION
# ------------------------------------------------------------

 
@st.cache_data(ttl=3600, show_spinner=False)
def identify_clicked_location(latitude, longitude):

    url = "https://nominatim.openstreetmap.org/reverse"

    params = {
        "lat": latitude,
        "lon": longitude,
        "format": "jsonv2",
        "zoom": 18,
        "addressdetails": 1
    }

    headers = {
        "User-Agent": "TerraLensAI/1.0 (GIS Mapping Application)"
    }

    try:

        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=15
        )

        response.raise_for_status()

        data = response.json()
        address = data.get("address", {})

        country_code = address.get("country_code", "").lower()

        place_name = (
            address.get("neighbourhood")
            or address.get("suburb")
            or address.get("quarter")
            or address.get("village")
            or address.get("town")
            or address.get("hamlet")
            or address.get("city")
            or address.get("municipality")
            or "Locality not identified"
        )

        if country_code == "ke":

            county = (
                address.get("state")
                or address.get("county")
                or "County not identified"
            )

            sub_county = (
                address.get("city_district")
                or address.get("district")
                or address.get("borough")
                or address.get("state_district")
                or "Not identified"
            )

            ward = (
                address.get("ward")
                or address.get("suburb")
                or address.get("neighbourhood")
                or address.get("quarter")
                or "Not identified"
            )

        else:

            county = (
                address.get("state")
                or address.get("region")
                or address.get("province")
                or address.get("county")
                or "Administrative area not identified"
            )

            sub_county = (
                address.get("county")
                or address.get("district")
                or "Not identified"
            )

            ward = "Not identified"

        return {
            "place_name": place_name,
            "ward": ward,
            "sub_county": sub_county,
            "county": county,
            "country": address.get("country", "Unknown"),
            "display_name": data.get(
                "display_name",
                "Location not identified"
            ),
            "latitude": latitude,
            "longitude": longitude
        }

    except Exception as error:

        return {
            "place_name": "Location unavailable",
            "ward": "Not identified",
            "sub_county": "Not identified",
            "county": "Unknown",
            "country": "Unknown",
            "display_name": str(error),
            "latitude": latitude,
            "longitude": longitude
        }





# ------------------------------------------------------------
# LIVE WEATHER AND LOCATION SEARCH
# ------------------------------------------------------------

@st.cache_data(ttl=900)
def search_weather_location(place_name):

    url = "https://geocoding-api.open-meteo.com/v1/search"

    params = {
        "name": place_name,
        "count": 10,
        "language": "en",
        "format": "json"
    }

    response = requests.get(
        url,
        params=params,
        timeout=20
    )

    response.raise_for_status()

    results = response.json().get("results", [])

    if not results:
        raise ValueError(
            f"No location found for '{place_name}'."
        )

    # Prioritise locations within Kenya.
    kenya_results = [
        place for place in results
        if place.get("country_code") == "KE"
    ]

    selected = (
        kenya_results[0]
        if kenya_results
        else results[0]
    )

    return {
        "name": selected.get("name", place_name),
        "county": selected.get("admin1", "Unknown"),
        "country": selected.get("country", "Unknown"),
        "latitude": selected["latitude"],
        "longitude": selected["longitude"]
    }


@st.cache_data(ttl=900)
def get_live_weather(latitude, longitude):

    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,"
            "relative_humidity_2m,"
            "apparent_temperature,"
            "is_day,"
            "precipitation,"
            "weather_code,"
            "wind_speed_10m"
        ),
        "hourly": (
            "temperature_2m,"
            "apparent_temperature,"
            "relative_humidity_2m,"
            "precipitation_probability,"
            "weather_code,"
            "wind_speed_10m"
        ),
        "forecast_days": 7,
        "timezone": "auto"
    }

    response = requests.get(
        url,
        params=params,
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    current = data.get("current")
    hourly = data.get("hourly", {})

    if not current:
        raise ValueError(
            "Current weather data is unavailable."
        )

    weather_codes = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Depositing rime fog",
        51: "Light drizzle",
        53: "Moderate drizzle",
        55: "Dense drizzle",
        61: "Slight rain",
        63: "Moderate rain",
        65: "Heavy rain",
        71: "Slight snowfall",
        73: "Moderate snowfall",
        75: "Heavy snowfall",
        80: "Rain showers",
        81: "Moderate rain showers",
        82: "Violent rain showers",
        95: "Thunderstorm",
        96: "Thunderstorm with hail",
        99: "Severe thunderstorm with hail"
    }

    hourly_records = []

    hourly_times = hourly.get("time", [])

    for i, observation_time in enumerate(hourly_times):

        hourly_records.append({
            "time": observation_time,
            "air_temperature": hourly.get(
                "temperature_2m", []
            )[i],
            "feels_like": hourly.get(
                "apparent_temperature", []
            )[i],
            "humidity": hourly.get(
                "relative_humidity_2m", []
            )[i],
            "precipitation_probability": hourly.get(
                "precipitation_probability", []
            )[i],
            "wind_speed": hourly.get(
                "wind_speed_10m", []
            )[i],
            "weather_condition": weather_codes.get(
                hourly.get("weather_code", [None] * len(hourly_times))[i],
                "Other conditions"
            )
        })

    return {
        "air_temperature": current.get("temperature_2m"),
        "feels_like": current.get("apparent_temperature"),
        "humidity": current.get("relative_humidity_2m"),
        "wind_speed": current.get("wind_speed_10m"),
        "precipitation": current.get("precipitation"),
        "weather_condition": weather_codes.get(
            current.get("weather_code"),
            "Other conditions"
        ),
        "observation_time": current.get("time"),
        "timezone": data.get("timezone"),
        "hourly_records": hourly_records
    }


# ------------------------------------------------------------
# 2. ENVIRONMENT AND AI CONFIGURATION
# ------------------------------------------------------------

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Keep the model name in one place.
# It can be changed later without editing every AI module.
GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.6-flash"
)

def generate_gemini_response(prompt):

    if not GEMINI_API_KEY:
        raise RuntimeError(
            "Gemini API key is missing. Check your .env file."
        )

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"

    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json"
    }

    payload = {
        "model": GEMINI_MODEL,
        "input": prompt
    }

    response = None

    # Retry temporary Gemini service errors up to 3 attempts.
    for attempt in range(3):

        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=120
        )

        if response.status_code not in (429, 500, 502, 503, 504):
            break

        if attempt < 2:
            time.sleep(3 * (attempt + 1))

    if not response.ok:
        raise RuntimeError(
            f"Gemini API error {response.status_code}: "
            f"{response.text[:1000]}"
        )

    result = response.json()

    for step in result.get("steps", []):

        if step.get("type") == "model_output":

            content = step.get("content", [])

            answer_parts = [
                item.get("text", "")
                for item in content
                if item.get("type") == "text"
            ]

            answer = "\n".join(answer_parts).strip()

            if answer:
                return answer

    raise RuntimeError("Gemini returned no text response.")

APP_NAME = "TerraLens AI"

APP_VERSION = "2.1"

COUNTRY_NAME = "Kenya"


# ------------------------------------------------------------
# 3. STREAMLIT PAGE CONFIGURATION
# ------------------------------------------------------------

st.set_page_config(

    page_title="TerraLens AI",

    page_icon="🌍",

    layout="wide",

    initial_sidebar_state="expanded"

)


# ------------------------------------------------------------
# 4. APPLICATION STYLING
# ------------------------------------------------------------

st.markdown(
    """
    <style>

    /* =========================================
       TERRALENS AI — GLOBAL THEME
    ========================================= */

    .stApp {
        background:
            radial-gradient(
                circle at 15% 5%,
                rgba(20, 184, 166, 0.09),
                transparent 30%
            ),
            linear-gradient(
                135deg,
                #0b1424 0%,
                #101d32 55%,
                #0c1728 100%
            );
        color: #e8f0fa;
    }

    [data-testid="stHeader"] {
        background: rgba(11, 20, 36, 0.85);
    }

    .block-container {
        padding-top: 2rem;
        padding-bottom: 3rem;
    }

    /* =========================================
       SIDEBAR
    ========================================= */

    [data-testid="stSidebar"] {
        background: linear-gradient(
            180deg,
            #101e33 0%,
            #0b1424 100%
        );
        border-right: 1px solid #263d56;
    }

    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        color: #e5f5ff;
    }

    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: #b8c9dc;
    }

    [data-testid="stSidebar"] [role="radiogroup"] label {
        background: rgba(25, 43, 65, 0.55);
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 8px 11px;
        margin-bottom: 5px;
        transition: all 0.2s ease;
    }

    [data-testid="stSidebar"] [role="radiogroup"] label:hover {
        background: rgba(20, 184, 166, 0.13);
        border-color: #14b8a6;
    }

    /* =========================================
       PAGE HEADINGS
    ========================================= */

    .main-title {
        font-size: 34px;
        font-weight: 800;
        letter-spacing: -0.8px;
        color: #5eead4;
        text-shadow: 0 0 22px rgba(45, 212, 191, 0.15);
    }

    .section-caption {
        color: #a9bdd3;
        font-size: 14px;
        line-height: 1.7;
        margin-top: 5px;
    }

    h1, h2, h3, h4 {
        color: #e6f4ff;
    }

    /* =========================================
       METRIC CARDS
    ========================================= */

    [data-testid="stMetric"] {
        background: linear-gradient(
            145deg,
            #1a3049 0%,
            #14243a 100%
        ) !important;
        border: 1px solid #35516d !important;
        border-left: 3px solid #14b8a6 !important;
        border-radius: 13px !important;
        padding: 18px 18px 16px 18px !important;
        box-shadow: 0 5px 18px rgba(0, 0, 0, 0.16);
        transition: transform 0.2s ease,
                    border-color 0.2s ease;
    }

    [data-testid="stMetric"]:hover {
        transform: translateY(-3px);
        border-color: #38bdf8 !important;
        box-shadow: 0 8px 24px rgba(20, 184, 166, 0.12);
    }

    [data-testid="stMetricLabel"] {
        color: #b9cce0 !important;
        font-size: 13px !important;
        font-weight: 600 !important;
    }

    [data-testid="stMetricValue"] {
        color: #67e8f9 !important;
        font-weight: 800 !important;
    }

    [data-testid="stMetricDelta"] {
        font-weight: 600 !important;
    }

    /* =========================================
       BUTTONS
    ========================================= */

    .stButton > button {
        background: linear-gradient(
            110deg,
            #0f9f94,
            #0ea5e9
        );
        color: #ffffff !important;
        border: 1px solid #35d5c3;
        border-radius: 9px;
        font-weight: 650;
        padding: 0.55rem 1rem;
        transition: all 0.2s ease;
    }

    .stButton > button:hover {
        background: linear-gradient(
            110deg,
            #14b8a6,
            #38bdf8
        );
        border-color: #67e8f9;
        transform: translateY(-2px);
        box-shadow: 0 5px 16px rgba(20, 184, 166, 0.2);
    }

    /* =========================================
       INPUTS AND SELECTORS
    ========================================= */

    div[data-testid="stTextInput"] input,
    div[data-testid="stTextArea"] textarea,
    div[data-testid="stChatInput"] textarea {
        background-color: #14263d !important;
        color: #f1f7ff !important;
        caret-color: #5eead4 !important;
        -webkit-text-fill-color: #f1f7ff !important;
        border-color: #3b5875 !important;
        border-radius: 9px !important;
    }

    div[data-testid="stChatInput"] {
        background-color: #14263d !important;
        border: 1px solid #14b8a6 !important;
        border-radius: 12px !important;
    }

    div[data-testid="stChatInput"] textarea::placeholder {
        color: #a9bdd3 !important;
        opacity: 1 !important;
    }

    div[data-testid="stChatInput"]:focus-within {
        border-color: #38bdf8 !important;
        box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.2) !important;
    }

    div[data-baseweb="select"] > div {
        background-color: #14263d !important;
        border-color: #3b5875 !important;
        border-radius: 9px !important;
    }

    /* =========================================
       TABS AND EXPANDERS
    ========================================= */

    .stTabs [data-baseweb="tab"] {
        color: #b9cce0;
        font-weight: 600;
    }

    .stTabs [aria-selected="true"] {
        color: #5eead4 !important;
        border-bottom-color: #14b8a6 !important;
    }

    [data-testid="stExpander"] {
        background: rgba(20, 38, 61, 0.72);
        border: 1px solid #304c68;
        border-radius: 11px;
    }

    /* =========================================
       CHAT PANELS
    ========================================= */

    [data-testid="stChatMessage"] {
        background: linear-gradient(
            145deg,
            #182b42,
            #132238
        );
        border: 1px solid #304c68;
        border-radius: 12px;
        padding: 12px;
    }

    /* =========================================
       NOTIFICATIONS AND DIVIDERS
    ========================================= */

    [data-testid="stAlert"] {
        border-radius: 10px;
        border: 1px solid #35516d;
    }

    hr {
        border-color: #30465f;
    }

    /* =========================================
       DATA TABLES
    ========================================= */

    [data-testid="stDataFrame"] {
        border: 1px solid #304c68;
        border-radius: 10px;
        overflow: hidden;
    }

    /* =========================================
       LINKS AND CAPTIONS
    ========================================= */

    a {
        color: #67e8f9 !important;
    }

    .stCaption {
        color: #9eb3ca !important;
    }

/* =========================================
   TERRALENS AI — TEXT VISIBILITY FIX
========================================= */

/* General descriptive text */
.stApp p,
.stApp li,
.stApp label,
.stApp .stMarkdown {
    color: #d5e3f2;
}

/* Sidebar descriptive text */
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] label {
    color: #dce9f7 !important;
}

/* Sidebar brand and version information */
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
    color: #e2edf8 !important;
}

[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
    color: #d0deed !important;
    opacity: 1 !important;
}

/* Main dashboard explanatory text */
.stApp .stCaption,
.stApp small,
.stApp [data-testid="stCaptionContainer"] {
    color: #b9cce0 !important;
}

/* Kenya coverage description */
.stApp [data-testid="stMarkdownContainer"] p {
    color: #d5e3f2;
    line-height: 1.65;
}

/* Footer text */
footer,
footer p {
    color: #b9cce0 !important;
    opacity: 1 !important;
}

/* Ensure secondary headings remain visible */
.stApp h1,
.stApp h2,
.stApp h3,
.stApp h4 {
    color: #e6f4ff !important;
}

/* =========================================
   TERRALENS AI — PREMIUM METRIC CARDS
========================================= */

div[data-testid="stMetric"] {
    background: linear-gradient(
        145deg,
        rgba(20, 43, 66, 0.96),
        rgba(12, 29, 47, 0.96)
    ) !important;
    border: 1px solid rgba(56, 189, 248, 0.22) !important;
    border-radius: 14px !important;
    padding: 18px 16px !important;
    min-height: 112px;
    box-shadow: 0 5px 18px rgba(0, 0, 0, 0.16);
    transition: all 0.25s ease;
}

div[data-testid="stMetric"]:hover {
    border-color: rgba(45, 212, 191, 0.75) !important;
    transform: translateY(-3px);
    box-shadow: 0 9px 24px rgba(20, 184, 166, 0.12);
}

div[data-testid="stMetricLabel"] {
    color: #a9c4dc !important;
    font-size: 0.82rem !important;
    font-weight: 650 !important;
}

div[data-testid="stMetricValue"] {
    color: #67e8f9 !important;
    font-size: 1.65rem !important;
    font-weight: 800 !important;
}

/* =========================================
   SECTION AND PANEL REFINEMENT
========================================= */

.stApp [data-testid="stVerticalBlockBorderWrapper"] {
    border-radius: 13px;
}

.stApp hr {
    border-color: rgba(103, 232, 249, 0.16) !important;
}

.stApp h2,
.stApp h3 {
    letter-spacing: 0.2px;
}

/* =========================================
   INTERACTIVE ELEMENTS
========================================= */

.stTabs [data-baseweb="tab"]:hover {
    color: #5eead4 !important;
}

.stButton > button:focus {
    border-color: #67e8f9 !important;
    box-shadow: 0 0 0 2px rgba(103, 232, 249, 0.18) !important;
}


    </style>
    """,
    unsafe_allow_html=True
)



# ------------------------------------------------------------
# 5. INITIALIZE SESSION STATE
# ------------------------------------------------------------

DEFAULT_SESSION_STATE = {

    "selected_study_area": "All Kenya",
    "selected_sub_county": None,

    "navigation_page": "Dashboard",

    "gee_connected": False,

    "gee_connection_checked": False,

    "gee_connection_message": "Connection not checked.",

    "satellite_results": None,

    "environmental_results": None,
    "drought_results": None,
    "flood_results": None,
    "hotspot_results": None,
    "multi_hazard_results": None,
    "exposure_results": None,

    "urban_results": None,

       "agricultural_results": None,

    "rainfall_results": None,

    "ai_analysis_results": None,

    "assistant_messages": [],

    "last_analysis_date": None,

    "selected_satellite_layer": "True Colour",

    "analysis_start_date": date.today() - timedelta(days=90),

    "analysis_end_date": date.today() - timedelta(days=1),

    "ai_chat_history": [],

    "ai_pending_question": "",

    "assistant_chat_history": [],

    "assistant_pending_question": "",

    "terralens_projects": [],

    "selected_project_id": None

}


for key, default_value in DEFAULT_SESSION_STATE.items():

    if key not in st.session_state:

        st.session_state[key] = default_value


# ------------------------------------------------------------
# 6. COMMON DISPLAY FUNCTIONS
# ------------------------------------------------------------

def show_page_heading(title, description):

    st.markdown(
        f'<div class="main-title">{title}</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        f'<div class="section-caption">{description}</div>',
        unsafe_allow_html=True
    )

    st.divider()


def safe_float(value):

    try:

        if value is None:
            return None

        return float(value)

    except (TypeError, ValueError):

        return None


def format_number(value, decimals=3):

    number = safe_float(value)

    if number is None:
        return "N/A"

    return f"{number:.{decimals}f}"



def _render_chirps_clamp_notice(payload):
    """Display an informational banner when an end date is clamped to the CHIRPS v3 ceiling."""
    if not payload:
        return
    items = payload if isinstance(payload, list) else [payload]
    clamped_dates = sorted({
        str(item.get("chirps_clamped_to"))
        for item in items
        if isinstance(item, dict) and item.get("chirps_clamped_to")
    })
    if clamped_dates:
        st.info(
            f"Requested end date exceeded CHIRPS v3 availability; rainfall-driven assessment end date "
            f"was clamped to {', '.join(clamped_dates)}."
        )

def show_success_message(message):

    st.success(message)


# ------------------------------------------------------------
# 7. EARTH ENGINE CONNECTION FUNCTION
# ------------------------------------------------------------

def check_earth_engine():

    connected, message = initialize_earth_engine()

    st.session_state.gee_connected = connected

    st.session_state.gee_connection_checked = True

    st.session_state.gee_connection_message = message

    return connected, message


# ------------------------------------------------------------
# 8. KENYA COUNTY DATA FUNCTIONS
# ------------------------------------------------------------

@st.cache_data(ttl=86400, show_spinner=False)
def load_kenya_boundaries(cache_version="v2"):

    try:

        connected, message = initialize_earth_engine()

        if not connected:

            return None, message

        boundaries = get_kenya_admin_areas_geojson()

        return boundaries, None

    except Exception as error:

        return None, str(error)


@st.cache_data(ttl=3600, show_spinner=False)
def load_kenya_counties(gee_ready: bool = False):
    county_fallback = [
        "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo-Marakwet", "Embu", "Garissa",
        "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho", "Kiambu", "Kilifi",
        "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale", "Laikipia", "Lamu",
        "Machakos", "Makueni", "Mandera", "Marsabit", "Meru", "Migori", "Mombasa",
        "Murang'a", "Nairobi", "Nakuru", "Nandi", "Narok", "Nyamira", "Nyandarua",
        "Nyeri", "Samburu", "Siaya", "Taita-Taveta", "Tana River", "Tharaka-Nithi",
        "Trans Nzoia", "Turkana", "Uasin Gishu", "Vihiga", "Wajir", "West Pokot",
    ]
    if not gee_ready:
        return county_fallback, "Offline mode: using bundled 47-county list"
    try:
        names = get_kenya_county_names()
        if names:
            return sorted(set(names)), None
    except Exception as error:
        return county_fallback, str(error)
    return county_fallback, "No county names returned by GEE"


@st.cache_data(ttl=3600, show_spinner=False)
def load_kenya_subcounty_names(county):

    try:

        names = get_kenya_subcounty_names(county)

        return sorted(names), None

    except Exception as error:

        return [], str(error)


@st.cache_data(ttl=3600, show_spinner=False)
def load_kenya_subcounty_boundaries(county):

    try:

        boundaries = get_kenya_subcounty_geojson(county)

        return boundaries, None

    except Exception as error:

        return None, str(error)


@st.cache_data(ttl=3600, show_spinner=False)
def get_cached_map_info(county, sub_county=None):

    return get_study_area_map_info(
        county,
        sub_county
    )

@st.cache_data(ttl=3600, show_spinner=False)
def load_kenya_ward_boundaries():

    try:

        ward_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "kenya_wards.geojson"
        )

        if not os.path.exists(ward_file):
            return None, "kenya_wards.geojson was not found."

        with open(ward_file, "r", encoding="utf-8") as file:
            ward_data = json.load(file)

        if (
            not isinstance(ward_data, dict)
            or ward_data.get("type") != "FeatureCollection"
        ):
            return None, "Invalid ward GeoJSON structure."

        return ward_data, None

    except Exception as error:

        return None, str(error)

@st.cache_data(ttl=3600, show_spinner=False)
def load_filtered_kenya_ward_boundaries(county, sub_county=None):

    try:

        ward_data, ward_error = load_kenya_ward_boundaries()

        if ward_error:
            return None, ward_error

        if not county:
            return None, None

        county_key = " ".join(str(county).strip().casefold().split())

        selected_subcounty_key = None

        if sub_county:
            selected_subcounty_key = (
                " ".join(str(sub_county).strip().casefold().split())
                .replace(" sub county", "")
                .replace(" sub-county", "")
            )

        filtered_features = []

        for feature in ward_data.get("features", []):

            properties = feature.get("properties", {})
            geometry = feature.get("geometry")

            ward_county = " ".join(
                str(properties.get("county", "")).strip().casefold().split()
            )

            if ward_county != county_key:
                continue

            if (
                not isinstance(geometry, dict)
                or geometry.get("type") not in ("Polygon", "MultiPolygon")
                or not geometry.get("coordinates")
            ):
                continue

            if selected_subcounty_key:

                ward_subcounty = " ".join(
                    str(properties.get("subcounty", "")).strip().casefold().split()
                )

                ward_subcounty = (
                    ward_subcounty
                    .replace(" sub county", "")
                    .replace(" sub-county", "")
                )

                # Dagoretti in GAUL corresponds to both
                # Dagoretti North and Dagoretti South.
                if selected_subcounty_key == "dagoretti":

                    matches_subcounty = ward_subcounty.startswith(
                        "dagoretti "
                    )

                else:

                    matches_subcounty = (
                        ward_subcounty == selected_subcounty_key
                    )

                if not matches_subcounty:
                    continue

            filtered_features.append(feature)

        return {
            "type": "FeatureCollection",
            "features": filtered_features
        }, None

    except Exception as error:

        return None, str(error)

def add_administrative_boundaries(
    map_object,
    county,
    sub_county=None,
    show_counties=True,
    show_subcounties=True,
    show_wards=True
):

    # --------------------------------------------------------
    # COUNTY BOUNDARIES
    # --------------------------------------------------------

    if show_counties:

        county_data, county_error = load_kenya_boundaries()

        if isinstance(county_data, dict):

            valid_features = []

            for feature in county_data.get("features", []):

                geometry = feature.get("geometry")

                if (
                    isinstance(geometry, dict)
                    and geometry.get("type") in ("Polygon", "MultiPolygon")
                    and geometry.get("coordinates")
                ):
                    valid_features.append(feature)

            filtered_counties = {
                "type": "FeatureCollection",
                "features": valid_features
            }

            if valid_features:

                folium.GeoJson(
                    filtered_counties,
                    name="Kenya County Boundaries",
                    style_function=lambda feature: {
                        "color": "#38bdf8",
                        "weight": 1.5,
                        "fillColor": "#0ea5e9",
                        "fillOpacity": 0.03
                    },
                    highlight_function=lambda feature: {
                        "weight": 3,
                        "color": "#facc15",
                        "fillOpacity": 0.0
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=["GAUL1_NAME"],
                        aliases=["County:"],
                        sticky=True
                    )
                ).add_to(map_object)

    # --------------------------------------------------------
    # SUB-COUNTY BOUNDARIES
    # --------------------------------------------------------

    if show_subcounties and county is not None:

        subcounty_data, subcounty_error = (
            load_kenya_subcounty_boundaries(county)
        )

        if isinstance(subcounty_data, dict):

            valid_features = []

            for feature in subcounty_data.get("features", []):

                geometry = feature.get("geometry")

                if (
                    isinstance(geometry, dict)
                    and geometry.get("type") in ("Polygon", "MultiPolygon")
                    and geometry.get("coordinates")
                ):
                    valid_features.append(feature)

            filtered_subcounties = {
                "type": "FeatureCollection",
                "features": valid_features
            }

            if valid_features:

                def subcounty_style(feature):

                    name = feature.get("properties", {}).get(
                        "GAUL2_NAME", ""
                    )

                    selected = (
                        sub_county is not None
                        and name == sub_county
                    )

                    return {
                        "color": "#facc15" if selected else "#38bdf8",
                        "weight": 4 if selected else 1.5,
                        "fillColor": "#eab308" if selected else "#0ea5e9",
                        "fillOpacity": 0.0 if selected else 0.04
                    }

                folium.GeoJson(
                    filtered_subcounties,
                    name="Sub-County Boundaries",
                    style_function=subcounty_style,
                    highlight_function=lambda feature: {
                        "weight": 3,
                        "color": "#facc15",
                        "fillOpacity": 0.0
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=["GAUL2_NAME"],
                        aliases=["Sub-county:"],
                        sticky=True
                    )
                ).add_to(map_object)

    # --------------------------------------------------------
    # WARD BOUNDARIES
    # --------------------------------------------------------

    if show_wards and county is not None:

        ward_data, ward_error = (
            load_filtered_kenya_ward_boundaries(
                county,
                sub_county
            )
        )

        if isinstance(ward_data, dict) and ward_data.get("features"):

            folium.GeoJson(
                ward_data,
                name="Ward Boundaries",
                style_function=lambda feature: {
                    "color": "#c084fc",
                    "weight": 1.2,
                    "fillColor": "#a855f7",
                    "fillOpacity": 0.04
                },
                highlight_function=lambda feature: {
                    "color": "#facc15",
                    "weight": 3,
                    "fillOpacity": 0.0
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["ward", "subcounty", "county"],
                    aliases=["Ward:", "Sub-county:", "County:"],
                    sticky=True
                )
            ).add_to(map_object)

    return map_object





# TERRALENS_COUNTY_CB_V1
def _on_study_area_change():
    picked = st.session_state.get("study_area_selector", "All Kenya")
    st.session_state["selected_study_area"] = picked
    st.session_state["selected_county"] = None if picked == "All Kenya" else picked
    st.session_state["selected_sub_county"] = None
    st.session_state.pop("sub_county_selector", None)
    st.session_state.pop("dash_county_quickselect", None)

def reset_to_national():
    st.session_state["selected_county"] = None
    st.session_state["selected_study_area"] = "All Kenya"
    st.session_state["selected_sub_county"] = None
    st.session_state["_last_synced_study_area"] = "All Kenya"
    st.session_state["dashboard_last_processed_click"] = None
    for _k in ("dash_county_quickselect", "study_area_selector", "sub_county_selector"):
        st.session_state.pop(_k, None)
def get_selected_study_area():

    selected = st.session_state.selected_study_area

    if selected == "All Kenya":

        return None

    return selected




# ------------------------------------------------------------
# 9. BASE MAP FUNCTION
# ------------------------------------------------------------

def create_base_map(
    latitude=-0.0236,
    longitude=37.9062,
    zoom=6
):

    map_object = folium.Map(
        location=[latitude, longitude],
        zoom_start=zoom,
        tiles=None,
        control_scale=True,
    )

    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri WorldImagery",
        name="Satellite Imagery",
        overlay=False,
        control=True,
        show=True,
        max_zoom=20,
        max_native_zoom=19,
        detect_retina=True,
    ).add_to(map_object)

    try:
        folium.TileLayer(
            tiles="OpenStreetMap",
            name="Street Map",
            overlay=False,
            control=True,
            show=False,
        ).add_to(map_object)
    except Exception:
        pass

    return map_object


# ------------------------------------------------------------
# 10. SATELLITE TILE LAYER FUNCTION
# ------------------------------------------------------------

def add_satellite_tile_layer(
    map_object,
    tile_url,
    layer_name
):

    if not tile_url or not isinstance(tile_url, str) or not tile_url.startswith(("http://", "https://")):

        return map_object

    _show_overlay = "true colour" not in str(layer_name).strip().lower()
    folium.TileLayer(

        tiles=tile_url,

        attr="Google Earth Engine",

        name=layer_name,

        overlay=True,

        control=True,

        show=_show_overlay

    ).add_to(map_object)

    return map_object


# ------------------------------------------------------------
# 11. DISPLAY INTERACTIVE MAP
# ------------------------------------------------------------

def add_satellite_basemaps(map_object, include_topo=False):
    """Attach authorized satellite and fallback tile layers without API-key prompts."""
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri WorldImagery",
        name="Satellite (Esri World Imagery)",
        overlay=False,
        control=True,
        show=True,
        max_zoom=20,
        max_native_zoom=19,
        detect_retina=True,
    ).add_to(map_object)
    folium.TileLayer(
        tiles="OpenStreetMap",
        name="Street Fallback (OpenStreetMap)",
        overlay=False,
        control=True,
        show=False,
    ).add_to(map_object)
    if include_topo:
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
            attr="Esri WorldTopoMap",
            name="Topographic Fallback (Esri WorldTopoMap)",
            overlay=False,
            control=True,
            show=False,
        ).add_to(map_object)
    return map_object




def _tl_safe_fragment(func):
    """Wrap secondary UI panels in st.fragment when supported by Streamlit."""
    frag = getattr(st, "fragment", None)
    return frag(func) if callable(frag) else func


REFERENCE_LANDMARKS_BY_COUNTY = {
    "Nairobi": {
        "major_buildings": [
            {"name": "KICC", "lat": -1.2884, "lon": 36.8233, "note": "Major landmark / CBD"},
            {"name": "Sarit Centre", "lat": -1.2612, "lon": 36.8024, "note": "Westlands commercial hub"},
            {"name": "Junction Mall", "lat": -1.2986, "lon": 36.7626, "note": "Ngong Rd / Dagoretti corridor"},
            {"name": "Toi Market Hub", "lat": -1.3008, "lon": 36.7875, "note": "Woodley / Kibra edge"},
        ],
        "dcs_offices": [
            {"name": "Dagoretti Sub-County DCC / DO Office", "lat": -1.2995, "lon": 36.7565, "note": "Administrative / DC reference"},
            {"name": "Kibra Sub-County Commissioner Office", "lat": -1.3125, "lon": 36.7870, "note": "Sub-county administration"},
            {"name": "Nairobi County City Hall", "lat": -1.2864, "lon": 36.8219, "note": "County headquarters"},
        ],
        "police_stations": [
            {"name": "Kilimani Police Station", "lat": -1.2921, "lon": 36.7850, "note": "Police station"},
            {"name": "Lang'ata / Hardy Area Police", "lat": -1.3410, "lon": 36.7740, "note": "Southern corridor"},
            {"name": "Mutuini / Dagoretti Police Post", "lat": -1.2840, "lon": 36.7260, "note": "Dagoretti area"},
        ],
        "major_roads": [
            {
                "name": "Ngong Road",
                "coords": [[-1.2885, 36.8165], [-1.2986, 36.7626], [-1.3150, 36.7180]],
            },
            {
                "name": "Mombasa Road (A109)",
                "coords": [[-1.3005, 36.8275], [-1.3250, 36.8620], [-1.3560, 36.9120]],
            },
            {
                "name": "Uhuru Highway",
                "coords": [[-1.2680, 36.8105], [-1.2905, 36.8215], [-1.3040, 36.8270]],
            },
        ],
    }
}


def add_reference_landmarks_layer(map_object, county=None, subcounty=None, show=False, split_groups=True):
    """Add a toggleable reference layer for major buildings, roads, DCs, and police stations."""
    try:
        from folium import FeatureGroup, Marker, PolyLine, Icon
        from folium.elements import MacroElement
        from jinja2 import Template
    except Exception:
        return map_object

    county_key = (county or "Nairobi").strip()
    data = REFERENCE_LANDMARKS_BY_COUNTY.get(county_key) or REFERENCE_LANDMARKS_BY_COUNTY["Nairobi"]

    # Create a dedicated pane beneath top boundary/tooltip panes (note: opaque base tiles still cover lower panes)
    pane_css = MacroElement()
    pane_css._template = Template("""
        {% macro script(this, kwargs) %}
            if (!{{ this._parent.get_name() }}.getPane('tl_landmarks_pane')) {
                var p = {{ this._parent.get_name() }}.createPane('tl_landmarks_pane');
                p.style.zIndex = 350;
            }
        {% endmacro %}
    """)
    map_object.get_root().add_child(pane_css)

    categories = [
        ("major_buildings", "Major Buildings", "Major Building", "building", "blue"),
        ("dcs_offices", "DCs & Admin Offices", "DC / Admin Office", "university", "purple"),
        ("police_stations", "Police Stations", "Police Station", "shield", "red"),
    ]

    if split_groups:
        groups = {
            key: FeatureGroup(name=group_name, show=show, control=True)
            for key, group_name, _, _, _ in categories
        }
        roads_fg = FeatureGroup(name="Major Roads", show=show, control=True)
    else:
        combined_fg = FeatureGroup(name="Reference Landmarks (Buildings, Roads, DCs, Police)", show=show, control=True)
        groups = {key: combined_fg for key, _, _, _, _ in categories}
        roads_fg = combined_fg

    for key, _, label, icon_name, color in categories:
        target_fg = groups[key]
        for item in data.get(key, []):
            popup_txt = f"<b>{item['name']}</b><br>{label}"
            if subcounty:
                popup_txt += f" ? Filter: {subcounty}"
            if item.get("note"):
                popup_txt += f"<br><small>{item['note']}</small>"
            Marker(
                location=[item["lat"], item["lon"]],
                tooltip=f"{label}: {item['name']}",
                popup=popup_txt,
                pane="tl_landmarks_pane",
                icon=Icon(color=color, icon=icon_name, prefix="fa"),
            ).add_to(target_fg)

    for road in data.get("major_roads", []):
        PolyLine(
            locations=road["coords"],
            color="#f59e0b",
            weight=4,
            opacity=0.85,
            tooltip=f"Major Road: {road['name']}",
            pane="tl_landmarks_pane",
        ).add_to(roads_fg)

    if split_groups:
        for fg in groups.values():
            fg.add_to(map_object)
        roads_fg.add_to(map_object)
    else:
        combined_fg.add_to(map_object)
    return map_object

def display_folium_map(
    map_object,
    height=580,
    key="terralens_map"
):

    try:
        has_layer_ctrl = any(
            isinstance(child, folium.LayerControl)
            for child in getattr(map_object, "_children", {}).values()
        )
        if not has_layer_ctrl:
            folium.LayerControl(collapsed=True, position="topright").add_to(map_object)
    except Exception:
        pass

    try:
        from folium.plugins import Fullscreen as _TlFullscreen
        if not any(isinstance(c, _TlFullscreen) for c in map_object._children.values()):
            _TlFullscreen(
                position="topleft",
                title="View map in fullscreen",
                title_cancel="Exit fullscreen",
                force_separate_button=True,
            ).add_to(map_object)
    except Exception:
        pass
    add_reference_landmarks_layer(
        map_object,
        county=st.session_state.get("selected_county"),
        subcounty=st.session_state.get("selected_subcounty"),
        show=False,
    )
    if not st.session_state.get("_tl_map_css_injected", False):
        st.markdown(
            """
            <style>
            .stCustomComponentV1 iframe, .leaflet-tile-pane img {
                image-rendering: auto;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.session_state["_tl_map_css_injected"] = True
    return st_folium(

        map_object,

        height=height,

        use_container_width=True,

        key=key

    )


# ------------------------------------------------------------
# 12. APPLICATION NAVIGATION
# ------------------------------------------------------------

APP_PAGES = [

    "Dashboard",

    "Project Workspace",

    "Satellite Explorer",

    "Environmental Intelligence",

    "Urban Intelligence",

    "Agricultural Intelligence",

    "AI Analysis Centre",
    "Drought Risk Intelligence",
    "Flood Intelligence",

    "Reports Centre",

    "TerraLens AI Assistant"

]


# ------------------------------------------------------------
# 13. SIDEBAR NAVIGATION
# ------------------------------------------------------------

with st.sidebar:

    # TERRALENS_DEV_DEBUG_TOGGLE_V1
    with st.expander("Developer Tools", expanded=False):
        st.checkbox("Show map-click debug telemetry", value=False, key="show_click_debug")

    st.markdown(
        "## 🌍 TerraLens AI"
    )

    st.caption(
        "Geospatial Intelligence Platform"
    )

    st.caption(
        f"Version {APP_VERSION} | Kenya"
    )

    st.divider()

    st.markdown("### Platform Navigation")

    page = st.radio(

        "Select a module",

        APP_PAGES,

        key="navigation_page"

    )

    st.divider()

    # --------------------------------------------------------
    # EARTH ENGINE STATUS
    # --------------------------------------------------------

    st.markdown("### 🛰️ Earth Engine Connection")

    if st.session_state.gee_connected:

        st.success("Connected")

    elif st.session_state.gee_connection_checked:

        st.error("Not connected")

    else:

        st.warning("Not checked")

    if not st.session_state.gee_connected:
        if st.button(
            "Connect to Earth Engine",
            use_container_width=True,
            type="primary"
        ):

            with st.spinner(
                "Connecting to Google Earth Engine..."
            ):

                connected, message = check_earth_engine()

            if connected:

                st.success(message)

                st.rerun()

            else:

                st.error(message)

    if st.session_state.gee_connection_checked:

        with st.expander("Connection details"):

            st.write(
                st.session_state.gee_connection_message
            )

    st.divider()

    # --------------------------------------------------------
    # KENYA STUDY AREA SELECTION
    # --------------------------------------------------------

    st.markdown("### 🇰🇪 Study Area")

    county_names = []
    county_load_error = None

    county_names, county_load_error = load_kenya_counties(bool(st.session_state.get('gee_connected')))
    if not county_names:
        try:
            _b_fc, _ = load_kenya_boundaries()
            _b_feats = (_b_fc or {}).get("features", []) if isinstance(_b_fc, dict) else []
            county_names = sorted({
                (
                    (f.get("properties") or {}).get("GAUL1_NAME")
                    or (f.get("properties") or {}).get("COUNTY")
                    or (f.get("properties") or {}).get("county")
                    or (f.get("properties") or {}).get("NAME_1")
                )
                for f in _b_feats
                if isinstance(f, dict)
            } - {None, ""})
        except Exception:
            pass

    county_options = ["All Kenya"] + county_names

    if st.session_state.selected_study_area not in county_options:

        st.session_state.selected_study_area = "All Kenya"

    previous_county = st.session_state.selected_study_area

    selected_area = st.selectbox(
        "Select county",
        county_options,
        key="study_area_selector",
        on_change=_on_study_area_change,
    )

    # Reset sub-county whenever the county changes.
    if selected_area != previous_county:

        st.session_state.selected_sub_county = None

        st.session_state["sub_county_selector"] = "All sub-counties"

    st.session_state.selected_study_area = selected_area

# --------------------------------------------------------
    # SUB-COUNTY SELECTION
    # --------------------------------------------------------

    subcounty_names = []
    subcounty_error = None

    if selected_area != "All Kenya" and st.session_state.gee_connected:

        subcounty_names, subcounty_error = (
            load_kenya_subcounty_names(selected_area)
        )

        subcounty_options = ["All sub-counties"] + subcounty_names

        if (
            st.session_state.get("selected_sub_county")
            not in subcounty_names
        ):

            st.session_state.selected_sub_county = None

        current_subcounty = (
            st.session_state.selected_sub_county
            or "All sub-counties"
        )

        if current_subcounty not in subcounty_options:

            current_subcounty = "All sub-counties"

        selected_subcounty = st.selectbox(
            "Select sub-county",
            subcounty_options,
            index=subcounty_options.index(current_subcounty)
        )

        st.session_state.selected_sub_county = (
            None
            if selected_subcounty == "All sub-counties"
            else selected_subcounty
        )

        if subcounty_error:

            st.caption(
                "Sub-county list could not be loaded: "
                + subcounty_error
            )

    else:

        st.session_state.selected_sub_county = None

    if county_load_error:

        st.caption(
            "County list could not be loaded. "
            "Check the Earth Engine connection."
        )

    st.caption(
        "Select Kenya, a county, or a sub-county "
        "to define your geographical study area."
    )

    st.divider()

    # --------------------------------------------------------
    # PLATFORM INFORMATION
    # --------------------------------------------------------

    st.markdown("### Platform Information")

    st.write("**Country:** Kenya")

    st.write("**Mapping Engine:** Google Earth Engine")

    st.write("**AI Engine:** Gemini")

    st.write("**Interface:** Streamlit")

    st.divider()

    st.caption(
        "TerraLens AI — Turning satellite data "
        "into geographical intelligence."
    )


# ------------------------------------------------------------
# 14. SHARED STUDY AREA MAP SETTINGS
# ------------------------------------------------------------

selected_county = get_selected_study_area()

selected_sub_county = st.session_state.get(
    "selected_sub_county"
)

selected_latitude = -0.0236

selected_longitude = 37.9062

selected_zoom = 6

if st.session_state.gee_connected:

    try:

        map_information = get_cached_map_info(
            selected_county,
            selected_sub_county
        )

        selected_latitude = map_information["latitude"]

        selected_longitude = map_information["longitude"]

        selected_zoom = map_information["zoom"]

    except Exception as error:

        st.warning(
            f"Could not retrieve study-area map position: {error}"
        )


# ------------------------------------------------------------
# 15. SHARED ANALYSIS DATE SETTINGS
# ------------------------------------------------------------

today = date.today()

latest_satellite_date = today - timedelta(days=1)

# ============================================================
# PART 3 — TERRALENS AI DASHBOARD
# ============================================================
def _tl_page_guard(active_page, target_page):
    """Return True only when rendering the currently selected module."""
    return str(active_page).strip() == str(target_page).strip()


def navigate_to(page_name):
    """Navigate to another TerraLens AI module."""
    st.session_state.navigation_page = page_name


def get_result_value(result, section, key):
    """Safely retrieve a value from a nested analysis result."""
    if not isinstance(result, dict):
        return None

    nested = result.get(section, {})

    if isinstance(nested, dict):
        return nested.get(key)

    return None


def dashboard_point_in_ring(ring, longitude, latitude):
    """Check whether a point falls inside a polygon ring."""

    if not ring or len(ring) < 4:
        return False

    inside = False
    j = len(ring) - 1

    for i in range(len(ring)):

        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]

        intersects = (
            (yi > latitude) != (yj > latitude)
            and longitude < (
                (xj - xi) * (latitude - yi)
                / (yj - yi + 1e-12) + xi
            )
        )

        if intersects:
            inside = not inside

        j = i

    return inside


def dashboard_point_in_polygon(polygon, longitude, latitude):
    """Check polygon membership while respecting interior holes."""

    if not polygon:
        return False

    inside_outer = dashboard_point_in_ring(
        polygon[0],
        longitude,
        latitude
    )

    if not inside_outer:
        return False

    inside_hole = any(
        dashboard_point_in_ring(
            ring,
            longitude,
            latitude
        )
        for ring in polygon[1:]
    )

    return not inside_hole



def _apply_gis_tools(map_obj, include_draw=True):
    """Attach GeoShield-style basemap switcher, fullscreen, measurement, and draw tools."""
    try:
        from folium.plugins import Draw, Fullscreen, MeasureControl

        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri WorldImagery",
            name="Satellite Imagery",
            overlay=False,
            control=True,
            show=True,
            max_zoom=20,
            max_native_zoom=19,
            detect_retina=True,
        ).add_to(map_obj)
        folium.TileLayer(
            tiles="OpenStreetMap",
            name="Street Map",
            overlay=False,
            control=True,
            show=False,
        ).add_to(map_obj)
        MeasureControl(
            position="topleft",
            primary_length_unit="kilometers",
            secondary_length_unit="meters",
            primary_area_unit="sqkilometers",
            secondary_area_unit="hectares",
        ).add_to(map_obj)

        if include_draw:
            Draw(
                export=False,
                position="topleft",
                draw_options={
                    "polyline": True,
                    "polygon": True,
                    "rectangle": True,
                    "circle": False,
                    "circlemarker": False,
                    "marker": True,
                },
            ).add_to(map_obj)

        folium.LayerControl(collapsed=True, position="topright").add_to(map_obj)
    except Exception:
        pass
    return map_obj

def _geojson_bounds(geojson_obj):
    """Return [[min_lat, min_lon], [max_lat, max_lon]] from a GeoJSON dict, or None."""
    lats, lons = [], []

    def _walk(coords):
        if not isinstance(coords, (list, tuple)) or not coords:
            return
        if isinstance(coords[0], (int, float)) and len(coords) >= 2:
            lons.append(float(coords[0]))
            lats.append(float(coords[1]))
        else:
            for item in coords:
                _walk(item)

    for feat in (geojson_obj or {}).get("features", []):
        geom = feat.get("geometry") or {}
        _walk(geom.get("coordinates"))

    if not lats or not lons:
        return None
    return [[min(lats), min(lons)], [max(lats), max(lons)]]

@st.cache_data(ttl=1800, show_spinner=False)
def _cached_env_analysis(latitude, longitude, start_date, end_date, county, cloud_percentage=30):
    indices = analyze_sentinel2_indices(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        county=county,
        cloud_percentage=cloud_percentage,
    )
    layers = get_sentinel2_map_layers(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        county=county,
        cloud_percentage=cloud_percentage,
    )
    if layers.get("image_count", 0) == 0:
        return indices, layers, None
    temp = get_land_surface_temperature(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        county=county,
    )
    return indices, layers, temp

if page == "Dashboard":

    # --------------------------------------------------------
    # 1. DASHBOARD DATA
    # --------------------------------------------------------

    satellite_results = st.session_state.get("satellite_results")
    environmental_results = st.session_state.get("environmental_results")
    urban_results = st.session_state.get("urban_results")
    agricultural_results = st.session_state.get("agricultural_results")
    rainfall_results = st.session_state.get("rainfall_results")

    satellite_layer_data = {}

    if isinstance(satellite_results, dict):
        satellite_layer_data = satellite_results.get(
            "layer_data",
            {}
        )

    if not isinstance(satellite_layer_data, dict):
        satellite_layer_data = {}

    image_count = satellite_layer_data.get("image_count")

    if image_count is None:
        image_count_display = "Not loaded"
    else:
        try:
            image_count_display = f"{int(image_count):,}"
        except (ValueError, TypeError):
            image_count_display = str(image_count)

    connection_status = (
        "Connected"
        if st.session_state.get("gee_connected", False)
        else "Not connected"
    )

    analysis_timestamps = []

    for result in [
        satellite_results,
        environmental_results,
        urban_results,
        agricultural_results,
        rainfall_results
    ]:

        if isinstance(result, dict):

            timestamp = result.get("analysis_timestamp")

            if timestamp:
                analysis_timestamps.append(str(timestamp))

    if analysis_timestamps:

        latest_analysis = max(analysis_timestamps)

        try:
            last_analysis_display = datetime.fromisoformat(
                latest_analysis
            ).strftime("%d %b %Y, %H:%M")
        except (ValueError, TypeError):
            last_analysis_display = latest_analysis

    elif st.session_state.get("last_analysis_date"):

        last_analysis_display = str(
            st.session_state.last_analysis_date
        )

    else:
        last_analysis_display = "No analysis yet"

    # --------------------------------------------------------
    # 2. DASHBOARD PAGE HEADING
    # --------------------------------------------------------

    show_page_heading(
        "TerraLens AI Dashboard",
        "Your national geospatial intelligence command centre "
        "for monitoring Kenya's landscapes, environment and "
        "geographical patterns."
    )
    # TERRALENS_CMD_BAR_V1
    st.markdown("""
    <style>
    .tl-cmd-strip {
        display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center;
        padding: 0.45rem 0.7rem; margin: 0.25rem 0 0.65rem 0;
        background: linear-gradient(90deg, rgba(13,27,42,0.92), rgba(20,40,60,0.88));
        border: 1px solid rgba(45,212,191,0.22); border-radius: 8px;
        font-size: 0.8rem; color: #cbd5e1;
    }
    .tl-cmd-chip { padding: 0.15rem 0.5rem; border-radius: 999px; background: rgba(15,23,42,0.75); border: 1px solid rgba(148,163,184,0.22); }
    .tl-cmd-chip strong { color: #5eead4; font-weight: 600; }
    </style>
    """, unsafe_allow_html=True)
    cmd_c1, cmd_c2, cmd_c3, cmd_c4 = st.columns([1.3, 1.4, 1.3, 0.8])
    cmd_c1.markdown(f"<div class='tl-cmd-strip'><span class='tl-cmd-chip'>GEE: <strong>{connection_status}</strong></span></div>", unsafe_allow_html=True)
    cmd_c2.markdown(f"<div class='tl-cmd-strip'><span class='tl-cmd-chip'>Last Run: <strong>{last_analysis_display}</strong></span></div>", unsafe_allow_html=True)
    cmd_c3.markdown(f"<div class='tl-cmd-strip'><span class='tl-cmd-chip'>Scenes: <strong>{image_count_display}</strong></span></div>", unsafe_allow_html=True)
    if cmd_c4.button("Refresh", key="dash_cmd_refresh", use_container_width=True):
        st.rerun()

    # --------------------------------------------------------
    # 3. DASHBOARD HERO BANNER
    # --------------------------------------------------------

    hero_html = f"""
    <div style="
        background:
            radial-gradient(
                circle at 85% 15%,
                rgba(20,184,166,0.22),
                transparent 35%
            ),
            linear-gradient(
                115deg,
                #0b1d32 0%,
                #123b50 55%,
                #075b61 100%
            );
        border: 1px solid rgba(103,232,249,0.28);
        border-radius: 18px;
        padding: 27px 29px;
        margin: 8px 0 22px 0;
        color: #f0f9ff;
    ">

        <div style="
            color: #67e8f9;
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 2.2px;
        ">
            NATIONAL GEOSPATIAL INTELLIGENCE PLATFORM
        </div>

        <h2 style="
            color: #f0f9ff;
            font-size: 29px;
            font-weight: 800;
            margin: 13px 0 9px 0;
        ">
            Seeing Kenya Through Geospatial Intelligence
        </h2>

        <p style="
            color: #c5dceb;
            font-size: 14px;
            line-height: 1.8;
            max-width: 850px;
            margin-bottom: 18px;
        ">
            Integrating satellite observations, environmental
            monitoring, rainfall analysis and geographical
            intelligence into one interactive platform.
        </p>

        <div style="
            display: flex;
            flex-wrap: wrap;
            gap: 9px;
        ">

            <span style="
                background: rgba(20,184,166,0.17);
                border: 1px solid rgba(45,212,191,0.25);
                padding: 7px 12px;
                border-radius: 20px;
                color: #99f6e4;
                font-size: 12px;
                font-weight: 700;
            ">
                Study Area: {(f"{st.session_state.get('selected_subcounty')}, {selected_area}" if (st.session_state.get('selected_subcounty') and st.session_state.get('selected_subcounty') != 'All sub-counties' and selected_area != 'All Kenya') else selected_area)}
            </span>

            <span style="
                background: rgba(14,165,233,0.15);
                border: 1px solid rgba(56,189,248,0.25);
                padding: 7px 12px;
                border-radius: 20px;
                color: #bae6fd;
                font-size: 12px;
                font-weight: 700;
            ">
                Kenya National Coverage
            </span>

            <span style="
                background: rgba(100,116,139,0.20);
                border: 1px solid rgba(148,163,184,0.25);
                padding: 7px 12px;
                border-radius: 20px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 700;
            ">
                Earth Engine: {connection_status}
            </span>

        </div>
    </div>
    """

    st.html(hero_html)

    # --------------------------------------------------------
    # 4. NATIONAL INTELLIGENCE OVERVIEW
    # --------------------------------------------------------

    st.markdown("### National Intelligence Overview")

    metric1, metric2, metric3, metric4 = st.columns(4)

    with metric1:
        st.metric(
            "Study Area",
            selected_area,
            help="Currently selected geographical study area."
        )

    with metric2:
        st.metric(
            "Earth Engine",
            connection_status,
            help="Google Earth Engine connection status."
        )

    with metric3:
        st.metric(
            "Satellite Images",
            image_count_display,
            help="Images returned by the latest loaded satellite analysis."
        )

    with metric4:
        st.metric(
            "Last Analysis",
            last_analysis_display,
            help="Most recent recorded analysis timestamp."
        )

    st.divider()

    # TERRALENS_COUNTY_QUICKSELECT_V1
    try:
        _qs_fc, _ = load_kenya_boundaries()
        _qs_feats = (_qs_fc or {}).get("features", []) if isinstance(_qs_fc, dict) else []
        _qs_counties = sorted({
            (f.get("properties") or {}).get("COUNTY") or (f.get("properties") or {}).get("county")
            for f in _qs_feats
            if isinstance(f, dict)
        } - {None, ""})
    except Exception:
        _qs_counties = []
    if _qs_counties:
        _qs_c1, _qs_c2, _qs_c3 = st.columns([2.4, 1.0, 1.6])
        _qs_opts = ["National (All 47 Counties)"] + _qs_counties
        _qs_area = st.session_state.get("selected_study_area") or selected_county
        _qs_curr = _qs_area if _qs_area in _qs_counties else "National (All 47 Counties)"
        if "dash_county_quickselect" not in st.session_state or st.session_state["dash_county_quickselect"] not in _qs_opts:
            st.session_state["dash_county_quickselect"] = _qs_curr
        _qs_pick = _qs_c1.selectbox(
            "Quick-select county",
            options=_qs_opts,
            key="dash_county_quickselect",
        )
        if _qs_c2.button("Reset to National", key="dash_reset_national", use_container_width=True):
            reset_to_national()
            selected_county = None
            selected_sub_county = None
            selected_area = "All Kenya"
            st.rerun()
        elif _qs_pick != "National (All 47 Counties)" and _qs_pick != selected_county:
            st.session_state["selected_county"] = _qs_pick
            st.session_state["selected_study_area"] = _qs_pick
            st.session_state["selected_sub_county"] = None
            selected_county = _qs_pick
            selected_sub_county = None
            selected_area = _qs_pick
            st.rerun()
        _qs_c3.caption(f"Boundaries: {len(_qs_counties)} counties | 1,450 wards")

    # --------------------------------------------------------
    # 5. MAIN COMMAND CENTRE LAYOUT
    # --------------------------------------------------------

    map_column, intelligence_column = st.columns(
        [2.15, 1],
        gap="large"
    )

    # --------------------------------------------------------
    # 6. CENTRAL GEOSPATIAL COMMAND MAP
    # --------------------------------------------------------

    with map_column:

        with st.container(border=True):

            st.markdown("### Geospatial Command Map")

            st.caption(
                "Interactive geographical overview of Kenya. "
                "Select counties and sub-counties directly on the map."
            )

            dashboard_map = create_base_map(
                latitude=selected_latitude,
                longitude=selected_longitude,
                zoom=selected_zoom
            )

            # ------------------------------------------------
            # ADMINISTRATIVE BOUNDARIES
            # ------------------------------------------------

            add_administrative_boundaries(
                map_object=dashboard_map,
                county=selected_county,
                sub_county=selected_sub_county,
                show_counties=True,
                show_subcounties=True,
                show_wards=True
            )

            # ------------------------------------------------
            # DISPLAY INTERACTIVE MAP
            # ------------------------------------------------

            try:
                try:
                    add_reference_landmarks_layer(
                        dashboard_map,
                        county=st.session_state.get("selected_county"),
                        subcounty=st.session_state.get("selected_subcounty"),
                        show=False,
                        split_groups=True,
                    )
                except Exception:
                    pass
                try:
                    import folium as _tl_folium
                    if not any(isinstance(v, _tl_folium.LayerControl) for v in dashboard_map._children.values()):
                        _tl_folium.LayerControl(position="topright", collapsed=True).add_to(dashboard_map)
                except Exception:
                    pass
                try:
                    from folium.plugins import Fullscreen as _TlFullscreen
                    if not any(isinstance(c, _TlFullscreen) for c in dashboard_map._children.values()):
                        _TlFullscreen(
                            position="topleft",
                            title="View map in fullscreen",
                            title_cancel="Exit fullscreen",
                            force_separate_button=True,
                        ).add_to(dashboard_map)
                except Exception:
                    pass
                _dash_sig = f"{st.session_state.get('selected_county')}|{st.session_state.get('selected_subcounty')}|{st.session_state.get('selected_satellite_layer')}"
                st.session_state["_tl_last_dash_sig"] = _dash_sig
                dashboard_map_data = st_folium(
                    dashboard_map,
                    use_container_width=True,
                    height=620,
                    returned_objects=["last_object_clicked", "last_clicked"],
                    key="dashboard_geospatial_map"
                )
            except Exception as _map_err:
                dashboard_map_data = None
                st.warning(f"Map canvas fallback: {_map_err}")
            _telemetry_boundaries = load_kenya_boundaries()[0] if bool(st.session_state.get("gee_connected")) else None
            _telemetry_polys = len(_telemetry_boundaries.get("features", [])) if isinstance(_telemetry_boundaries, dict) else 0
            if st.session_state.get("show_click_debug", False):
                st.caption(
                    f"Map telemetry: polys={_telemetry_polys} | "
                    f"clicked={(dashboard_map_data or {}).get('last_clicked')} | "
                    f"obj={(dashboard_map_data or {}).get('last_object_clicked')} | "
                    f"county={st.session_state.get('selected_county')}"
            )

            # ------------------------------------------------
            # MAP LEGEND
            # ------------------------------------------------

            st.markdown("**MAP LEGEND**")

            legend_col1, legend_col2, legend_col3 = st.columns(3)

            with legend_col1:
                st.markdown("🔵 **Selected county**")

            with legend_col2:
                st.markdown("⚪ **Other counties**")

            with legend_col3:
                st.markdown("🟡 **Hover highlight**")

            st.caption(
                "Click a county to select it. Once a county is selected, "
                "click one of its sub-counties to explore it."
            )

    # --------------------------------------------------------
    # 7. LOAD ADMINISTRATIVE BOUNDARIES FOR CLICK IDENTIFICATION
    # --------------------------------------------------------

    boundary_data, boundary_error = load_kenya_boundaries()

    filtered_boundary_data = {
        "type": "FeatureCollection",
        "features": []
    }

    if isinstance(boundary_data, dict):

        for feature in boundary_data.get("features", []):

            geometry = feature.get("geometry", {})

            if (
                isinstance(geometry, dict)
                and geometry.get("type") in ("Polygon", "MultiPolygon")
                and geometry.get("coordinates")
            ):
                filtered_boundary_data["features"].append(feature)

    subcounty_boundary_data = None

    filtered_subcounty_data = {
        "type": "FeatureCollection",
        "features": []
    }

    if selected_county is not None:

        subcounty_boundary_data, subcounty_error = (
            load_kenya_subcounty_boundaries(selected_county)
        )

        if isinstance(subcounty_boundary_data, dict):

            for feature in subcounty_boundary_data.get("features", []):

                geometry = feature.get("geometry", {})

                if (
                    isinstance(geometry, dict)
                    and geometry.get("type") in ("Polygon", "MultiPolygon")
                    and geometry.get("coordinates")
                ):
                    filtered_subcounty_data["features"].append(feature)

    # --------------------------------------------------------
    # 8. IDENTIFY COUNTY AND SUB-COUNTY FROM MAP CLICK
    # --------------------------------------------------------

    _raw_clicked = None
    if isinstance(dashboard_map_data, dict):
        if isinstance(dashboard_map_data.get("last_object_clicked"), dict):
            _raw_clicked = dashboard_map_data["last_object_clicked"]
        elif isinstance(dashboard_map_data.get("last_clicked"), dict):
            _raw_clicked = dashboard_map_data["last_clicked"]

    if (
        isinstance(_raw_clicked, dict)
        and isinstance(boundary_data, dict)
    ):

        clicked_point = _raw_clicked

        if "lat" in clicked_point and "lng" in clicked_point:

            clicked_lat = float(clicked_point["lat"])
            clicked_lng = float(clicked_point["lng"])

            click_key = (
                round(clicked_lat, 6),
                round(clicked_lng, 6)
            )

            previous_click = st.session_state.get(
                "dashboard_last_processed_click"
            )

            if click_key != previous_click:
                _matched_area = False

                # --------------------------------------------
                # IDENTIFY SUB-COUNTY FIRST
                # --------------------------------------------

                clicked_subcounty = None

                if (
                    selected_county is not None
                    and isinstance(filtered_subcounty_data, dict)
                ):

                    for feature in filtered_subcounty_data["features"]:

                        geometry = feature.get("geometry", {})
                        geometry_type = geometry.get("type")
                        coordinates = geometry.get("coordinates", [])

                        if geometry_type == "Polygon":
                            polygons = [coordinates]

                        elif geometry_type == "MultiPolygon":
                            polygons = coordinates

                        else:
                            continue

                        for polygon in polygons:

                            if dashboard_point_in_polygon(
                                polygon,
                                clicked_lng,
                                clicked_lat
                            ):

                                clicked_subcounty = (
                                    feature.get("properties", {})
                                    .get("GAUL2_NAME")
                                )

                                break

                        if clicked_subcounty:
                            break

                if (
                    clicked_subcounty
                    and clicked_subcounty != selected_sub_county
                ):

                    st.session_state.selected_sub_county = (
                        clicked_subcounty
                    )

                    st.rerun()

                # --------------------------------------------
                # IDENTIFY COUNTY
                # --------------------------------------------

                clicked_county = None

                for feature in filtered_boundary_data["features"]:

                    geometry = feature.get("geometry", {})
                    geometry_type = geometry.get("type")
                    coordinates = geometry.get("coordinates", [])

                    if geometry_type == "Polygon":
                        polygons = [coordinates]

                    elif geometry_type == "MultiPolygon":
                        polygons = coordinates

                    else:
                        continue

                    for polygon in polygons:

                        if dashboard_point_in_polygon(
                            polygon,
                            clicked_lng,
                            clicked_lat
                        ):

                            props = feature.get("properties", {}) or {}
                            clicked_county = (
                                props.get("GAUL1_NAME")
                                or props.get("COUNTY")
                                or props.get("county")
                                or props.get("NAME_1")
                                or props.get("name")
                            )

                            break

                    if clicked_county:
                        break

                # Fallback: if ray-casting missed (common on small/simplified polygons like Nairobi),
                # pick the county whose geometry bounding-box center is closest to the click.
                if not clicked_county and filtered_boundary_data.get("features"):
                    _best_name, _best_dist = None, float("inf")
                    for _feat in filtered_boundary_data["features"]:
                        _geom = _feat.get("geometry") or {}
                        _coords = _geom.get("coordinates") or []
                        _pts = []
                        def _collect(node):
                            if isinstance(node, (list, tuple)) and len(node) >= 2 and isinstance(node[0], (int, float)):
                                _pts.append((float(node[0]), float(node[1])))
                            elif isinstance(node, (list, tuple)):
                                for _child in node:
                                    _collect(_child)
                        _collect(_coords)
                        if not _pts:
                            continue
                        _lons = [pt[0] for pt in _pts]
                        _lats = [pt[1] for pt in _pts]
                        _cx = (min(_lons) + max(_lons)) / 2.0
                        _cy = (min(_lats) + max(_lats)) / 2.0
                        _d = (clicked_lng - _cx) ** 2 + (clicked_lat - _cy) ** 2
                        if _d < _best_dist:
                            _props = _feat.get("properties") or {}
                            _cand = (
                                _props.get("GAUL1_NAME")
                                or _props.get("COUNTY")
                                or _props.get("county")
                                or _props.get("NAME_1")
                                or _props.get("name")
                            )
                            if _cand:
                                _best_dist, _best_name = _d, _cand
                    # Only accept nearest-center fallback within ~0.35 deg (~38 km) so off-map clicks do not jump
                    if _best_name and _best_dist <= 0.04:
                        clicked_county = _best_name

                st.session_state["dashboard_last_processed_click"] = click_key

                current_county = st.session_state.get("selected_county")
                if clicked_county and clicked_county != current_county:
                    st.session_state["selected_county"] = clicked_county
                    st.session_state["selected_study_area"] = clicked_county
                    st.session_state["_last_synced_study_area"] = clicked_county
                    st.session_state["selected_sub_county"] = None
                    st.session_state.pop("dash_county_quickselect", None)
                    st.rerun()

                # --------------------------------------------
                # CLEAR SUB-COUNTY WHEN CLICKING ELSEWHERE
                # WITHIN THE SELECTED COUNTY
                # --------------------------------------------

                elif (
                    clicked_county == selected_county
                    and selected_sub_county is not None
                ):

                    st.session_state.selected_sub_county = None

                    st.rerun()

    # --------------------------------------------------------
    # TERRALENS_CLICK_DEBUG_V1
    if st.session_state.get("show_click_debug", False):
        with st.expander("Click Debug (temporary)", expanded=False):
            st.write({
                "raw_last_object_clicked": (dashboard_map_data or {}).get("last_object_clicked") if isinstance(dashboard_map_data, dict) else None,
                "raw_last_clicked": (dashboard_map_data or {}).get("last_clicked") if isinstance(dashboard_map_data, dict) else None,
                "selected_county": st.session_state.get("selected_county"),
                "selected_study_area": st.session_state.get("selected_study_area"),
                "selected_sub_county": st.session_state.get("selected_sub_county"),
                "last_processed_click": st.session_state.get("dashboard_last_processed_click"),
                "quickselect_val": st.session_state.get("dash_county_quickselect"),
            })

    # 9. SELECTED AREA INTELLIGENCE PANEL
    # --------------------------------------------------------

    with intelligence_column:

        with st.container(border=True):

            st.markdown("### Selected Area Intelligence")

            _panel_county = st.session_state.get("selected_county")
            _panel_sub = st.session_state.get("selected_sub_county")
            _panel_area = (
                f"{_panel_sub}, {_panel_county}" if (_panel_county and _panel_sub)
                else (_panel_county or st.session_state.get("selected_study_area") or selected_area)
            )
            st.markdown(f"## 📍 {_panel_area}")
            if st.session_state.get("selected_county") or st.session_state.get("selected_study_area", "All Kenya") != "All Kenya":
                _reset_col, _clear_col = st.columns(2, gap="small")
                with _reset_col:
                    if st.button("Reset to National", key="dock_reset_national", use_container_width=True):
                        reset_to_national()
                        st.rerun()
                with _clear_col:
                    if st.button("Clear Cached Screening", key="dock_clear_cached_screening", use_container_width=True):
                        for _k in ("drought_results", "flood_results", "hotspot_results", "multi_hazard_results", "exposure_results", "_hazard_guard_msg", "_last_screening_sec"):
                            st.session_state.pop(_k, None)
                        st.rerun()
            st.success("Active study area")

            _eff_county = _panel_county if "_panel_county" in locals() else selected_county
            _eff_sub = _panel_sub if "_panel_sub" in locals() else selected_sub_county
            if _eff_county is None:

                st.caption(
                    "National geographical coverage is currently selected."
                )

            elif _eff_sub is None:

                st.caption(
                    f"County-level analysis: {_eff_county}"
                )

            else:

                st.caption(
                    f"Sub-county: {_eff_sub} | "
                    f"County: {_eff_county}"
                )

            # TERRALENS_DOCK_METRICS_V1
            dk1, dk2 = st.columns(2)
            dk1.metric("GEE Status", connection_status)
            dk2.metric("Scenes", image_count_display)
            st.caption(f"Last analysis: {last_analysis_display}")

            from datetime import datetime, timezone as _tz
            def _cache_engine_result(state_key, payload, county=None):
                if not isinstance(payload, dict):
                    return
                record = dict(payload)
                if county and not record.get("county"):
                    record["county"] = county
                record.setdefault("_cached_at_utc", datetime.now(_tz.utc).isoformat(timespec="seconds"))
                st.session_state[state_key] = record
            # TERRALENS_RUN_HAZARD_SCREENING_V1
            import drought_engine as _de
            import flood_engine as _fe
            import hotspot_engine as _he
            import exposure_engine as _ee
            from datetime import date, timedelta

            _county_norm = str(_eff_county or "").strip()
            _is_national_scope = (not _county_norm) or (_county_norm.casefold() in {"all kenya", "national", "kenya"})
            _target_county = "National" if _is_national_scope else _county_norm
            if st.button("Run Hazard Screening", key="dock_run_hazard_screening", use_container_width=True):
                _end_d = date.today()
                _start_d = _end_d - timedelta(days=90)
                _s_iso, _e_iso = _start_d.isoformat(), _end_d.isoformat()
                _d_res = None
                _f_res = None
                if not _is_national_scope:
                    import time as _t
                    _t0 = _t.perf_counter()
                    with st.status(f"Screening {_county_norm}...", expanded=True) as _status:
                        _status.write("1/4 Running drought assessment...")
                        try:
                            _d_res = _de.assess_county_drought(_county_norm, _s_iso, _e_iso)
                        except Exception as _exc:
                            _d_res = {"county": _county_norm, "start_date": _s_iso, "end_date": _e_iso, "status": "Insufficient Data", "drought_score": None, "severity": "Insufficient Data", "primary_driver": f"Engine error: {_exc}"}
                        _status.write("2/4 Running flood assessment...")
                        try:
                            _f_res = _fe.assess_area_flood(county=_county_norm, sub_county=_eff_sub, start_date=_s_iso, end_date=_e_iso)
                        except Exception as _exc:
                            _f_res = {"county": _county_norm, "start_date": _s_iso, "end_date": _e_iso, "status": "Insufficient Data", "flood_score": None, "severity": "Insufficient Data", "primary_driver": f"Engine error: {_exc}"}
                        _cache_engine_result("drought_results", _d_res, county=_county_norm)
                        _cache_engine_result("flood_results", _f_res, county=_county_norm)
                        _d_rows = [_d_res] if isinstance(_d_res, dict) else []
                        _f_rows = [_f_res] if isinstance(_f_res, dict) else []
                        _status.write("3/4 Ranking multi-hazard hotspots...")
                        try:
                            _mh_res = _he.rank_multi_hazard_hotspots(_d_rows, _f_rows, admin_level="county")
                            _mh_res["county"] = _county_norm
                            _cache_engine_result("hotspot_results", _mh_res, county=_county_norm)
                            _cache_engine_result("multi_hazard_results", _mh_res, county=_county_norm)
                        except Exception as _exc:
                            _cache_engine_result("hotspot_results", {"county": _county_norm, "sub_county": _eff_sub, "start_date": _s_iso, "end_date": _e_iso, "status": "Insufficient Data", "missing_data": True, "primary_driver": str(_exc)}, county=_county_norm)
                        _status.write("4/4 Assessing infrastructure exposure...")
                        try:
                            _ex_res = _ee.assess_infrastructure_exposure(_d_rows, _f_rows, admin_level="county", assets_source=None)
                            _ex_res["county"] = _county_norm
                            _ex_res["sub_county"] = _eff_sub
                            _cache_engine_result("exposure_results", _ex_res, county=_county_norm)
                        except Exception as _exc:
                            _cache_engine_result("exposure_results", {"county": _county_norm, "sub_county": _eff_sub, "start_date": _s_iso, "end_date": _e_iso, "status": "Insufficient Data", "missing_data": True, "has_asset_inventory": False, "primary_driver": str(_exc)}, county=_county_norm)
                        _elapsed = _t.perf_counter() - _t0
                        st.session_state["_last_screening_sec"] = round(_elapsed, 1)
                        _status.update(label=f"Completed {_county_norm} in {_elapsed:.1f}s", state="complete", expanded=False)
                    st.rerun()
                else:
                    st.session_state["_hazard_guard_msg"] = "Select a county on the map or quick-select first to run county-scoped hazard screening."
            if st.session_state.get("_hazard_guard_msg") and _is_national_scope:
                st.info(st.session_state["_hazard_guard_msg"])

            # TERRALENS_CACHE_ENGINE_RESULT_V1
            from datetime import datetime, timezone
            # TERRALENS_LIVE_INTEL_STRIP_V1
            st.markdown("""
            <style>
            .tl-intel-wrap { margin-top: 0.35rem; margin-bottom: 0.5rem; }
            .tl-intel-head { display:flex; justify-content:space-between; align-items:center; gap:0.5rem; flex-wrap:wrap; margin-bottom:0.55rem; font-size:0.78rem; color:#9fb3c8; }
            .tl-intel-grid { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:0.65rem; }
            .tl-card { background:rgba(10, 34, 48, 0.72); border:1px solid rgba(56, 189, 248, 0.22); border-radius:12px; padding:0.75rem 0.8rem; display:flex; flex-direction:column; justify-content:space-between; min-height:118px; }
            .tl-card-title { font-size:0.78rem; font-weight:600; color:#cbd5e1; letter-spacing:0.01em; line-height:1.25; }
            .tl-card-val { font-size:1.05rem; font-weight:700; color:#f8fafc; line-height:1.2; margin:0.3rem 0 0.35rem; overflow-wrap:anywhere;  white-space:nowrap; }
            .tl-badge { display:inline-flex; align-items:center; gap:0.25rem; padding:0.16rem 0.5rem; border-radius:999px; font-size:0.7rem; font-weight:600; width:fit-content; white-space:nowrap; }
            .tl-badge-ok { background:rgba(16, 185, 129, 0.16); color:#6ee7b7; border:1px solid rgba(16, 185, 129, 0.35); }
            .tl-badge-warn { background:rgba(245, 158, 11, 0.16); color:#fcd34d; border:1px solid rgba(245, 158, 11, 0.35); }
            .tl-badge-muted { background:rgba(148, 163, 184, 0.16); color:#cbd5e1; border:1px solid rgba(148, 163, 184, 0.3); }
            .tl-card-meta { margin-top:0.45rem; font-size:0.72rem; color:#94a3b8; line-height:1.35; }
            </style>
            """, unsafe_allow_html=True)
            def _tl_norm_county(val):
                return str(val or "").strip().casefold()
            def _tl_fmt_num(val, suffix=""):
                if val is None or isinstance(val, bool):
                    return "?"
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    return str(val)
                return f"{num:.1f}{suffix}"
            def _tl_badge_class(label):
                low = str(label or "").casefold()
                if any(k in low for k in ("stale", "insufficient", "missing", "no asset", "error", "high", "severe", "critical")):
                    return "tl-badge-warn"
                if any(k in low for k in ("not yet", "partial", "none")):
                    return "tl-badge-muted"
                return "tl-badge-ok"
            def _tl_card_state(rec, active_county, active_sub=None):
                if not isinstance(rec, dict) or not rec:
                    return "Not Yet Analysed", "tl-badge-muted", "Run screening to populate"
                rec_county = str(rec.get("county") or "").strip()
                rec_sub = str(rec.get("sub_county") or "").strip()
                stale = bool(active_county and rec_county and _tl_norm_county(rec_county) != _tl_norm_county(active_county))
                sub_drift = bool(not stale and active_sub and rec_sub and _tl_norm_county(rec_sub) != _tl_norm_county(active_sub))
                status = str(rec.get("status") or rec.get("severity") or "Available").strip()
                fetched_at = str(rec.get("cached_at") or rec.get("timestamp") or "").strip()
                age_note = f"Cached {fetched_at[:16].replace('T', ' ')} UTC" if fetched_at else ""
                if stale:
                    return f"Stale ({rec_county})", "tl-badge-warn", f"Cached for {rec_county}"
                if sub_drift:
                    return f"Scope Drift ({rec_sub})", "tl-badge-warn", f"Sub-county cached: {rec_sub}"
                if rec.get("missing_data") or status.casefold() in ("insufficient data", "missing"):
                    return "Missing Data", "tl-badge-warn", str(rec.get("primary_driver") or age_note or "No valid observations")
                regime_counts = rec.get("regime_counts") if isinstance(rec.get("regime_counts"), dict) else None
                if regime_counts is not None:
                    insuff = int(regime_counts.get("Partial / Insufficient Data") or 0)
                    assessed = int(rec.get("counties_assessed") or 0)
                    hotspots = int(regime_counts.get("Compound Hotspot") or 0)
                    watch = int(regime_counts.get("Watch") or 0)
                    if insuff > 0 and assessed == 0 and hotspots == 0 and watch == 0:
                        return "Insufficient Data", "tl-badge-warn", age_note or "All screened counties insufficient"
                    if insuff > 0:
                        return "Partial Data", "tl-badge-warn", age_note or f"{insuff} insufficient"
                counties_insuff = int(rec.get("counties_insufficient") or 0)
                counties_assessed = int(rec.get("counties_assessed") or 0)
                if counties_insuff > 0 and counties_assessed == 0:
                    return "Insufficient Data", "tl-badge-warn", age_note or "No assessed counties"
                if counties_insuff > 0:
                    return "Partial Data", "tl-badge-warn", age_note or f"{counties_insuff} insufficient"
                return status, _tl_badge_class(status), age_note
            _tl_active = _eff_county if not _is_national_scope else None
            _tl_d = st.session_state.get("drought_results")
            _tl_f = st.session_state.get("flood_results")
            _tl_mh = st.session_state.get("multi_hazard_results") or st.session_state.get("hotspot_results")
            _tl_ex = st.session_state.get("exposure_results")
            _d_status, _d_cls, _d_stale_note = _tl_card_state(_tl_d, _tl_active, _eff_sub)
            _f_status, _f_cls, _f_stale_note = _tl_card_state(_tl_f, _tl_active, _eff_sub)
            _mh_status, _mh_cls, _mh_stale_note = _tl_card_state(_tl_mh, _tl_active, _eff_sub)
            _ex_status, _ex_cls, _ex_stale_note = _tl_card_state(_tl_ex, _tl_active, _eff_sub)
            _d_val = _tl_fmt_num(_tl_d.get("drought_score") if isinstance(_tl_d, dict) else None)
            _f_val = _tl_fmt_num(_tl_f.get("flood_score") if isinstance(_tl_f, dict) else None)
            _mh_locs = len((_tl_mh or {}).get("ranked_locations") or []) if isinstance(_tl_mh, dict) else 0
            _mh_val = f"{_mh_locs} {'county' if _mh_locs == 1 else 'counties'}" if isinstance(_tl_mh, dict) else "?"
            _ex_counts = (_tl_ex or {}).get("asset_counts_total") if isinstance(_tl_ex, dict) else None
            _ex_has_inv = bool((_tl_ex or {}).get("has_asset_inventory")) if isinstance(_tl_ex, dict) else False
            if isinstance(_ex_counts, dict) and _ex_has_inv:
                _ex_total = sum(int(v or 0) for v in _ex_counts.values())
                _ex_val = f"{_ex_total} {'asset' if _ex_total == 1 else 'assets'}"
                _ex_badge = _ex_status
                _ex_cls = _tl_badge_class(_ex_badge)
            else:
                _ex_val = "No Assets"
                if isinstance(_tl_ex, dict) and (_ex_status.startswith("Stale") or _ex_status.startswith("Scope Drift") or _ex_status == "Missing Data"):
                    _ex_badge = _ex_status
                    _ex_cls = "tl-badge-warn"
                else:
                    _ex_badge = "No Inventory" if isinstance(_tl_ex, dict) else "Not Yet Analysed"
                    _ex_cls = "tl-badge-warn" if isinstance(_tl_ex, dict) else "tl-badge-muted"
            _d_period = f"{(_tl_d or {}).get('start_date', '?')} to {(_tl_d or {}).get('end_date', '?')}" if isinstance(_tl_d, dict) else "No period cached"
            _f_period = f"{(_tl_f or {}).get('start_date', '?')} to {(_tl_f or {}).get('end_date', '?')}" if isinstance(_tl_f, dict) else "No period cached"
            _mh_counts = (_tl_mh or {}).get("regime_counts") or {} if isinstance(_tl_mh, dict) else {}
            _mh_meta = f"Hotspot {_mh_counts.get('Compound Hotspot', 0)} | Watch {_mh_counts.get('Watch', 0)} | Insuff {_mh_counts.get('Partial / Insufficient Data', 0)}" if isinstance(_tl_mh, dict) else "Awaiting screening"
            _ex_meta = "Upload asset inventory to score exposure" if not _ex_has_inv else f"Assessed: {(_tl_ex or {}).get('locations_assessed', 0)}"
            _last_sec = st.session_state.get("_last_screening_sec")
            _timing_txt = f" ? Last run {_last_sec}s" if _last_sec is not None else ""
            _scope_txt = _tl_active or "All Kenya (National)"
            st.markdown(f"""
            <div class='tl-intel-wrap'>
              <div class='tl-intel-head'><span><strong>Live Intelligence Summary</strong> &middot; {_scope_txt}</span><span>{_timing_txt.lstrip(' ? ')}</span></div>
              <div class='tl-intel-grid'>
                <div class='tl-card'><div><div class='tl-card-title'>Drought Risk</div><div class='tl-card-val'>{_d_val}</div><span class='tl-badge {_d_cls}'>{_d_status}</span></div><div class='tl-card-meta'>{_d_stale_note or _d_period}</div></div>
                <div class='tl-card'><div><div class='tl-card-title'>Flood Risk</div><div class='tl-card-val'>{_f_val}</div><span class='tl-badge {_f_cls}'>{_f_status}</span></div><div class='tl-card-meta'>{_f_stale_note or _f_period}</div></div>
                <div class='tl-card'><div><div class='tl-card-title'>Multi-Hazard</div><div class='tl-card-val'>{_mh_val}</div><span class='tl-badge {_mh_cls}'>{_mh_status}</span></div><div class='tl-card-meta'>{_mh_stale_note or _mh_meta}</div></div>
                <div class='tl-card'><div><div class='tl-card-title'>Exposure</div><div class='tl-card-val'>{_ex_val}</div><span class='tl-badge {_ex_cls}'>{_ex_badge}</span></div><div class='tl-card-meta'>{_ex_stale_note or _ex_meta}</div></div>
              </div>
            </div>
            """, unsafe_allow_html=True)

            def _norm_area(val):
                return str(val or "").strip().casefold()

            def _intel_status(payload, target_county):
                if not isinstance(payload, dict) or not payload:
                    return ("Not Yet Analysed", None, None)
                rec_county = payload.get("county")
                if not isinstance(rec_county, str):
                    rec_county = payload.get("scope_county") if isinstance(payload.get("scope_county"), str) else None
                if target_county and rec_county and _norm_area(rec_county) != _norm_area(target_county):
                    return ("Stale Result", f"Cached for {rec_county}", payload)
                st_val = payload.get("status")
                if st_val == "Insufficient Data":
                    return ("Insufficient Data", payload.get("primary_driver") or "Insufficient valid observations", payload)
                if payload.get("counties_insufficient", 0) > 0 and payload.get("counties_assessed", 0) > 0:
                    return ("Partial Data", f"{payload.get('counties_assessed')} assessed, {payload.get('counties_insufficient')} insufficient", payload)
                return ("Available", st_val or "Assessed", payload)

            _d_state, _d_note, _d_rec = _intel_status(st.session_state.get("drought_results"), _eff_county)
            _f_state, _f_note, _f_rec = _intel_status(st.session_state.get("flood_results"), _eff_county)
            _mh_raw = st.session_state.get("multi_hazard_results") or st.session_state.get("hotspot_results")
            _mh_state, _mh_note, _mh_rec = _intel_status(_mh_raw, _eff_county)
            _ex_state, _ex_note, _ex_rec = _intel_status(st.session_state.get("exposure_results"), _eff_county)

            st.divider()

            st.markdown("### Intelligence Module Status")

            intelligence_modules = [
                ("\U0001F6F0\uFE0F", "Satellite Explorer", "satellite_results",
                 "Satellite observations and spectral indicators", "Satellite Explorer"),
                ("\U0001F327\uFE0F", "Rainfall Intelligence", "rainfall_results",
                 "Rainfall patterns and precipitation analysis", "Rainfall Intelligence"),
                ("\U0001F33F", "Environmental Intelligence", "environmental_results",
                 "Environmental monitoring and analysis", "Environmental Intelligence"),
                ("\U0001F3D9\uFE0F", "Urban Intelligence", "urban_results",
                 "Urban growth and built-up analysis", "Urban Intelligence"),
                ("\U0001F33E", "Agricultural Intelligence", "agricultural_results",
                 "Agricultural and vegetation analysis", "Agricultural Intelligence")
            ]

            for module_icon, module_name, result_key, module_description, page_name in intelligence_modules:

                module_result = st.session_state.get(result_key)
                results_available = (
                    isinstance(module_result, dict)
                    and bool(module_result)
                )

                with st.container(border=True):
                    status_col, details_col = st.columns([0.13, 0.87])

                    with status_col:
                        if results_available:
                            st.markdown(
                                "<h3 style='color:#34d399;'>&#9679;</h3>",
                                unsafe_allow_html=True
                            )
                        else:
                            st.markdown(
                                "<h3 style='color:#64748b;'>&#9675;</h3>",
                                unsafe_allow_html=True
                            )

                    with details_col:
                        st.markdown(f"**{module_icon} {module_name}**")
                        st.caption(module_description)

                        if results_available:
                            st.caption("Analysis results available")
                        else:
                            st.caption("Awaiting analysis")

                        st.button(
                            "Open module",
                            key=f"dashboard_open_{result_key}",
                            use_container_width=True,
                            on_click=navigate_to,
                            args=(page_name,)
                        )

            # --------------------------------------------------------
            # 10. QUICK ACCESS MODULES
            # --------------------------------------------------------
            st.divider()
            st.markdown("### Quick Access")
            st.caption(
                "Navigate directly to a TerraLens AI intelligence workspace."
            )

            quick_access_modules = [
                ("\U0001F6F0\uFE0F Satellite Explorer", "Satellite Explorer"),
                ("\U0001F327\uFE0F Rainfall Intelligence", "Rainfall Intelligence"),
                ("\U0001F33F Environmental Intelligence", "Environmental Intelligence"),
                ("\U0001F3D9\uFE0F Urban Intelligence", "Urban Intelligence"),
                ("\U0001F33E Agricultural Intelligence", "Agricultural Intelligence"),
                ("\U0001F916 AI Analysis Centre", "AI Analysis Centre")
            ]

            quick_columns = st.columns(3)

            for index, (button_label, page_name) in enumerate(quick_access_modules):
                with quick_columns[index % 3]:
                    st.button(
                        button_label,
                        key=f"dashboard_quick_{index}",
                        use_container_width=True,
                        on_click=navigate_to,
                        args=(page_name,)
                    )

    # TERRALENS_OVERVIEW_STRIP_V1
    st.divider()
    st.markdown("### Platform Readiness & Data Health")
    _module_keys = [
        ("Satellite", "satellite_results"),
        ("Rainfall", "rainfall_results"),
        ("Environmental", "environmental_results"),
        ("Urban", "urban_results"),
        ("Agricultural", "agricultural_results"),
    ]
    _ready_modules = [name for name, k in _module_keys if isinstance(st.session_state.get(k), dict) and bool(st.session_state.get(k))]
    ov1, ov2, ov3, ov4 = st.columns(4)
    ov1.metric("Active Scope", (f"{st.session_state.get('selected_subcounty')}, {selected_area}" if (st.session_state.get('selected_subcounty') and st.session_state.get('selected_subcounty') != 'All sub-counties' and selected_area != 'All Kenya') else selected_area))
    ov2.metric("Modules Ready", f"{len(_ready_modules)} / {len(_module_keys)}")
    ov3.metric("GEE Connection", connection_status)
    ov4.metric("Last Analysis", last_analysis_display)
    if _ready_modules:
        st.caption("Active session outputs: " + ", ".join(_ready_modules))
    else:
        st.caption("No module outputs cached yet in this session. Open a workspace above to run live analysis.")
    _mh_keys = ("hotspot_results", "multi_hazard_results", "drought_results", "flood_results", "exposure_results")
    _target_county = None if selected_area == "All Kenya" else selected_area
    _mh_states = {}
    _mh_dates = []
    for _k in _mh_keys:
        _payload = st.session_state.get(_k)
        _state, _note, _ = _intel_status(_payload, _target_county)
        _mh_states[_k] = (_state, _note)
        if isinstance(_payload, dict):
            _dt_val = (
                _payload.get("analysis_date")
                or _payload.get("end_date")
                or _payload.get("generated_at")
                or (_payload.get("assessment_window", {}) if isinstance(_payload.get("assessment_window"), dict) else {}).get("end_date")
            )
            if _dt_val and _state not in ("Not Yet Analysed", "Stale Result"):
                _mh_dates.append(f"{_k.replace('_results', '')}: {_dt_val}")
    _mh_ready = [
        k.replace("_results", "").replace("_", " ").title()
        for k in _mh_keys
        if _mh_states[k][0] in ("Available", "Partial Data")
    ]
    _mh_flagged = [
        f"{k.replace('_results', '').replace('_', ' ').title()} ({_mh_states[k][0]})"
        for k in _mh_keys
        if _mh_states[k][0] in ("Stale Result", "Insufficient Data")
    ]
    _mh_label = ", ".join(_mh_ready) if _mh_ready else "Not Yet Analysed (no aligned engine outputs)"
    _status_line = f"Hazard & Exposure Engines: {_mh_label} | Boundaries: 47 counties, 1,450 wards"
    if _mh_flagged:
        _status_line += " | Flagged: " + ", ".join(_mh_flagged)
    st.caption(_status_line)
    if _mh_dates:
        st.caption("Engine Dates: " + " ? ".join(_mh_dates))

    st.divider()

    st.caption(
        "TerraLens AI | Kenya National Geospatial Intelligence Platform | "
        "Powered by Google Earth Engine and satellite-derived datasets. "
        "Analysis availability depends on the selected datasets, "
        "observation periods and processing status."
    )


# ============================================================
# PART 4 — SATELLITE EXPLORER
# ============================================================

elif page == "Satellite Explorer":

    show_page_heading(
        "Satellite Explorer 🛰️",
        "Access and analyse multispectral satellite imagery "
        "using Google Earth Engine and Sentinel-2."
    )

    # --------------------------------------------------------
    # 1. CHECK EARTH ENGINE CONNECTION
    # --------------------------------------------------------

    if not st.session_state.gee_connected:

        st.warning(
            "Google Earth Engine is not connected. "
            "Use Connect to Earth Engine in the sidebar or check Connection details."
        )

        st.stop()

    # --------------------------------------------------------
    # 2. STUDY AREA INFORMATION
    # --------------------------------------------------------

    st.subheader("Satellite Study Configuration")

    area_col1, area_col2 = st.columns(2)

    with area_col1:

        st.info(
            f"**Selected study area:** {selected_area}"
        )

    with area_col2:

        st.info(
            "**Satellite source:** Sentinel-2 Surface "
            "Reflectance Harmonized"
        )

    st.divider()

    # --------------------------------------------------------
    # 3. DATE AND CLOUD FILTER SETTINGS
    # --------------------------------------------------------

    st.subheader("Observation Parameters")

    observation_mode = st.radio(
        "Observation mode",
        [
            "Latest available observations",
            "Custom date range"
        ],
        horizontal=True,
        key="satellite_observation_mode"
    )

    date_col1, date_col2, cloud_col = st.columns([1, 1, 1])

    if observation_mode == "Latest available observations":

        # Use the latest 60 calendar days, ending yesterday.
        end_date = latest_satellite_date
        start_date = end_date - timedelta(days=59)

        with date_col1:
            st.info("**Mode:** Latest available observations")

        with date_col2:
            st.info(
                f"**Observation window:** "
                f"{start_date.strftime('%d %b %Y')} – "
                f"{end_date.strftime('%d %b %Y')}"
            )

    else:

        with date_col1:

            start_date = st.date_input(
                "Start date",
                value=st.session_state.analysis_start_date,
                max_value=latest_satellite_date,
                key="satellite_start_date"
            )

        with date_col2:

            end_date = st.date_input(
                "End date",
                value=st.session_state.analysis_end_date,
                max_value=latest_satellite_date,
                key="satellite_end_date"
            )

    with cloud_col:

        cloud_percentage = st.slider(
            "Maximum cloud cover (%)",
            min_value=0,
            max_value=100,
            value=80,
            step=5,
            help="Maximum CLOUDY_PIXEL_PERCENTAGE allowed."
        )

    st.caption(
        "Latest mode automatically selects a recent 60-day "
        "observation window. Custom mode lets you select "
        "your own historical period. Imagery availability "
        "depends on satellite acquisition and processing."
    )


    # --------------------------------------------------------
    # 4. LOAD SATELLITE IMAGERY
    # --------------------------------------------------------

    load_col, clear_col = st.columns([1, 1])

    with load_col:

        load_satellite = st.button(
            "🛰️ Load Satellite Imagery",
            type="primary",
            use_container_width=True,
            key="load_terralens_satellite"
        )

    with clear_col:

        clear_satellite = st.button(
            "Clear Satellite Results",
            use_container_width=True,
            key="clear_terralens_satellite"
        )

    if clear_satellite:

        st.session_state.satellite_results = None

        st.session_state.selected_satellite_layer = "True Colour"

        st.rerun()

    # --------------------------------------------------------
    # 5. VALIDATE PARAMETERS
    # --------------------------------------------------------

    if load_satellite:

        if start_date > end_date:

            st.error(
                "The end date must be later than the start date."
            )

        elif end_date > latest_satellite_date:

            st.error(
                "Choose an end date earlier than the latest "
                "available observation date."
            )

        else:

            start_date_string = start_date.strftime("%Y-%m-%d")

            # Preserve the date selected by the user for display.
            end_date_display_string = end_date.strftime("%Y-%m-%d")

            # Earth Engine filterDate() excludes its end date.
            # Add one day to include the selected final day.
            end_date_string = (
                end_date + timedelta(days=1)
            ).strftime("%Y-%m-%d")

            # ------------------------------------------------
            # 6. LOAD SENTINEL-2 MAP LAYERS
            # ------------------------------------------------

            try:

                with st.spinner(
                    "Searching Sentinel-2 satellite imagery..."
                ):

                    layer_data = get_sentinel2_map_layers(
                        latitude=selected_latitude,
                        longitude=selected_longitude,
                        start_date=start_date_string,
                        end_date=end_date_string,
                        county=selected_county,
                        cloud_percentage=cloud_percentage
                    )

 

                # --------------------------------------------
                # 7. CALCULATE SPECTRAL INDICES
                # --------------------------------------------

                with st.spinner(
                     "Calculating six spectral indicators..."
                ):

                     indices = analyze_sentinel2_indices(
    latitude=selected_latitude,
    longitude=selected_longitude,
    start_date=start_date_string,
    end_date=end_date_string,
    county=selected_county,
    cloud_percentage=cloud_percentage
)
                # --------------------------------------------
                # 7.5 CALCULATE LAND SURFACE TEMPERATURE
                # --------------------------------------------

                temperature_results = None

                try:

                    with st.spinner(
                        "Calculating Landsat land surface temperature..."
                    ):

                        temperature_results = get_land_surface_temperature(
                            latitude=selected_latitude,
                            longitude=selected_longitude,
                            start_date=start_date_string,
                            end_date=end_date_string,
                            county=selected_county
                        )

                except Exception as temperature_error:

                    temperature_results = {
                        "image_count": 0,
                        "average_temperature": None,
                        "temperature_map": None,
                        "message": str(temperature_error)
                    }
                # --------------------------------------------
                # 8. VALIDATE RESULTS
                # --------------------------------------------

                if not isinstance(layer_data, dict):

                    st.error(
                        "Satellite imagery returned an "
                        "unexpected response."
                    )

                elif layer_data.get("image_count", 0) == 0:

                    st.warning(
                        "No Sentinel-2 images were found for the "
                        "selected date range and cloud threshold. "
                        "Try a longer date range or a higher "
                        "cloud-cover percentage."
                    )

                else:

                    # ----------------------------------------
                    # 9. SAVE RESULTS
                    # ----------------------------------------

                    st.session_state.satellite_results = {

                        "layer_data": layer_data,

                        "indices": indices,
                        "temperature": temperature_results,

                        "start_date": start_date_string,

                         "end_date": end_date_display_string,

                        "study_area": selected_area,

                        "cloud_percentage": cloud_percentage,
                        "observation_mode": observation_mode,

                        "source": "Sentinel-2 SR Harmonized",

                        "analysis_timestamp": datetime.now().isoformat()

                    }

                    st.session_state.analysis_start_date = start_date

                    st.session_state.analysis_end_date = end_date

                    st.session_state.last_analysis_date = (
                        datetime.now().strftime("%Y-%m-%d %H:%M")
                    )

                    st.success(
                        "Satellite imagery and spectral analysis "
                        "completed successfully."
                    )

            except Exception as e:

                st.error(
                    f"Satellite analysis failed: {e}"
                )

    st.divider()

    # --------------------------------------------------------
    # 10. DISPLAY SATELLITE RESULTS
    # --------------------------------------------------------

    satellite_results = st.session_state.satellite_results

    if isinstance(satellite_results, dict):

        layer_data = satellite_results.get("layer_data", {})
        indices = satellite_results.get("indices", {})

    
        ndvi_value = indices.get("average_ndvi")
        ndbi_value = indices.get("average_ndbi")
        ndwi_value = indices.get("average_ndwi")
        evi_value = indices.get("average_evi")
        savi_value = indices.get("average_savi")
        bsi_value = indices.get("average_bsi")

        # ----------------------------------------------------
        # 10.1 SATELLITE INTELLIGENCE OVERVIEW
        # ----------------------------------------------------

        st.subheader("Satellite Intelligence Overview")
        # ----------------------------------------------------
        # OBSERVATION MODE STATUS
        # ----------------------------------------------------

        saved_observation_mode = satellite_results.get(
            "observation_mode",
            "Custom date range"
        )

        if saved_observation_mode == "Latest available observations":

            st.success(
                "AUTOMATIC MODE — Latest available satellite "
                "observation window (rolling 60 days)"
            )

        else:

            st.info(
                "HISTORICAL MODE — Custom satellite observation "
                "date range selected"
            )

        # ----------------------------------------------------
        # LATEST AVAILABLE SENTINEL-2 OBSERVATION
        # ----------------------------------------------------

        st.markdown("### Latest Available Satellite Observation")

        latest_acquisition = layer_data.get(
            "latest_acquisition_datetime_utc",
            "Unavailable"
        )

        latest_cloud = layer_data.get(
            "latest_scene_cloud_percentage"
        )

        latest_scene_id = layer_data.get(
            "latest_scene_id",
            "Unavailable"
        )

        image_count = layer_data.get("image_count", 0)

        retrieval_timestamp = satellite_results.get(
            "analysis_timestamp",
            "Unavailable"
        )

        latest_cloud_display = (
            f"{float(latest_cloud):.1f}%"
            if latest_cloud is not None
            else "Unavailable"
        )

        observation_col1, observation_col2 = st.columns(2)

        with observation_col1:
            st.metric(
                "Latest Acquisition (UTC)",
                latest_acquisition
            )

            st.metric(
                "Available Satellite Images",
                image_count
            )

        with observation_col2:
            st.metric(
                "Latest Scene Cloud Cover",
                latest_cloud_display
            )

            st.metric(
                "Data Retrieved By TerraLens",
                retrieval_timestamp[:19].replace("T", " ")
                if retrieval_timestamp != "Unavailable"
                else "Unavailable"
            )

        st.caption(
            f"Satellite source: Sentinel-2 Surface Reflectance Harmonized | "
            f"Scene ID: {latest_scene_id}"
        )

        st.caption(
            "Acquisition time is when the satellite collected the observation. "
            "Retrieval time is when TerraLens requested the data."
        )

        st.divider()

        # ----------------------------------------------------
        # SATELLITE ANALYSIS SUMMARY
        # ----------------------------------------------------

        coverage_value = layer_data.get(
            "valid_coverage_percentage"
        )

        missing_coverage = (
            max(0, 100 - coverage_value)
            if coverage_value is not None
            else None
        )

        overview_col1, overview_col2, overview_col3, overview_col4, overview_col5, overview_col6 = (
            st.columns(6)
        )

        with overview_col1:
            st.metric(
                "Available Images",
                layer_data.get("image_count", "N/A")
            )

        with overview_col2:
            st.metric(
                "Average NDVI",
                format_number(ndvi_value, 3)
                if ndvi_value is not None else "Unavailable"
            )

        with overview_col3:
            st.metric(
                "Average NDBI",
                format_number(ndbi_value, 3)
                if ndbi_value is not None else "Unavailable"
            )

        with overview_col4:
            st.metric(
                "Cloud Threshold",
                f"{satellite_results.get('cloud_percentage', 'N/A')}%"
            )

        with overview_col5:
            st.metric(
                "Valid Coverage",
                f"{coverage_value:.2f}%"
                if coverage_value is not None
                else "Unavailable"
            )

        with overview_col6:
            st.metric(
                "Missing Coverage",
                f"{missing_coverage:.2f}%"
                if missing_coverage is not None
                else "Unavailable"
            )

        st.caption(
            f"Study area: {satellite_results.get('study_area', 'N/A')} | "
            f"Observation period: {satellite_results.get('start_date')} "
            f"to {satellite_results.get('end_date')}"
        )

        st.divider()



        # ----------------------------------------------------
        # 10.2 SIX SPECTRAL INDICATORS
        # ----------------------------------------------------

        st.markdown("### Spectral Indicator Intelligence")

        st.caption(
            "Six satellite-derived indicators used to examine "
            "vegetation, built-up surfaces, water and soil conditions."
        )


        # FIRST ROW

        index_col1, index_col2, index_col3 = st.columns(3)

        with index_col1:

            with st.container(border=True):

                st.markdown("**NDVI - Vegetation Index**")

                st.metric(
                    "Average NDVI",
                    format_number(ndvi_value, 3)
                    if ndvi_value is not None else "Unavailable"
                )

                st.caption(
                    "Measures vegetation greenness using near-infrared "
                    "and red reflectance. Higher positive values "
                    "generally indicate greener vegetation."
                )

        with index_col2:

            with st.container(border=True):

                st.markdown("**NDBI - Built-up Index**")

                st.metric(
                    "Average NDBI",
                    format_number(ndbi_value, 3)
                    if ndbi_value is not None else "Unavailable"
                )

                st.caption(
                    "Highlights built-up surface responses using "
                    "shortwave-infrared and near-infrared reflectance. "
                    "Positive values can indicate built-up surfaces."
                )

        with index_col3:

            with st.container(border=True):

                st.markdown("**NDWI - Water Index**")

                st.metric(
                    "Average NDWI",
                    format_number(ndwi_value, 3)
                    if ndwi_value is not None else "Unavailable"
                )

                st.caption(
                    "Uses green and near-infrared reflectance to "
                    "highlight open surface water. Positive values "
                    "can indicate water presence."
                )

        # SECOND ROW

        index_col4, index_col5, index_col6 = st.columns(3)

        with index_col4:

            with st.container(border=True):

                st.markdown("**EVI - Enhanced Vegetation Index**")

                st.metric(
                    "Average EVI",
                    format_number(evi_value, 3)
                    if evi_value is not None else "Unavailable"
                )

                st.caption(
                    "Enhances vegetation monitoring by reducing "
                    "some atmospheric and background soil influences. "
                    "Useful in areas with dense vegetation."
                )

        with index_col5:

            with st.container(border=True):

                st.markdown("**SAVI - Soil Adjusted Vegetation Index**")

                st.metric(
                    "Average SAVI",
                    format_number(savi_value, 3)
                    if savi_value is not None else "Unavailable"
                )

                st.caption(
                    "Adjusts vegetation measurements for soil "
                    "brightness. Particularly useful in sparsely "
                    "vegetated and semi-arid environments."
                )

        with index_col6:

            with st.container(border=True):

                st.markdown("**BSI - Bare Soil Index**")

                st.metric(
                    "Average BSI",
                    format_number(bsi_value, 3)
                    if bsi_value is not None else "Unavailable"
                )

                st.caption(
                    "Highlights exposed soil and bare land using "
                    "visible, near-infrared and shortwave-infrared "
                    "reflectance."
                )

        st.divider()


        # ----------------------------------------------------
        # 10.3 SATELLITE LAYER SELECTION
        # ----------------------------------------------------

        st.subheader("Satellite Map Visualisation")

        selected_layer = st.selectbox(
            "Choose visualisation layer",
            options=[
                "True Colour",
                "NDVI",
                "NDBI",
                "NDWI",
                "EVI",
                "SAVI",
                "BSI",
                "Land Surface Temperature",
                "Temperature Classification"
            ],
            key="satellite_layer_selector"
        )

        st.session_state.selected_satellite_layer = selected_layer

        layer_mapping = {
            "True Colour": "true_colour",
            "NDVI": "ndvi",
            "NDBI": "ndbi",
            "NDWI": "ndwi",
            "EVI": "evi",
            "SAVI": "savi",
            "BSI": "bsi",
            "Land Surface Temperature": "temperature",
            "Temperature Classification": "temperature_classification"
        }

        selected_key = layer_mapping[selected_layer]

        if selected_key in (
            "temperature",
            "temperature_classification"
        ):

            temperature_results = satellite_results.get(
                "temperature",
                {}
            )

            if isinstance(temperature_results, dict):

                if selected_key == "temperature":

                    selected_layer_data = temperature_results.get(
                        "temperature_map"
                    )

                else:

                    selected_layer_data = temperature_results.get(
                        "classification_map"
                    )

            else:

                selected_layer_data = None

        else:

            selected_layer_data = layer_data.get(selected_key)


        # --------------------------------------------
        # CREATE SATELLITE MAP
        # --------------------------------------------

        satellite_map = create_base_map(
            latitude=selected_latitude,
            longitude=selected_longitude,
            zoom=selected_zoom
        )

        # --------------------------------------------
        # ADD SATELLITE IMAGERY
        # --------------------------------------------

        if isinstance(selected_layer_data, dict):

            tile_url = selected_layer_data.get("tile_fetcher")

            if hasattr(tile_url, "url_format"):
                tile_url = tile_url.url_format

            if isinstance(tile_url, str):

                add_satellite_tile_layer(
                    satellite_map,
                    tile_url,
                    selected_layer
                )

        elif isinstance(selected_layer_data, str):

            add_satellite_tile_layer(
                satellite_map,
                selected_layer_data,
                selected_layer
            )

        else:

            st.warning(
                "The selected satellite map layer is unavailable."
            )


        # --------------------------------------------
        # SHARED GEOGRAPHICAL BOUNDARIES
        # --------------------------------------------

        add_administrative_boundaries(
            map_object=satellite_map,
            county=selected_county,
            sub_county=selected_sub_county,
            show_counties=True,
            show_subcounties=True,
            show_wards=True
        )


        # --------------------------------------------
        # MAP LAYER CONTROL
        # --------------------------------------------

        folium.LayerControl(
            collapsed=False
        ).add_to(satellite_map)

        # --------------------------------------------
        # DISPLAY SATELLITE MAP
        # --------------------------------------------

        # --------------------------------------------
        # INTERACTIVE MAP LOCATION SELECTION
        # --------------------------------------------


        # --------------------------------------------
        # SATELLITE MAP AND INTELLIGENCE PANEL
        # --------------------------------------------

        map_col, intelligence_col = st.columns(
            [2.1, 1],
            gap="large"
        )

        with map_col:

            st.markdown("### Interactive Satellite Map")

            satellite_map_output = display_folium_map(
                satellite_map,
                height=600,
                key="terralens_satellite_analysis_map"
            )


        # --------------------------------------------
        # DYNAMIC SATELLITE MAP LEGEND
        # --------------------------------------------

        legend_config = {

            "True Colour": {
                "description": (
                    "Natural-looking satellite imagery showing "
                    "the Earth's surface using visible red, green "
                    "and blue bands."
                ),
                "scale": (
                    "<span style='color:#38bdf8;'>"
                    "Natural Colour Composite: B4, B3, B2"
                    "</span>"
                )
            },

            "NDVI": {
                "description": (
                    "Measures vegetation greenness. Higher "
                    "positive values generally indicate healthier "
                    "or denser green vegetation."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#8c510a,#d8b365,#f6e8c3,#c7eae5,"
                    "#5ab4ac,#01665e);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "NDBI": {
                "description": (
                    "Highlights built-up surface responses. "
                    "Positive values can indicate built-up areas, "
                    "but do not independently confirm buildings."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#2166ac,#67a9cf,#f7f7f7,#ef8a62,"
                    "#b2182b);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "NDWI": {
                "description": (
                    "Highlights open surface water using green "
                    "and near-infrared reflectance. Positive values "
                    "may indicate water-covered surfaces."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#a6611a,#dfc27d,#f5f5f5,#80cdc1,"
                    "#018571);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "EVI": {
                "description": (
                    "Enhanced Vegetation Index improves vegetation "
                    "monitoring in dense vegetation and reduces "
                    "some atmospheric and soil-background effects."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#a50026,#f46d43,#ffffbf,#a6d96a,"
                    "#006837);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "SAVI": {
                "description": (
                    "Soil-Adjusted Vegetation Index reduces the "
                    "influence of exposed soil on vegetation "
                    "measurements, especially in sparse vegetation."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#a50026,#f46d43,#ffffbf,#a6d96a,"
                    "#006837);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "BSI": {
                "description": (
                    "Bare Soil Index highlights exposed soil "
                    "and surfaces with limited vegetation cover. "
                    "Higher positive values can indicate bare "
                    "or sparsely vegetated land."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#2166ac,#67a9cf,#f7f7f7,#d8b365,"
                    "#8c510a);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>-1.0</span><span>0.0</span>"
                    "<span>+1.0</span></div>"
                )
            },

            "Land Surface Temperature": {
                "description": (
                    "Displays estimated land surface temperature "
                    "in degrees Celsius from Landsat imagery."
                ),
                "scale": (
                    "<div style='height:16px;border-radius:6px;"
                    "background:linear-gradient(to right,"
                    "#313695,#4575b4,#74add1,#abd9e9,"
                    "#e0f3f8,#ffffbf,#fee090,#fdae61,"
                    "#f46d43,#d73027,#a50026);'></div>"
                    "<div style='display:flex;"
                    "justify-content:space-between;'>"
                    "<span>15°C</span><span>30°C</span>"
                    "<span>45°C</span></div>"
                )
            },

            "Temperature Classification": {
                "description": (
                    "Groups land surface temperature into four "
                    "categories for easier interpretation."
                ),
                "scale": (
                    "<div style='display:flex;gap:12px;"
                    "flex-wrap:wrap;'>"

                    "<span style='color:#2166ac;'>"
                    "â–  Cool (&lt;20°C)</span>"

                    "<span style='color:#fdae61;'>"
                    "â–  Moderate (20–30°C)</span>"

                    "<span style='color:#f46d43;'>"
                    "â–  Warm (30–40°C)</span>"

                    "<span style='color:#a50026;'>"
                    "â–  Hot (â‰¥40°C)</span>"

                    "</div>"
                )
            }
        }

        current_legend = legend_config[selected_layer]

        observation_start = satellite_results.get(
            "start_date", "N/A"
        )

        observation_end = satellite_results.get(
            "end_date", "N/A"
        )

        maximum_cloud = satellite_results.get(
            "cloud_percentage", "N/A"
        )

        with intelligence_col:

            st.html(
                textwrap.dedent(f"""
                <div style="
                    background-color:#101c30;
                    border:1px solid #38516e;
                    border-radius:12px;
                    padding:18px;
                    margin-top:12px;
                    margin-bottom:18px;
                    color:#e5e7eb;
                ">

                    <h4 style="
                        color:#38bdf8;
                        margin-top:0;
                    ">
                        🗺️ {selected_layer} Legend
                    </h4>

                    <p style="
                        color:#cbd5e1;
                        font-size:14px;
                    ">
                        {current_legend["description"]}
                    </p>

                    <div style="
                        margin-top:15px;
                        margin-bottom:15px;
                        font-size:13px;
                        color:#e5e7eb;
                    ">
                        {current_legend["scale"]}
                    </div>

                    <hr style="border-color:#38516e;">

                    <div style="
                        display:flex;
                        flex-wrap:wrap;
                        gap:20px;
                        font-size:13px;
                        color:#cbd5e1;
                    ">

                        <div>
                            <strong style="color:#38bdf8;">
                                Observation Start
                            </strong><br>
                            {observation_start}
                        </div>

                        <div>
                            <strong style="color:#38bdf8;">
                                Observation End
                            </strong><br>
                            {observation_end}
                        </div>

                        <div>
                            <strong style="color:#38bdf8;">
                                Sentinel-2 Scene Cloud Filter
                            </strong><br>
                            {maximum_cloud}%
                        </div>

                    </div>

                    <p style="
                        font-size:12px;
                        color:#94a3b8;
                        margin-bottom:0;
                        margin-top:12px;
                    ">
                        The cloud percentage is a scene-level filter,
                        not a guarantee of cloud-free pixels.
                        Sentinel-2 imagery uses the SCL cloud mask;
                        Landsat temperature imagery uses separate
                        quality masking.
                    </p>

                </div>
                """)
            )

        # --------------------------------------------
        # MAP CLICK LOCATION IDENTIFICATION
        # --------------------------------------------

        clicked_location = None

        if isinstance(satellite_map_output, dict):

            clicked_location = satellite_map_output.get(
                "last_clicked"
            )

        if clicked_location:

            clicked_latitude = clicked_location.get("lat")
            clicked_longitude = clicked_location.get("lng")

            if (
                clicked_latitude is not None
                and clicked_longitude is not None
            ):

                new_location = {
                    "latitude": clicked_latitude,
                    "longitude": clicked_longitude
                }

                previous_location = st.session_state.get(
                    "temperature_inspector_location"
                )

                if new_location != previous_location:

                    st.session_state.pop(
                        "point_temperature_results",
                        None
                    )
                    st.session_state.pop(
                        "point_air_weather_results",
                        None
                    )

                    location_details = identify_clicked_location(
                        latitude=clicked_latitude,
                        longitude=clicked_longitude
                    )

                    st.session_state[
                        "temperature_inspector_place"
                    ] = location_details

                st.session_state[
                    "temperature_inspector_location"
                ] = new_location

                location_details = st.session_state.get(
                    "temperature_inspector_place",
                    {}
                )

                st.info(
                    f"Selected location: "
                    f"{clicked_latitude:.5f}, "
                    f"{clicked_longitude:.5f}"
                )


                st.success(
                    f"Location: {location_details.get('place_name', 'Unknown')}"
                )

                st.markdown(
                    f"""
                    **Administrative Location**

                    - **Ward:** {location_details.get('ward', 'Not identified')}
                    - **Sub-county:** {location_details.get('sub_county', 'Not identified')}
                    - **County:** {location_details.get('county', 'Not identified')}
                    - **Country:** {location_details.get('country', 'Not identified')}
                    """
                )




        # --------------------------------------------
        # POINT-LEVEL TEMPERATURE INSPECTOR
        # --------------------------------------------

        if selected_layer in (
            "Land Surface Temperature",
            "Temperature Classification"
        ):

            inspector_location = st.session_state.get(
                "temperature_inspector_location"
            )

            st.divider()

            st.subheader(
                "Point-Level Temperature Inspector"
            )

            st.caption(
                "Click anywhere on the temperature map "
                "to select a location for inspection."
            )

            if inspector_location:

                point_latitude = inspector_location["latitude"]
                point_longitude = inspector_location["longitude"]

                st.info(
                    f"Selected coordinates: "
                    f"{point_latitude:.5f}, "
                    f"{point_longitude:.5f}"
                )

                if st.button(
                    "Inspect Selected Location",
                    key="inspect_temperature_location"
                ):

                    with st.spinner(
                        "Retrieving Landsat temperature at this location..."
                    ):

                        try:

                            point_temperature = (
                                get_point_land_surface_temperature(
                                    latitude=point_latitude,
                                    longitude=point_longitude,
                                    start_date=satellite_results.get(
                                        "start_date"
                                    ),
                                    end_date=satellite_results.get(
                                        "end_date"
                                    )
                                )
                            )

                            st.session_state[
                                "point_temperature_results"
                            ] = point_temperature

                        except Exception as error:

                            st.error(
                                f"Point inspection failed: {error}"
                            )

                point_results = st.session_state.get(
                    "point_temperature_results"
                )

                if isinstance(point_results, dict):

                    point_value = point_results.get(
                        "temperature"
                    )

                    if point_value is not None:

                        result_col1, result_col2, result_col3 = (
                            st.columns(3)
                        )

                        with result_col1:

                            st.metric(
                                "Surface Temperature",
                                f"{point_value:.2f} °C"
                            )

                        with result_col2:

                            st.metric(
                                "Temperature Class",
                                point_results.get(
                                    "classification",
                                    "Unavailable"
                                )
                            )

                        with result_col3:

                            st.metric(
                                "Landsat Images",
                                point_results.get(
                                    "image_count",
                                    0
                                )
                            )

                        st.caption(
                            "Temperature represents Landsat-derived "
                            "land surface temperature, not air temperature."
                        )

                    else:

                        st.warning(
                            point_results.get(
                                "message",
                                "Temperature unavailable."
                            )
                        )

            else:

                st.info(
                    "No location selected yet. Click a point "
                    "on the map to begin."
                )


        # --------------------------------------------
        # POINT-LEVEL AIR TEMPERATURE INSPECTOR
        # --------------------------------------------

        if selected_layer in (
            "Land Surface Temperature",
            "Temperature Classification"
        ):

            inspector_location = st.session_state.get(
                "temperature_inspector_location"
            )

            st.divider()

            st.subheader(
                "Point-Level Air Temperature Inspector"
            )

            st.caption(
                "Retrieve current atmospheric conditions and "
                "hourly forecasts for the selected map coordinates."
            )

            if inspector_location:

                air_latitude = inspector_location["latitude"]
                air_longitude = inspector_location["longitude"]

                if st.button(
                    "Retrieve Air Temperature",
                    key="inspect_point_air_temperature",
                    type="primary"
                ):

                    with st.spinner(
                        "Retrieving air temperature for selected location..."
                    ):

                        try:

                            air_weather = get_live_weather(
                                air_latitude,
                                air_longitude
                            )

                            st.session_state[
                                "point_air_weather_results"
                            ] = air_weather

                            st.session_state[
                                "point_air_weather_location"
                            ] = inspector_location.copy()

                        except Exception as error:

                            st.error(
                                f"Air temperature retrieval failed: {error}"
                            )

                air_weather_results = st.session_state.get(
                    "point_air_weather_results"
                )

                air_weather_location = st.session_state.get(
                    "point_air_weather_location"
                )

                if (
                    isinstance(air_weather_results, dict)
                    and air_weather_location == inspector_location
                ):

                    st.markdown("#### Current Atmospheric Conditions")

                    air_col1, air_col2, air_col3 = st.columns(3)

                    with air_col1:
                        st.metric(
                            "Air Temperature",
                            f"{air_weather_results['air_temperature']:.1f} °C"
                            if air_weather_results.get("air_temperature") is not None
                            else "N/A"
                        )

                    with air_col2:
                        st.metric(
                            "Feels Like",
                            f"{air_weather_results['feels_like']:.1f} °C"
                            if air_weather_results.get("feels_like") is not None
                            else "N/A"
                        )

                    with air_col3:
                        st.metric(
                            "Weather Condition",
                            air_weather_results["weather_condition"]
                        )

                    observation_time = datetime.fromisoformat(
                        air_weather_results["observation_time"]
                    ).strftime("%d %b %Y | %I:%M %p")

                    st.caption(
                        f"Weather observation: {observation_time} "
                        f"({air_weather_results['timezone']}). "
                        "Source: Open-Meteo."
                    )

                    st.markdown("#### Hourly Air Temperature Forecast")


                    point_hourly_records = air_weather_results.get(
                        "hourly_records", []
                    )

                    if point_hourly_records:

                        point_observation_dt = datetime.fromisoformat(
                            air_weather_results["observation_time"]
                        )

                        point_future_records = [
                            record
                            for record in point_hourly_records
                            if datetime.fromisoformat(record["time"])
                            >= point_observation_dt
                        ]

                        point_hourly_by_time = {
                            record["time"]: record
                            for record in point_future_records
                        }

                        if point_hourly_by_time:

                            if st.session_state.get(
                                "point_air_temperature_hour"
                            ) not in point_hourly_by_time:

                                st.session_state.pop(
                                    "point_air_temperature_hour",
                                    None
                                )

                            point_selected_time = st.selectbox(
                                "Select forecast date and time",
                                options=list(point_hourly_by_time.keys()),
                                index=0,
                                format_func=lambda value: datetime.fromisoformat(
                                    value
                                ).strftime("%d %b %Y | %I:%M %p"),
                                key="point_air_temperature_hour"
                            )

                            point_hour = point_hourly_by_time[
                                point_selected_time
                            ]


                        point_hour = point_hourly_by_time[
                            point_selected_time
                        ]

                        point_air_temp = point_hour["air_temperature"]

                        if point_air_temp is not None:

                            if point_air_temp < 18:
                                point_air_class = "Cool"
                            elif point_air_temp <= 24:
                                point_air_class = "Mild"
                            elif point_air_temp <= 30:
                                point_air_class = "Warm"
                            elif point_air_temp <= 36:
                                point_air_class = "Hot"
                            else:
                                point_air_class = "Very Hot"

                            forecast_col1, forecast_col2, forecast_col3 = (
                                st.columns(3)
                            )

                            with forecast_col1:
                                st.metric(
                                    "Air Temperature",
                                    f"{point_air_temp:.1f} °C"
                                )

                            with forecast_col2:
                                st.metric(
                                    "Feels Like",
                                    f"{point_hour['feels_like']:.1f} °C"
                                    if point_hour["feels_like"] is not None
                                    else "N/A"
                                )

                            with forecast_col3:
                                st.metric(
                                    "Temperature Classification",
                                    point_air_class
                                )

                            forecast_col4, forecast_col5, forecast_col6 = (
                                st.columns(3)
                            )

                            with forecast_col4:
                                st.metric(
                                    "Relative Humidity",
                                    f"{point_hour['humidity']}%"
                                    if point_hour["humidity"] is not None
                                    else "N/A"
                                )

                            with forecast_col5:
                                st.metric(
                                    "Rain Probability",
                                    f"{point_hour['precipitation_probability']}%"
                                    if point_hour["precipitation_probability"] is not None
                                    else "N/A"
                                )

                            with forecast_col6:
                                st.metric(
                                    "Wind Speed",
                                    f"{point_hour['wind_speed']} km/h"
                                    if point_hour["wind_speed"] is not None
                                    else "N/A"
                                )

                            formatted_point_forecast_time = (
                                datetime.fromisoformat(
                                    point_selected_time
                                ).strftime("%d %b %Y | %I:%M %p")
                            )

                            st.caption(
                                f"Selected forecast time: "
                                f"{formatted_point_forecast_time} "
                                f"({air_weather_results['timezone']}). "
                                "Source: Open-Meteo."
                            )

                    else:
                        st.warning(
                            "Hourly forecast is unavailable for this location."
                        )

                    st.info(
                        "Air temperature is a weather-model estimate "
                        "for the selected coordinates. It is different "
                        "from Landsat-derived surface temperature."
                    )

            else:
                st.info(
                    "Select a location on the temperature map first."
                )

        # --------------------------------------------
        # POINT-LEVEL SPECTRAL INSPECTOR
        # --------------------------------------------

        spectral_layers = {
            "True Colour": None,
            "NDVI": "NDVI",
            "NDBI": "NDBI",
            "NDWI": "NDWI",
            "EVI": "EVI",
            "SAVI": "SAVI",
            "BSI": "BSI"
        }

        if selected_layer in spectral_layers:

            inspector_location = st.session_state.get(
                "temperature_inspector_location"
            )

            st.divider()

            st.subheader(
                "Point-Level Satellite Inspector"
            )

            st.caption(
                "Click a location on the satellite map, then inspect "
                "its spectral characteristics and current air temperature."
            )

            if inspector_location:

                point_latitude = inspector_location["latitude"]
                point_longitude = inspector_location["longitude"]

                st.info(
                    f"Selected coordinates: "
                    f"{point_latitude:.5f}, {point_longitude:.5f}"
                )

                if st.button(
                    "Inspect Selected Location",
                    key="inspect_spectral_location"
                ):

                    with st.spinner(
                        "Retrieving satellite and weather information..."
                    ):

                        try:

                            spectral_data = get_point_spectral_indicators(
                                latitude=point_latitude,
                                longitude=point_longitude,
                                start_date=satellite_results.get("start_date"),
                                end_date=satellite_results.get("end_date"),
                                county=selected_county,
                                sub_county=selected_sub_county,
                                cloud_percentage=satellite_results.get(
                                    "cloud_percentage",
                                    80
                                )
                            )

                            st.session_state[
                                "point_spectral_results"
                            ] = spectral_data

                        except Exception as error:

                            st.session_state.pop(
                                "point_spectral_results",
                                None
                            )

                            st.error(
                                f"Satellite inspection failed: {error}"
                            )

                        # CURRENT AIR TEMPERATURE

                        try:

                            weather_payload = get_live_weather(
                                point_latitude,
                                point_longitude
                            )

                            st.session_state[
                                "point_air_temperature"
                            ] = {
                                "temperature_2m": weather_payload.get(
                                    "air_temperature"
                                )
                            }

                        except Exception as error:

                            st.session_state.pop(
                                "point_air_temperature",
                                None
                            )

                            st.warning(
                                f"Current air temperature unavailable: {error}"
                            )

                # DISPLAY SATELLITE RESULTS

                point_spectral = st.session_state.get(
                    "point_spectral_results"
                )

                if (
                    isinstance(point_spectral, dict)
                    and point_spectral.get("latitude") == point_latitude
                    and point_spectral.get("longitude") == point_longitude
                ):

                    st.markdown("#### Satellite Observation")

                    if selected_layer == "True Colour":

                        st.caption(
                            "Sentinel-2 surface reflectance values "
                            "for the visible red, green and blue bands."
                        )

                        band_col1, band_col2, band_col3 = st.columns(3)

                        band_col1.metric(
                            "Red (B4)",
                            f"{point_spectral['B4_Red']:.4f}"
                            if point_spectral.get("B4_Red") is not None
                            else "N/A"
                        )

                        band_col2.metric(
                            "Green (B3)",
                            f"{point_spectral['B3_Green']:.4f}"
                            if point_spectral.get("B3_Green") is not None
                            else "N/A"
                        )

                        band_col3.metric(
                            "Blue (B2)",
                            f"{point_spectral['B2_Blue']:.4f}"
                            if point_spectral.get("B2_Blue") is not None
                            else "N/A"
                        )

                        st.caption(
                            "These reflectance values describe the "
                            "visible spectral response of the selected pixel."
                        )

                    else:

                        index_value = point_spectral.get(
                            spectral_layers[selected_layer]
                        )

                        if index_value is not None:

                            st.metric(
                                f"{selected_layer} Value",
                                f"{index_value:.4f}"
                            )


                            if selected_layer == "NDVI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative NDVI: Little or no vegetation "
                                        "signal is detected. The pixel may "
                                        "represent water or non-vegetated surfaces."
                                    )
                                elif index_value < 0.2:
                                    interpretation = (
                                        "Very low vegetation: The area may "
                                        "contain bare soil, exposed surfaces "
                                        "or very sparse vegetation."
                                    )
                                elif index_value < 0.4:
                                    interpretation = (
                                        "Low to moderate vegetation: The area "
                                        "may contain grassland or moderately "
                                        "vegetated surfaces."
                                    )
                                else:
                                    interpretation = (
                                        "High vegetation signal: The area may "
                                        "have relatively healthy or dense "
                                        "green vegetation."
                                    )

                            elif selected_layer == "NDWI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative NDWI: The pixel does not show "
                                        "a strong open-water spectral signal. "
                                        "It is more likely to represent "
                                        "non-water surfaces such as vegetation, "
                                        "bare soil or built-up land."
                                    )
                                elif index_value < 0.3:
                                    interpretation = (
                                        "Slightly positive NDWI: The area may "
                                        "show some surface moisture or a weak "
                                        "water signal. Further investigation "
                                        "is needed to confirm open water."
                                    )
                                else:
                                    interpretation = (
                                        "High positive NDWI: The pixel shows "
                                        "a stronger open-water spectral signal. "
                                        "It may represent water, but validation "
                                        "is recommended."
                                    )

                            elif selected_layer == "NDBI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative NDBI: The area does not show "
                                        "a strong built-up spectral signal. "
                                        "Vegetation or other non-built surfaces "
                                        "may dominate."
                                    )
                                elif index_value < 0.1:
                                    interpretation = (
                                        "Slightly positive NDBI: The area shows "
                                        "a weak built-up or exposed-surface "
                                        "signal. This alone does not confirm "
                                        "urban development."
                                    )
                                else:
                                    interpretation = (
                                        "Positive NDBI: The area shows a "
                                        "stronger built-up or exposed-surface "
                                        "spectral response. It may contain "
                                        "urban surfaces or bare soil."
                                    )

                            elif selected_layer == "EVI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative EVI: The pixel has a weak "
                                        "vegetation response and may represent "
                                        "water or non-vegetated surfaces."
                                    )
                                elif index_value < 0.2:
                                    interpretation = (
                                        "Low EVI: Vegetation activity appears "
                                        "limited or sparse in this pixel."
                                    )
                                elif index_value < 0.5:
                                    interpretation = (
                                        "Moderate EVI: The pixel shows a "
                                        "moderate vegetation response."
                                    )
                                else:
                                    interpretation = (
                                        "High EVI: The pixel shows a strong "
                                        "vegetation response, potentially "
                                        "indicating dense or vigorous vegetation."
                                    )

                            elif selected_layer == "SAVI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative SAVI: Little vegetation "
                                        "signal is detected. The pixel may "
                                        "represent water or non-vegetated land."
                                    )
                                elif index_value < 0.2:
                                    interpretation = (
                                        "Low SAVI: The area may have sparse "
                                        "vegetation or exposed soil."
                                    )
                                elif index_value < 0.5:
                                    interpretation = (
                                        "Moderate SAVI: The area shows "
                                        "moderate vegetation cover, with "
                                        "soil brightness effects considered."
                                    )
                                else:
                                    interpretation = (
                                        "High SAVI: The area shows a strong "
                                        "vegetation signal and may have "
                                        "relatively dense vegetation cover."
                                    )

                            elif selected_layer == "BSI":

                                if index_value < 0:
                                    interpretation = (
                                        "Negative BSI: The pixel has a weaker "
                                        "bare-soil spectral response. Vegetation "
                                        "or other surface materials may dominate."
                                    )
                                elif index_value < 0.2:
                                    interpretation = (
                                        "Low positive BSI: The area shows a "
                                        "limited exposed-soil signal."
                                    )
                                else:
                                    interpretation = (
                                        "High positive BSI: The pixel shows "
                                        "a stronger exposed-soil or bare-land "
                                        "spectral response."
                                    )

                            st.info(interpretation)


        # --------------------------------------------
        # LAND SURFACE TEMPERATURE INFORMATION
        # --------------------------------------------

        if selected_layer in (
            "Land Surface Temperature",
            "Temperature Classification"
        ):

            temperature_data = satellite_results.get(
                "temperature",
                {}
            )

            if isinstance(temperature_data, dict):

                if selected_layer == "Land Surface Temperature":

                    st.subheader(
                        "Land Surface Temperature Analysis"
                    )

                    average_temperature = temperature_data.get(
                        "average_temperature"
                    )

                    temperature_image_count = temperature_data.get(
                        "image_count",
                        0
                    )

                    temp_col1, temp_col2 = st.columns(2)

                    with temp_col1:

                        if average_temperature is not None:

                            st.metric(
                                "Average Surface Temperature",
                                f"{average_temperature:.2f} °C"
                            )

                        else:

                            st.metric(
                                "Average Surface Temperature",
                                "Unavailable"
                            )

                    with temp_col2:

                        st.metric(
                            "Landsat Images Used",
                            temperature_image_count
                        )

                    st.markdown(
                        "**Temperature colour scale:** "
                        "Blue represents cooler surfaces; "
                        "red represents warmer surfaces."
                    )

                else:

                    st.subheader(
                        "Land Surface Temperature Classification"
                    )

                    st.caption(
                        "Temperature classes derived from the "
                        "mean Landsat land surface temperature."
                    )


                    # --------------------------------------------
                    # TEMPERATURE CLASSIFICATION LEGEND
                    # --------------------------------------------

                    class_col1, class_col2, class_col3, class_col4 = (
                        st.columns(4)
                    )

                    temperature_classes = [
                        ("COOL", "#2166ac", "Below 20 °C", "white"),
                        ("MODERATE", "#fdae61", "20–30 °C", "#222222"),
                        ("WARM", "#f46d43", "30–40 °C", "white"),
                        ("HOT", "#a50026", "Above 40 °C", "white")
                    ]

                    legend_columns = [
                        class_col1,
                        class_col2,
                        class_col3,
                        class_col4
                    ]

                    for column, (name, colour, temp_range, text_colour) in zip(
                        legend_columns,
                        temperature_classes
                    ):

                        with column:

                            st.markdown(
                                f"""
                                <div style="
                                    background-color: {colour};
                                    color: {text_colour};
                                    padding: 12px;
                                    border-radius: 8px;
                                    text-align: center;">
                                    <strong>{name}</strong>
                                </div>
                                """,
                                unsafe_allow_html=True
                            )

                            st.caption(temp_range)

                    # --------------------------------------------
                    # TEMPERATURE CLASS AREA DISTRIBUTION
                    # --------------------------------------------

                    st.markdown(
                        "### Temperature Class Area Distribution"
                    )

                    class_area_stats = temperature_data.get(
                        "class_area_stats",
                        {}
                    )

                    area_col1, area_col2, area_col3, area_col4 = (
                        st.columns(4)
                    )

                    area_columns = [
                        area_col1,
                        area_col2,
                        area_col3,
                        area_col4
                    ]

                    class_names = [
                        "Cool",
                        "Moderate",
                        "Warm",
                        "Hot"
                    ]

                    for column, class_name in zip(
                        area_columns,
                        class_names
                    ):

                        class_stats = class_area_stats.get(
                            class_name,
                            {}
                        )

                        with column:

                            st.metric(
                                f"{class_name} Area",
                                (
                                    f"{class_stats.get('area_km2', 0):,.2f} kmÂ²"
                                    if class_stats
                                    else "Unavailable"
                                )
                            )

                            st.metric(
                                f"{class_name} Coverage",
                                (
                                    f"{class_stats.get('percentage', 0):.2f}%"
                                    if class_stats
                                    else "Unavailable"
                                )
                            )

                    # --------------------------------------------
                    # TEMPERATURE SUMMARY
                    # --------------------------------------------

                    st.markdown(
                        "### Temperature Summary"
                    )

                    temp_col1, temp_col2 = st.columns(2)

                    with temp_col1:

                        st.metric(
                            "Average Surface Temperature",
                            (
                                f"{temperature_data['average_temperature']:.2f} °C"
                                if temperature_data.get("average_temperature") is not None
                                else "Unavailable"
                            )
                        )

                    with temp_col2:

                        st.metric(
                            "Landsat Images Used",
                            temperature_data.get("image_count", 0)
                        )

                st.caption(
                    "Source: Landsat 8 and Landsat 9 "
                    "Collection 2 Level 2. "
                    "Land surface temperature is not "
                    "atmospheric air temperature."
                )

                if temperature_data.get("average_temperature") is None:

                    st.warning(
                        temperature_data.get(
                            "message",
                            "Temperature data are unavailable."
                        )
                    )

    else:

        st.info(
            "No satellite results are currently available. "
            "Choose your observation parameters and click "
            "'Load Satellite Imagery' to begin."
        )


# ============================================================
# PART 5 — ENVIRONMENTAL INTELLIGENCE
# ============================================================

elif page == "Environmental Intelligence":

    show_page_heading(
        "Environmental Intelligence 🌱",
        "Monitor vegetation conditions, surface characteristics "
        "and land surface temperature across Kenya."
    )

    # --------------------------------------------------------
    # 1. EARTH ENGINE CONNECTION
    # --------------------------------------------------------

    if not st.session_state.gee_connected:

        st.warning(
            "Use Connect to Earth Engine or Connection details in the sidebar "
            "before starting environmental analysis."
        )

        st.stop()

    # --------------------------------------------------------
    # 2. STUDY AREA AND LIVE WEATHER LOCATION SEARCH
    # --------------------------------------------------------

    st.subheader("Environmental Study Area")

    _subcounty_val = st.session_state.get("selected_subcounty")
    if not _subcounty_val and "selected_subcounty" in locals():
        _subcounty_val = selected_subcounty
    _env_area_label = (
        f"{_subcounty_val}, {selected_area}"
        if (
            _subcounty_val
            and _subcounty_val != "All sub-counties"
            and selected_area != "All Kenya"
        )
        else selected_area
    )
    st.info(
        f"Current study area: **{_env_area_label}**"
    )

    st.caption(
        "Environmental indicators are calculated for the selected "
        "geographical area."
    )

    st.divider()

    # --------------------------------------------------------
    # LIVE WEATHER LOCATION SEARCH
    # --------------------------------------------------------

    st.subheader("Live Weather Location Search")

    weather_place = st.text_input(
        "Search a place in Kenya",
        placeholder="Example: Nairobi, Garissa, Mombasa or Wajir",
        key="environmental_weather_search"
    )

    if st.button(
        "Search Location Weather",
        key="search_environmental_weather",
        type="primary"
    ):

        if not weather_place.strip():

            st.warning("Enter a location to search.")

        else:

            try:

                with st.spinner(
                    "Finding location and retrieving live weather..."
                ):

                    weather_location = search_weather_location(
                        weather_place.strip()
                    )

                    weather_data = get_live_weather(
                        weather_location["latitude"],
                        weather_location["longitude"]
                    )

                    st.session_state.environmental_weather_location = (
                        weather_location
                    )

                    st.session_state.environmental_weather_data = (
                        weather_data
                    )

                st.success(
                    f"Weather retrieved for {weather_location['name']}."
                )

            except Exception as error:

                st.error(
                    f"Weather search failed: {error}"
                )

    weather_location = st.session_state.get(
        "environmental_weather_location"
    )

    weather_data = st.session_state.get(
        "environmental_weather_data"
    )

    if isinstance(weather_location, dict) and isinstance(weather_data, dict):

        st.markdown("### Current Atmospheric Conditions")

        st.caption(
            f"{weather_location['name']}, "
            f"{weather_location['county']}, "
            f"{weather_location['country']}"
        )

        weather_col1, weather_col2, weather_col3 = st.columns(3)

        with weather_col1:

            st.metric(
                "Air Temperature",
                f"{weather_data['air_temperature']} °C"
            )

        with weather_col2:

            st.metric(
                "Feels Like",
                f"{weather_data['feels_like']} °C"
            )

        with weather_col3:

            st.metric(
                "Relative Humidity",
                f"{weather_data['humidity']}%"
            )

        weather_col4, weather_col5, weather_col6 = st.columns(3)

        with weather_col4:

            st.metric(
                "Wind Speed",
                f"{weather_data['wind_speed']} km/h"
            )

        with weather_col5:

            st.metric(
                "Precipitation",
                f"{weather_data['precipitation']} mm"
            )

        with weather_col6:

            st.metric(
                "Weather Condition",
                weather_data["weather_condition"]
            )

        formatted_observation_time = datetime.fromisoformat(
            weather_data["observation_time"]
        ).strftime("%d %b %Y | %I:%M %p")

        st.caption(
            f"Weather observation: {formatted_observation_time} "
            f"({weather_data['timezone']}). Source: Open-Meteo."
        )

        st.info(
            "Air temperature describes the atmosphere. "
            "It is different from satellite-derived land surface temperature."
        )

        # --------------------------------------------------------
        # HOURLY AIR TEMPERATURE INTELLIGENCE
        # --------------------------------------------------------

        st.markdown("### Hourly Air Temperature Forecast")

        hourly_records = weather_data.get("hourly_records", [])

        if hourly_records:

            hourly_by_time = {
                record["time"]: record
                for record in hourly_records
            }

            selected_hour_time = st.selectbox(
                "Select forecast date and time",
                options=list(hourly_by_time.keys()),
                format_func=lambda value: datetime.fromisoformat(
                    value
                ).strftime("%d %b %Y | %I:%M %p"),
                key="environmental_hourly_weather_time"
            )

            selected_hour = hourly_by_time[selected_hour_time]

            air_temp = selected_hour["air_temperature"]

            if air_temp is not None:

                if air_temp < 18:
                    air_class = "Cool"
                elif air_temp <= 24:
                    air_class = "Mild"
                elif air_temp <= 30:
                    air_class = "Warm"
                elif air_temp <= 36:
                    air_class = "Hot"
                else:
                    air_class = "Very Hot"

                st.markdown("#### Selected Hour Conditions")

                hourly_col1, hourly_col2, hourly_col3 = st.columns(3)

                with hourly_col1:
                    st.metric(
                        "Air Temperature",
                        f"{air_temp:.1f} °C"
                    )

                with hourly_col2:
                    feels_like = selected_hour["feels_like"]

                    st.metric(
                        "Feels Like",
                        f"{feels_like:.1f} °C"
                        if feels_like is not None else "N/A"
                    )

                with hourly_col3:
                    st.metric(
                        "Temperature Classification",
                        air_class
                    )

                hourly_col4, hourly_col5, hourly_col6 = st.columns(3)

                with hourly_col4:
                    st.metric(
                        "Relative Humidity",
                        f"{selected_hour['humidity']}%"
                    )

                with hourly_col5:
                    st.metric(
                        "Rain Probability",
                        f"{selected_hour['precipitation_probability']}%"
                    )

                with hourly_col6:
                    st.metric(
                        "Wind Speed",
                        f"{selected_hour['wind_speed']} km/h"
                    )

                formatted_forecast_time = datetime.fromisoformat(
                    selected_hour_time
                ).strftime("%d %b %Y | %I:%M %p")

                st.caption(
                    f"Selected forecast time: {formatted_forecast_time} "
                    f"({weather_data['timezone']}). "
                    "Source: Open-Meteo."
                )

                st.caption(
                    "Temperature classes are descriptive categories, "
                    "not official meteorological or heat-health warnings."
                )

            else:
                st.warning(
                    "Air temperature is unavailable for this selected hour."
                )

        else:
            st.warning(
                "Hourly weather forecast is currently unavailable."
            )

    st.divider()


    # --------------------------------------------------------
    # 3. ANALYSIS SETTINGS
    # --------------------------------------------------------

    st.subheader("Analysis Configuration")

    env_col1, env_col2 = st.columns(2)

    with env_col1:

        environmental_start = st.date_input(
            "Environmental analysis start date",
            value=date.today() - timedelta(days=90),
            max_value=latest_satellite_date,
            key="environmental_start_date"
        )

    with env_col2:

        environmental_end = st.date_input(
            "Environmental analysis end date",
            value=latest_satellite_date,
            max_value=latest_satellite_date,
            key="environmental_end_date"
        )

    st.caption(
        "Sentinel-2 provides optical observations, while Landsat "
        "provides the surface temperature analysis."
    )

    # --------------------------------------------------------
    # 4. ANALYSIS CONTROLS
    # --------------------------------------------------------

    run_environmental = st.button(
        "🌍 Run Environmental Analysis",
        type="primary",
        use_container_width=True,
        key="run_environmental_analysis"
    )

    if run_environmental:

        if environmental_start > environmental_end:

            st.error(
                "The end date must be later than the start date."
            )

        elif environmental_end > latest_satellite_date:

            st.error(
                "Choose an end date earlier than the latest "
                "available observation date."
            )

        else:

            start_string = environmental_start.strftime("%Y-%m-%d")

            end_string = environmental_end.strftime("%Y-%m-%d")
            gee_end_string = (environmental_end + timedelta(days=1)).strftime("%Y-%m-%d")

            # ------------------------------------------------
            # 5. SENTINEL-2 ENVIRONMENTAL INDICATORS
            # ------------------------------------------------

            try:

                with st.spinner(
                    "Analysing Sentinel-2 indicators and Landsat surface temperature..."
                ):
                    environmental_indices, environmental_layers, temperature_results = _cached_env_analysis(
                        selected_latitude,
                        selected_longitude,
                        start_string,
                        gee_end_string,
                        selected_county,
                        30,
                    )

                if environmental_layers.get("image_count", 0) == 0:

                    st.warning(
                        "No suitable Sentinel-2 imagery was found "
                        "for this period. Try a longer date range."
                    )

                else:

                    # ----------------------------------------
                    # 7. SAVE ENVIRONMENTAL RESULTS
                    # ----------------------------------------

                    st.session_state.environmental_results = {

                        "indices": environmental_indices,

                        "layers": environmental_layers,

                        "temperature": temperature_results,

                        "start_date": start_string,

                        "end_date": end_string,

                        "study_area": selected_area,

                        "analysis_timestamp": datetime.now().isoformat()

                    }

                    st.session_state.last_analysis_date = (
                        datetime.now().strftime("%Y-%m-%d %H:%M")
                    )

                    st.success(
                        "Environmental analysis completed."
                    )

            except ValueError as e:

                st.warning(
                    f"{e} Try expanding the date range or selecting a broader study area."
                )

            except Exception as e:

                st.error(
                    f"Environmental analysis failed: {e}"
                )

    st.divider()

    # --------------------------------------------------------
    # 8. DISPLAY ENVIRONMENTAL RESULTS
    # --------------------------------------------------------

    environmental_results = st.session_state.environmental_results

    if isinstance(environmental_results, dict):

        indices = environmental_results.get("indices", {})

        temperature = environmental_results.get(
            "temperature",
            {}
        )

        layers = environmental_results.get("layers", {})

        st.subheader("Environmental Intelligence Results")

        # ----------------------------------------------------
        # 9. VEGETATION AND BUILT-UP INDICATORS
        # ----------------------------------------------------

        st.markdown("### Vegetation and Surface Indicators")

        ndvi = indices.get("average_ndvi")

        ndbi = indices.get("average_ndbi")

        indicator_col1, indicator_col2 = st.columns(2)

        with indicator_col1:

            if ndvi is not None:

                st.metric(
                    "Average Vegetation NDVI",
                    format_number(ndvi, 3)
                )

            else:

                st.metric(
                    "Average Vegetation NDVI",
                    "Unavailable"
                )

        with indicator_col2:

            if ndbi is not None:

                st.metric(
                    "Average Built-up NDBI",
                    format_number(ndbi, 3)
                )

            else:

                st.metric(
                    "Average Built-up NDBI",
                    "Unavailable"
                )

        st.caption(
            "These are spectral indicators, not direct measurements "
            "of vegetation species, crop productivity or building area."
        )

        st.divider()

        # ----------------------------------------------------
        # 10. LAND SURFACE TEMPERATURE
        # ----------------------------------------------------

        st.markdown("### Land Surface Temperature")

        if isinstance(temperature, dict):

            average_temperature = temperature.get(
                "average_temperature"
            )

            if average_temperature is not None:

                st.metric(
                    "Average Land Surface Temperature",
                    f"{format_number(average_temperature, 2)} °C"
                )

            else:

                st.warning(
                    temperature.get(
                        "message",
                        "Land surface temperature is unavailable "
                        "for the selected period."
                    )
                )

        else:

            st.info(
                "Temperature analysis is not available."
            )

        st.caption(
            "Land Surface Temperature (LST) represents the temperature "
            "of the Earth's surface observed by satellite. It is not "
            "the same as near-surface air temperature."
        )

        st.divider()

        # ----------------------------------------------------
        # 11. ENVIRONMENTAL MAP LAYERS
        # ----------------------------------------------------

        st.subheader("Environmental Map Visualisation")

        environmental_layer_options = [
            "True Colour",
            "NDVI",
            "NDBI",
            "Land Surface Temperature"
        ]

        environmental_layer = st.selectbox(
            "Select environmental layer",
            environmental_layer_options,
            key="environmental_layer_selector"
        )

        environmental_map = create_base_map(
            latitude=selected_latitude,
            longitude=selected_longitude,
            zoom=selected_zoom
        )

        environmental_layer_keys = {
            "True Colour": "true_colour",
            "NDVI": "ndvi",
            "NDBI": "ndbi"
        }

        if environmental_layer == "Land Surface Temperature":

            temperature_tile = temperature.get(
                "temperature_map"
            ) if isinstance(temperature, dict) else None

            if isinstance(temperature_tile, dict):

                temperature_tile = temperature_tile.get(
                    "tile_fetcher"
                )

            if hasattr(temperature_tile, "url_format"):

                temperature_tile = temperature_tile.url_format

            if isinstance(temperature_tile, str):

                add_satellite_tile_layer(
                    environmental_map,
                    temperature_tile,
                    "Land Surface Temperature"
                )

            else:

                st.warning(
                    "A temperature map is not available for this analysis."
                )

        else:

            layer_key = environmental_layer_keys[
                environmental_layer
            ]

            tile_data = layers.get(layer_key)

            if isinstance(tile_data, dict):

                tile_url = tile_data.get("tile_fetcher")

                if hasattr(tile_url, "url_format"):

                    tile_url = tile_url.url_format

                if isinstance(tile_url, str):

                    add_satellite_tile_layer(
                        environmental_map,
                        tile_url,
                        environmental_layer
                    )

            elif isinstance(tile_data, str):

                add_satellite_tile_layer(
                    environmental_map,
                    tile_data,
                    environmental_layer
                )

            else:

                st.warning(
                    "The selected environmental layer is unavailable."
                )


        # --------------------------------------------
        # SHARED GEOGRAPHICAL BOUNDARIES
        # --------------------------------------------

        add_administrative_boundaries(
            map_object=environmental_map,
            county=selected_county,
            sub_county=selected_sub_county,
            show_counties=True,
            show_subcounties=True,
            show_wards=True
        )

        # --------------------------------------------
        # MAP LAYER CONTROL
        # --------------------------------------------

        folium.LayerControl(
            collapsed=False
        ).add_to(environmental_map)


        display_folium_map(
            environmental_map,
            height=580,
            key="terralens_environmental_map"
        )

        # ----------------------------------------------------
        # 12. ANALYSIS METADATA
        # ----------------------------------------------------

        with st.expander("Environmental Analysis Information"):

            st.write(
                "**Study area:**",
                environmental_results.get("study_area", "N/A")
            )

            st.write(
                "**Start date:**",
                environmental_results.get("start_date", "N/A")
            )

            st.write(
                "**End date:**",
                environmental_results.get("end_date", "N/A")
            )

            st.write(
                "**Satellite source:** Sentinel-2 and Landsat 8/9"
            )

    else:

        st.info(
            "No environmental analysis is available yet. "
            "Configure your observation dates and run the analysis."
        )
    # --------------------------------------------------------
    # 13. RAINFALL INTELLIGENCE — CHIRPS VERSION 3
    # --------------------------------------------------------

    st.divider()

    st.subheader("Rainfall Intelligence 🌧️")

    st.caption(
        "Analyse accumulated rainfall across Kenya using "
        "CHIRPS Version 3 daily satellite precipitation data."
    )

    _latest_chirps_str = get_latest_chirps_date()
    st.info(
        f"CHIRPS Version 3 currently supports rainfall analysis "
        f"through {_latest_chirps_str} in this application."
    )

    rainfall_col1, rainfall_col2 = st.columns(2)

    with rainfall_col1:

        rainfall_start = st.date_input(
            "Rainfall start date",
            value=date(2026, 8, 1),
            min_value=date(1981, 1, 1),
            max_value=date(2026, 9, 30),
            key="rainfall_start_date"
        )

    with rainfall_col2:

        rainfall_end = st.date_input(
            "Rainfall end date",
            value=date(2026, 8, 31),
            min_value=date(1981, 1, 2),
            max_value=date(2026, 9, 30),
            key="rainfall_end_date"
        )

    st.caption(
        "Both selected dates are included in the analysis. "
        "The application automatically adjusts the end date "
        "for Earth Engine's exclusive date filtering."
    )

    run_rainfall = st.button(
        "🌧️ Run Rainfall Analysis",
        type="primary",
        use_container_width=True,
        key="run_rainfall_analysis"
    )

    if run_rainfall:

        if rainfall_start > rainfall_end:

            st.error(
                "The rainfall end date must not be earlier "
                "than the start date."
            )

        else:

            rainfall_start_string = (
                rainfall_start.strftime("%Y-%m-%d")
            )

            rainfall_end_string = (
                (rainfall_end + timedelta(days=1))
                .strftime("%Y-%m-%d")
            )

            try:

                with st.spinner(
                    "Processing CHIRPS rainfall observations..."
                ):

                    rainfall_results = get_rainfall_analysis(
                        start_date=rainfall_start_string,
                        end_date=rainfall_end_string,
                        county=selected_county
                    )

                st.session_state.rainfall_results = (
                    rainfall_results
                )
                st.session_state["county_rainfall_results"] = None
                st.session_state["monthly_rainfall_results"] = None
                st.session_state["rainfall_point_results"] = None
                st.session_state.rainfall_selected_end = (
    rainfall_end.strftime("%Y-%m-%d")
)

                st.success(
                    "Rainfall analysis completed successfully."
                )

            except Exception as e:

                st.error(
                    f"Rainfall analysis failed: {e}"
                )

    # --------------------------------------------------------
    # 14. DISPLAY RAINFALL RESULTS
    # --------------------------------------------------------

    rainfall_results = st.session_state.get(
        "rainfall_results"
    )

    if isinstance(rainfall_results, dict):

        st.markdown("### Rainfall Analysis Results")

        rainfall_metric1, rainfall_metric2, rainfall_metric3 = (
            st.columns(3)
        )

        with rainfall_metric1:

            _avg_rf = rainfall_results.get("average_rainfall_mm")
            st.metric(
                "Average Accumulated Rainfall",
                f"{float(_avg_rf):.2f} mm" if _avg_rf is not None else "N/A"
            )

        with rainfall_metric2:

            _img_cnt = rainfall_results.get("image_count")
            st.metric(
                "Daily Observations",
                _img_cnt if _img_cnt is not None else "N/A"
            )

        with rainfall_metric3:

            st.metric(
                "Spatial Resolution",
                "5.57 km"
            )

        st.caption(
            "Average accumulated rainfall represents the mean "
            "of the summed rainfall estimates across the selected "
            "study area and period."
        )

        # TERRALENS_RF_COVERAGE_GUARD_V1
        _req_m = rainfall_results.get("requested_month_count")
        _miss_m = rainfall_results.get("missing_month_count")
        _cov_pct = rainfall_results.get("coverage_percentage")
        if _req_m is not None or _miss_m is not None or _cov_pct is not None:
            _cov_txt = f"{float(_cov_pct):.2f}%" if _cov_pct is not None else "N/A"
            _miss_val = int(_miss_m or 0)
            _req_val = int(_req_m or 0)
            if _miss_val > 0:
                st.warning(
                    f"Partial rainfall period: {_cov_txt} coverage "
                    f"({_miss_val} of {_req_val} months missing)."
                )
            else:
                st.caption(
                    f"Rainfall coverage: {_cov_txt} ({_req_val} months requested)."
                )

        # ----------------------------------------------------
        # RAINFALL MAP
        # ----------------------------------------------------

        st.markdown("### Accumulated Rainfall Map")

        rainfall_map = create_base_map(
            latitude=selected_latitude,
            longitude=selected_longitude,
            zoom=selected_zoom
        )

        rainfall_tile = rainfall_results.get(
            "rainfall_map"
        )
        rainfall_map_output = None

        if isinstance(rainfall_tile, str):

            add_satellite_tile_layer(
                rainfall_map,
                rainfall_tile,
                "Accumulated Rainfall (mm)"
            )


            # ------------------------------------------------
            # SHARED GEOGRAPHICAL BOUNDARIES
            # ------------------------------------------------

            add_administrative_boundaries(
                map_object=rainfall_map,
                county=selected_county,
                sub_county=selected_sub_county,
                show_counties=True,
                show_subcounties=True,
                show_wards=True
            )



            folium.LayerControl(
                collapsed=False
            ).add_to(rainfall_map)

            rainfall_map_output = display_folium_map(
                rainfall_map,
                height=580,
                key="terralens_rainfall_map"
            )

        else:

            st.warning(
                "The rainfall map could not be generated."
            )

        # ----------------------------------------------------
        # KENYA-WIDE COUNTY RAINFALL COMPARISON
        # ----------------------------------------------------

        if selected_county is None or selected_county == "All Kenya":

            st.divider()

            st.markdown(
                "### Kenya County Rainfall Comparison"
            )

            st.caption(
                "Compare accumulated rainfall across Kenya's "
                "counties using the same CHIRPS observation period "
                "as the national rainfall map."
            )

            st.markdown("#### Contrasting Counties Rainfall Comparison")
            _rf_all_counties = get_kenya_county_names() if "get_kenya_county_names" in globals() else []
            if _rf_all_counties:
                _rc1, _rc2 = st.columns([1.0, 2.6])
                with _rc1:
                    _rc_n = st.number_input(
                        "Number of Contrasting Counties",
                        min_value=2,
                        max_value=min(15, max(2, len(_rf_all_counties))),
                        value=min(3, len(_rf_all_counties)),
                        step=1,
                        key="rain_subset_contrast_n",
                    )
                _rc_def = [
                    c for c in ["Kisumu", "Turkana", "Nyeri", "Tana River"] if c in _rf_all_counties
                ][: int(_rc_n)]
                if len(_rc_def) < int(_rc_n):
                    for _cn in _rf_all_counties:
                        if _cn not in _rc_def:
                            _rc_def.append(_cn)
                        if len(_rc_def) >= int(_rc_n):
                            break
                with _rc2:
                    _rc_chosen = st.multiselect(
                        f"Select or Type Up to {int(_rc_n)} Contrasting Counties",
                        _rf_all_counties,
                        default=_rc_def,
                        max_selections=int(_rc_n),
                        key="rain_subset_contrast_counties",
                    )

                if st.button("Compare Selected Contrasting Counties", key="run_rain_subset_contrast_btn"):
                    if rainfall_start > rainfall_end:
                        st.error("The rainfall end date must not be earlier than the start date.")
                    elif len(_rc_chosen) < 2:
                        st.warning("Select at least two contrasting counties to compare.")
                    else:
                        _existing_47 = st.session_state.get("county_rainfall_results")
                        _existing_stats = (
                            _existing_47.get("county_statistics", [])
                            if isinstance(_existing_47, dict)
                            else []
                        )
                        _existing_map = {
                            str(_item.get("county")).strip(): _item
                            for _item in _existing_stats
                            if isinstance(_item, dict) and _item.get("county")
                        }
                        _rf_s = rainfall_start.strftime("%Y-%m-%d")
                        _rf_e = (rainfall_end + timedelta(days=1)).strftime("%Y-%m-%d")
                        _sub_rows = []
                        _prog = st.progress(0.0, text="Comparing contrasting counties...")
                        for _idx, _cname in enumerate(_rc_chosen, start=1):
                            _prog.progress(
                                min(1.0, _idx / max(1, len(_rc_chosen))),
                                text=f"Fetching CHIRPS v3 rainfall for {_cname} ({_idx}/{len(_rc_chosen)})...",
                            )
                            if _cname in _existing_map and _existing_map[_cname].get("average_rainfall_mm") is not None:
                                _val = _existing_map[_cname]["average_rainfall_mm"]
                                _sub_rows.append(
                                    {
                                        "County": _cname,
                                        "Accumulated Rainfall (mm)": round(float(_val), 2),
                                        "Status": "Assessed",
                                    }
                                )
                            else:
                                try:
                                    _cres = get_rainfall_analysis(start_date=_rf_s, end_date=_rf_e, county=_cname) if "get_rainfall_analysis" in globals() else None
                                    _val = _cres.get("average_rainfall_mm") if isinstance(_cres, dict) else None
                                    _sub_rows.append(
                                        {
                                            "County": _cname,
                                            "Accumulated Rainfall (mm)": round(float(_val), 2) if _val is not None else None,
                                            "Status": "Assessed" if _val is not None else "Insufficient Data",
                                        }
                                    )
                                except Exception:
                                    _sub_rows.append(
                                        {
                                            "County": _cname,
                                            "Accumulated Rainfall (mm)": None,
                                            "Status": "Insufficient Data",
                                        }
                                    )
                        _prog.empty()
                        st.session_state["rain_contrast_comparison_rows"] = _sub_rows

                _saved_sub = st.session_state.get("rain_contrast_comparison_rows")
                if isinstance(_saved_sub, list) and len(_saved_sub) >= 2:
                    st.markdown("##### Contrasting Counties Rainfall Results")
                    st.dataframe(_saved_sub, use_container_width=True, hide_index=True)
                    _plot_sub = [
                        r for r in _saved_sub if r.get("Accumulated Rainfall (mm)") is not None
                    ]
                    if _plot_sub:
                        st.bar_chart({r["County"]: r["Accumulated Rainfall (mm)"] for r in _plot_sub})

    st.divider()

    # --------------------------------------------------------
    # 9. WORKSPACE INFORMATION
    # --------------------------------------------------------

    st.subheader("Workspace Information")

    st.info(
        "Project information is stored locally in "
        "'terralens_projects.json' inside your TerraLens AI "
        "project folder. Keep this file when backing up "
        "your project workspace."
    )

    st.caption(
        "Project records are stored separately from satellite "
        "analysis results. Creating a project does not automatically "
        "run or save a new satellite analysis."
    )

# ============================================================
# PART 12 — FINAL APPLICATION INTEGRATION
# ============================================================

# ------------------------------------------------------------
# 1. APPLICATION FOOTER
# ------------------------------------------------------------

st.divider()

footer_left, footer_right = st.columns([3, 1])

with footer_left:

    st.markdown(
        """
        <div style="
            padding: 12px 0;
            color: #94a3b8;
            font-size: 13px;
        ">
            <strong style="color: #38bdf8;">
                TerraLens AI
            </strong>
            — Geospatial Intelligence Platform
            <br>
            Turning satellite data into geographical intelligence.
        </div>
        """,
        unsafe_allow_html=True
    )

with footer_right:

    st.markdown(
        f"""
        <div style="
            text-align: right;
            padding: 12px 0;
            color: #64748b;
            font-size: 12px;
        ">
            Version {APP_VERSION}
            <br>
            © {datetime.now().year} TerraLens AI
        </div>
        """,
        unsafe_allow_html=True
    )


# ------------------------------------------------------------
# 2. PLATFORM STATUS
# ------------------------------------------------------------

with st.expander("Platform Information"):

    st.write("**Application:**", APP_NAME)

    st.write("**Version:**", APP_VERSION)

    st.write("**Initial country:**", COUNTRY_NAME)

    st.write(
        "**Earth Engine:**",
        "Connected" if st.session_state.gee_connected
        else "Not connected"
    )

    st.write(
        "**Gemini AI:**",
        "API key detected" if GEMINI_API_KEY
        else "API key not detected"
    )

    st.caption(
        "TerraLens AI combines geospatial analysis, "
        "satellite imagery and AI-assisted interpretation."
    )


# ------------------------------------------------------------
# 3. FINAL NAVIGATION FALLBACK
# ------------------------------------------------------------


if page == "Agricultural Intelligence":
    from app_pages.sector_intelligence import render_agricultural_intelligence
    render_agricultural_intelligence()

elif page == "Urban Intelligence":
    from app_pages.sector_intelligence import render_urban_intelligence
    render_urban_intelligence()

elif page == "AI Analysis Centre":
    from app_pages.ai_analysis_centre import render_ai_analysis_centre
    render_ai_analysis_centre()

elif page == "Reports Centre":
    from app_pages.reports_centre import render_reports_centre
    render_reports_centre()

elif page == "TerraLens AI Assistant":
    from app_pages.ai_assistant import render_ai_assistant
    render_ai_assistant(generate_gemini_response)

if page not in APP_PAGES:

    st.error(
        "The selected application module could not be found."
    )

    st.info(
        "Please select an available module from the sidebar."
    )


# ------------------------------------------------------------
# END OF TERRALENS AI APP.PY
# ------------------------------------------------------------
