import streamlit as st
import folium
from streamlit_folium import st_folium

st.title("TerraLens Map Test")

test_map = folium.Map(
    location=[-1.286389, 36.817223],
    zoom_start=12
)

folium.Marker(
    [-1.286389, 36.817223],
    tooltip="Nairobi"
).add_to(test_map)

st_folium(test_map, width=700, height=500)