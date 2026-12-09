import ee
from datetime import date


# ============================================================
# TERRALENS AI — GOOGLE EARTH ENGINE ENGINE
# ============================================================

EARTH_ENGINE_PROJECT = "terralens-ai"

ADMIN_AREAS_DATASET = "FAO/GAUL/2025/level1"
SUBCOUNTY_AREAS_DATASET = "FAO/GAUL/2025/level2"
SENTINEL2_DATASET = "COPERNICUS/S2_SR_HARMONIZED"

LANDSAT8_DATASET = "LANDSAT/LC08/C02/T1_L2"

LANDSAT9_DATASET = "LANDSAT/LC09/C02/T1_L2"


# ============================================================
# 1. EARTH ENGINE CONNECTION
# ============================================================

def initialize_earth_engine():
    """
    Initialize Google Earth Engine using Streamlit secrets on cloud deployments,
    falling back to local Earth Engine credentials when running locally.
    """
    import json
    import os
    from pathlib import Path
    from google.oauth2.credentials import Credentials

    project = EARTH_ENGINE_PROJECT
    credentials = None

    try:
        import streamlit as st
        sec = getattr(st, "secrets", None)
        if sec is not None:
            project = sec.get("GEE_PROJECT") or sec.get("EARTH_ENGINE_PROJECT") or project
            gee_cfg = sec.get("gee") or sec.get("earthengine") or sec.get("gee_service_account")
            if gee_cfg:
                cfg_dict = dict(gee_cfg)
                if "client_email" in cfg_dict and "private_key" in cfg_dict:
                    credentials = ee.ServiceAccountCredentials(
                        cfg_dict["client_email"],
                        key_data=cfg_dict["private_key"],
                    )
                elif "refresh_token" in cfg_dict:
                    client_id = cfg_dict.get("client_id") or getattr(ee.oauth, "CLIENT_ID", "")
                    client_secret = cfg_dict.get("client_secret") or getattr(ee.oauth, "CLIENT_SECRET", "")
                    token_uri = cfg_dict.get("token_uri") or "https://oauth2.googleapis.com/token"
                    scopes = cfg_dict.get("scopes") or ["https://www.googleapis.com/auth/earthengine"]

                    cred_file = Path(ee.oauth.get_credentials_path())
                    cred_file.parent.mkdir(parents=True, exist_ok=True)
                    payload = {
                        "refresh_token": cfg_dict["refresh_token"],
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "token_uri": token_uri,
                        "scopes": list(scopes),
                        "type": "authorized_user",
                    }
                    cred_file.write_text(json.dumps(payload), encoding="utf-8")

                    credentials = Credentials(
                        token=None,
                        refresh_token=cfg_dict["refresh_token"],
                        token_uri=token_uri,
                        client_id=client_id,
                        client_secret=client_secret,
                        scopes=list(scopes),
                    )
            elif sec.get("GEE_SERVICE_ACCOUNT_JSON"):
                sa = json.loads(sec["GEE_SERVICE_ACCOUNT_JSON"])
                credentials = ee.ServiceAccountCredentials(
                    sa["client_email"],
                    key_data=sa["private_key"],
                )
    except Exception:
        pass

    if not project:
        project = os.getenv("GEE_PROJECT") or os.getenv("EARTH_ENGINE_PROJECT") or EARTH_ENGINE_PROJECT

    try:
        if credentials is not None:
            ee.Initialize(credentials=credentials, project=project)
        else:
            ee.Initialize(project=project)

        return (
            True,
            "Google Earth Engine connected successfully."
        )

    except Exception as error:

        return (
            False,
            (
                "Earth Engine connection failed. "
                "Confirm that Earth Engine authentication "
                "has been completed and that the project "
                f"'{project}' is enabled. "
                f"Details: {error}"
            )
        )


# ============================================================
# 2. KENYA ADMINISTRATIVE BOUNDARIES
# ============================================================

def get_kenya_admin_areas():
    """
    Retrieve Kenya's first-level administrative areas
    from FAO GAUL 2025.
    """

    areas = (
        ee.FeatureCollection(ADMIN_AREAS_DATASET)
        .filter(
            ee.Filter.eq("GAUL0_NAME", "Kenya")
        )
    )

    return areas


def get_kenya_admin_areas_geojson(max_error=1000):
    """
    Retrieve simplified Kenya county boundaries
    as GeoJSON for interactive Folium maps.
    """

    areas = get_kenya_admin_areas()

    simplified_areas = areas.map(
        lambda feature: ee.Feature(feature).setGeometry(
            ee.Feature(feature)
            .geometry()
            .simplify(max_error)
        )
    )

    geojson = simplified_areas.getInfo()

    valid_features = []

    for feature in geojson.get("features", []):

        geometry = feature.get("geometry", {})

        if geometry is None:
            continue

        if geometry.get("type") == "GeometryCollection":

            polygon_components = []

            for item in geometry.get("geometries", []):

                if item.get("type") == "Polygon":

                    polygon_components.append(
                        item.get("coordinates", [])
                    )

                elif item.get("type") == "MultiPolygon":

                    polygon_components.extend(
                        item.get("coordinates", [])
                    )

            if len(polygon_components) == 1:

                feature["geometry"] = {
                    "type": "Polygon",
                    "coordinates": polygon_components[0]
                }

            elif len(polygon_components) > 1:

                feature["geometry"] = {
                    "type": "MultiPolygon",
                    "coordinates": polygon_components
                }

            else:
                continue

        elif geometry.get("type") not in [
            "Polygon",
            "MultiPolygon"
        ]:
            continue

        valid_features.append(feature)

    geojson["features"] = valid_features

    return geojson


def get_kenya_boundary():
    """
    Create the Kenya national study boundary by combining
    the available first-level administrative geometries.
    """

    areas = get_kenya_admin_areas()

    area_count = areas.size().getInfo()

    if area_count == 0:

        raise ValueError(
            "Kenya's administrative boundaries "
            "could not be retrieved from FAO GAUL 2025."
        )

    return areas.geometry()


def get_kenya_counties():
    """
    Return Kenya's available first-level administrative
    areas. These are used for the county-selection interface.
    """

    return get_kenya_admin_areas()


def get_kenya_county_names():
    """
    Return the sorted names of Kenya's available
    first-level administrative areas.
    """

    areas = get_kenya_counties()

    names = (
        areas
        .aggregate_array("GAUL1_NAME")
        .distinct()
        .sort()
        .getInfo()
    )

    if not names:

        raise ValueError(
            "No Kenya administrative area names were returned."
        )

    return names


def get_kenya_subcounties(county):
    """
    Retrieve Level 2 administrative areas
    belonging to a selected Kenyan county.
    """

    if not county or county == "All Kenya":
        return ee.FeatureCollection([])

    areas = (
        ee.FeatureCollection(SUBCOUNTY_AREAS_DATASET)
        .filter(ee.Filter.eq("GAUL0_NAME", "Kenya"))
        .filter(ee.Filter.eq("GAUL1_NAME", county))
    )

    return areas


def get_kenya_subcounty_names(county):
    """
    Return sorted sub-county names for a selected county.
    """

    areas = get_kenya_subcounties(county)

    names = (
        areas.aggregate_array("GAUL2_NAME")
        .distinct()
        .sort()
        .getInfo()
    )

    return names or []


def get_kenya_subcounty_geojson(county, max_error=1000):
    """
    Retrieve simplified sub-county boundaries
    for display on the interactive map.
    """

    areas = get_kenya_subcounties(county)

    simplified_areas = areas.map(
        lambda feature: ee.Feature(feature).setGeometry(
            ee.Feature(feature).geometry().simplify(max_error)
        )
    )

    geojson = simplified_areas.getInfo()

    valid_features = []

    for feature in geojson.get("features", []):

        geometry = feature.get("geometry")

        if not isinstance(geometry, dict):
            continue

        if geometry.get("type") == "GeometryCollection":

            polygon_components = []

            for item in geometry.get("geometries", []):

                if item.get("type") == "Polygon":

                    polygon_components.append(
                        item.get("coordinates", [])
                    )

                elif item.get("type") == "MultiPolygon":

                    polygon_components.extend(
                        item.get("coordinates", [])
                    )

            if len(polygon_components) == 1:

                feature["geometry"] = {
                    "type": "Polygon",
                    "coordinates": polygon_components[0]
                }

            elif len(polygon_components) > 1:

                feature["geometry"] = {
                    "type": "MultiPolygon",
                    "coordinates": polygon_components
                }

            else:
                continue

        elif geometry.get("type") not in (
            "Polygon",
            "MultiPolygon"
        ):
            continue

        if feature["geometry"].get("coordinates"):
            valid_features.append(feature)

    return {
        "type": "FeatureCollection",
        "features": valid_features
    }


def get_study_area_geometry(county=None, sub_county=None):
    """
    Return the geometry for Kenya, a selected county,
    or a selected sub-county.
    """

    if county is None or county == "All Kenya":
        return get_kenya_boundary()

    if sub_county:

        areas = get_kenya_subcounties(county)

        selected_area = areas.filter(
            ee.Filter.eq("GAUL2_NAME", sub_county)
        )

        area_count = selected_area.size().getInfo()

        if area_count == 0:
            raise ValueError(
                f"Sub-county '{sub_county}' was not found "
                f"within {county}."
            )

        return selected_area.geometry()

    areas = get_kenya_counties()

    selected_area = areas.filter(
        ee.Filter.eq("GAUL1_NAME", county)
    )

    area_count = selected_area.size().getInfo()

    if area_count == 0:
        raise ValueError(
            f"County '{county}' was not found."
        )

    return selected_area.geometry()


def get_study_area_map_info(county=None, sub_county=None):
    geometry = get_study_area_geometry(
        county,
        sub_county
    )

    centroid = (
        geometry.centroid(maxError=1000)
        .coordinates()
        .getInfo()
    )

    is_national = county is None or county == "All Kenya"

    if is_national:
        zoom = 6
    elif sub_county:
        zoom = 11
    else:
        zoom = 9

    return {
        "latitude": centroid[1],
        "longitude": centroid[0],
        "zoom": zoom
    }

# ============================================================
# 3. SENTINEL-2 CLOUD MASKING
# ============================================================

def mask_sentinel2_clouds(image):
    """
    Remove no-data, defective, cloud shadow, unclassified,
    cloud, cirrus and snow pixels using the Sentinel-2 SCL.
    """

    scl = image.select("SCL")

    cloud_mask = (
        scl.neq(0)
        .And(scl.neq(1))
        .And(scl.neq(3))
        .And(scl.neq(7))
        .And(scl.neq(8))
        .And(scl.neq(9))
        .And(scl.neq(10))
        .And(scl.neq(11))
    )

    return image.updateMask(cloud_mask)


# ============================================================
# 4. SENTINEL-2 IMAGE COLLECTION
# ============================================================

def get_sentinel2_collection(
    latitude,
    longitude,
    start_date,
    end_date,
    county=None,
    cloud_percentage=20,
    sub_county=None
):
    """
    Retrieve cloud-filtered Sentinel-2 surface reflectance
    imagery for the selected Kenya study area.

    The latitude and longitude parameters are retained for
    compatibility with the application interface.
    The selected administrative geometry determines the
    analysis area.
    """

    study_area = get_study_area_geometry(
        county,
        sub_county
    )

    cloud_percentage = max(
        0,
        min(100, int(cloud_percentage))
    )

    collection = (

        ee.ImageCollection(SENTINEL2_DATASET)

        .filterBounds(study_area)

        .filterDate(start_date, end_date)

        .filter(
            ee.Filter.lte(
                "CLOUDY_PIXEL_PERCENTAGE",
                cloud_percentage
            )
        )

        .map(mask_sentinel2_clouds)

    )

    return collection


# ============================================================
# 5. NDVI AND NDBI ANALYSIS
# ============================================================

def analyze_sentinel2_indices(
    latitude,
    longitude,
    start_date,
    end_date,
    radius_km=10,
    county=None,
    cloud_percentage=20,
    sub_county=None
):
    """
    Calculate mean Sentinel-2 spectral indices:
    NDVI, NDBI, NDWI, EVI, SAVI and BSI.
    """

    study_area = get_study_area_geometry(
        county,
        sub_county
    )

    collection = get_sentinel2_collection(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        county=county,
        cloud_percentage=cloud_percentage,
        sub_county=sub_county
    )

    image_count = collection.size().getInfo()

    if image_count == 0:
        raise ValueError(
            "No Sentinel-2 imagery is available "
            "for the selected analysis period."
        )

    # --------------------------------------------------------
    # LATEST VALID-PIXEL SENTINEL-2 COMPOSITE
    # --------------------------------------------------------

    # Sort observations from oldest to newest.
    # Newer valid pixels take priority in the mosaic.

    recent_collection = collection.sort(
        "system:time_start",
        True
    )

    composite = (
        recent_collection
        .mosaic()
        .clip(study_area)
    )

    # Sentinel-2 bands
    blue = composite.select("B2").divide(10000)
    green = composite.select("B3").divide(10000)
    red = composite.select("B4").divide(10000)
    nir = composite.select("B8").divide(10000)
    swir = composite.select("B11").divide(10000)

    # NDVI: Vegetation greenness
    ndvi = composite.expression(
        "(nir - red) / (nir + red)",
        {"nir": nir, "red": red}
    ).rename("NDVI")

    # NDBI: Built-up surface response
    ndbi = composite.expression(
        "(swir - nir) / (swir + nir)",
        {"swir": swir, "nir": nir}
    ).rename("NDBI")

    # NDWI: Surface water detection
    ndwi = composite.expression(
        "(green - nir) / (green + nir)",
        {"green": green, "nir": nir}
    ).rename("NDWI")

    # EVI: Enhanced vegetation index
    evi = composite.expression(
        "2.5 * (nir - red) / "
        "(nir + 6 * red - 7.5 * blue + 1)",
        {
            "nir": nir,
            "red": red,
            "blue": blue
        }
    ).rename("EVI")

    # SAVI: Soil-adjusted vegetation index
    savi = composite.expression(
        "1.5 * (nir - red) / (nir + red + 0.5)",
        {"nir": nir, "red": red}
    ).rename("SAVI")

    # BSI: Bare soil index
    bsi = composite.expression(
        "((swir + red) - (nir + blue)) / "
        "((swir + red) + (nir + blue))",
        {
            "swir": swir,
            "red": red,
            "nir": nir,
            "blue": blue
        }
    ).rename("BSI")

    combined_indices = (
        ndvi
        .addBands(ndbi)
        .addBands(ndwi)
        .addBands(evi)
        .addBands(savi)
        .addBands(bsi)
    )

    is_national = (
        county is None or county == "All Kenya"
    )

    analysis_scale = (
        1000 if is_national else 30
    )

    averages = combined_indices.reduceRegion(
        reducer=ee.Reducer.mean(),
        geometry=study_area,
        scale=analysis_scale,
        maxPixels=1e13,
        bestEffort=True,
        tileScale=4
    ).getInfo()

    return {
        "image_count": image_count,
        "average_ndvi": averages.get("NDVI"),
        "average_ndbi": averages.get("NDBI"),
        "average_ndwi": averages.get("NDWI"),
        "average_evi": averages.get("EVI"),
        "average_savi": averages.get("SAVI"),
        "average_bsi": averages.get("BSI"),
        "study_area": (
            "All Kenya"
            if is_national
            else (
                f"{sub_county}, {county}"
                if sub_county
                else county
            )
        ),
        "analysis_scale": analysis_scale,
        "cloud_percentage": cloud_percentage
    }


# ============================================================
# SENTINEL-2 POINT-LEVEL SPECTRAL INSPECTOR
# ============================================================

def get_point_spectral_indicators(
    latitude,
    longitude,
    start_date,
    end_date,
    county=None,
    cloud_percentage=80,
    sub_county=None
):
    """
    Retrieve Sentinel-2 spectral indicator values
    at a specific clicked map location.

    Returns:
    NDVI, NDBI, NDWI, EVI, SAVI, BSI,
    and True Colour band reflectance values.
    """

    try:

        # --------------------------------------------
        # 1. SELECT THE CLICKED LOCATION
        # --------------------------------------------

        point = ee.Geometry.Point([
            longitude,
            latitude
        ])

        # --------------------------------------------
        # 2. RETRIEVE SENTINEL-2 IMAGERY
        # --------------------------------------------

        collection = get_sentinel2_collection(
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            county=county,
            cloud_percentage=cloud_percentage,
            sub_county=sub_county
        )
        collection = collection.filterBounds(point)

        image_count = collection.size().getInfo()

        if image_count == 0:
            raise ValueError(
                "No Sentinel-2 imagery is available "
                "for this location and observation period."
            )

        # ------------------------------------------------
        # LATEST VALID-PIXEL COMPOSITE
        # Keep point inspection consistent with main analysis
        # ------------------------------------------------

        recent_collection = collection.sort(
            "system:time_start",
            True
        )

        composite = recent_collection.mosaic()

        # --------------------------------------------
        # 3. PREPARE SPECTRAL BANDS
        # --------------------------------------------

        blue = composite.select("B2").divide(10000)
        green = composite.select("B3").divide(10000)
        red = composite.select("B4").divide(10000)
        nir = composite.select("B8").divide(10000)
        swir = composite.select("B11").divide(10000)

        # --------------------------------------------
        # 4. CALCULATE SPECTRAL INDICATORS
        # --------------------------------------------

        ndvi = composite.expression(
            "(nir - red) / (nir + red)",
            {"nir": nir, "red": red}
        ).rename("NDVI")

        ndbi = composite.expression(
            "(swir - nir) / (swir + nir)",
            {"swir": swir, "nir": nir}
        ).rename("NDBI")

        ndwi = composite.expression(
            "(green - nir) / (green + nir)",
            {"green": green, "nir": nir}
        ).rename("NDWI")

        evi = composite.expression(
            "2.5 * (nir - red) / "
            "(nir + 6 * red - 7.5 * blue + 1)",
            {
                "nir": nir,
                "red": red,
                "blue": blue
            }
        ).rename("EVI")

        savi = composite.expression(
            "1.5 * (nir - red) / (nir + red + 0.5)",
            {"nir": nir, "red": red}
        ).rename("SAVI")

        bsi = composite.expression(
            "((swir + red) - (nir + blue)) / "
            "((swir + red) + (nir + blue))",
            {
                "swir": swir,
                "red": red,
                "nir": nir,
                "blue": blue
            }
        ).rename("BSI")

        # --------------------------------------------
        # 5. COMBINE INDICES AND TRUE COLOUR BANDS
        # --------------------------------------------

        point_image = (
            ndvi
            .addBands(ndbi)
            .addBands(ndwi)
            .addBands(evi)
            .addBands(savi)
            .addBands(bsi)
            .addBands(red.rename("B4_Red"))
            .addBands(green.rename("B3_Green"))
            .addBands(blue.rename("B2_Blue"))
        )

        # --------------------------------------------
        # 6. SAMPLE THE CLICKED LOCATION
        # --------------------------------------------

        sampled = point_image.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=20,
            maxPixels=1e6
        ).getInfo()

        if not sampled:
            raise ValueError(
                "No valid satellite pixel was found "
                "at the selected location."
            )

        if sampled.get("NDVI") is None:
            raise ValueError(
                "The selected location has no valid "
                "cloud-masked Sentinel-2 observation."
            )

        return {
            "image_count": image_count,
            "NDVI": sampled.get("NDVI"),
            "NDBI": sampled.get("NDBI"),
            "NDWI": sampled.get("NDWI"),
            "EVI": sampled.get("EVI"),
            "SAVI": sampled.get("SAVI"),
            "BSI": sampled.get("BSI"),
            "B4_Red": sampled.get("B4_Red"),
            "B3_Green": sampled.get("B3_Green"),
            "B2_Blue": sampled.get("B2_Blue"),
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date,
            "end_date": end_date,
            "source": "Sentinel-2 SR Harmonized"
        }

    except Exception as error:

        raise RuntimeError(
            f"Point spectral inspection failed: {error}"
        ) from error


# ============================================================
# 6. SENTINEL-2 MAP LAYERS
# ============================================================

def get_sentinel2_map_layers(
    latitude,
    longitude,
    start_date,
    end_date,
    county=None,
    cloud_percentage=20,
    sub_county=None
):
    """
    Generate Sentinel-2 map tiles for:
    True Colour, NDVI, NDBI, NDWI, EVI, SAVI and BSI.
    """

    study_area = get_study_area_geometry(
        county,
        sub_county
    )

    collection = get_sentinel2_collection(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        county=county,
        cloud_percentage=cloud_percentage,
        sub_county=sub_county
    )

    image_count = collection.size().getInfo()

    if image_count == 0:
        raise ValueError(
            "No Sentinel-2 imagery is available "
            "for the selected map period."
        )
    # --------------------------------------------------------
    # LATEST AVAILABLE SENTINEL-2 OBSERVATION
    # --------------------------------------------------------

    latest_image = (
        collection
        .sort("system:time_start", False)
        .first()
    )

    latest_acquisition_datetime = (
        ee.Date(
            latest_image.get("system:time_start")
        )
        .format("YYYY-MM-dd HH:mm")
        .getInfo()
    )

    latest_scene_cloud_percentage = (
        latest_image
        .get("CLOUDY_PIXEL_PERCENTAGE")
        .getInfo()
    )

    latest_scene_id = (
        latest_image
        .get("system:index")
        .getInfo()
    )


    # --------------------------------------------------------
    # LATEST VALID-PIXEL SENTINEL-2 COMPOSITE
    # --------------------------------------------------------

    # Sort observations from oldest to newest.
    # Earth Engine mosaic gives priority to the last image.
    # Therefore, the newest valid, unmasked pixels take priority.

    recent_collection = collection.sort(
        "system:time_start",
        True
    )

    composite = (
        recent_collection
        .mosaic()
        .clip(study_area)
    )
    # --------------------------------------------------------
    # SENTINEL-2 VALID PIXEL COVERAGE
    # --------------------------------------------------------

    # Use a coarser scale for national analysis to
    # keep Earth Engine calculations efficient.

    coverage_scale = (
        1000
        if county is None or county == "All Kenya"
        else 100
    )

    # Calculate total study area and area containing
    # valid Sentinel-2 pixels.

    total_area = ee.Image.pixelArea().rename(
        "total_area_m2"
    )

    valid_area = (
        ee.Image.pixelArea()
        .updateMask(composite.select("B4").mask())
        .rename("valid_area_m2")
    )

    coverage_image = total_area.addBands(valid_area)

    coverage_stats = coverage_image.reduceRegion(
        reducer=ee.Reducer.sum(),
        geometry=study_area,
        scale=coverage_scale,
        maxPixels=1e13,
        tileScale=4
    ).getInfo()

    total_area_value = coverage_stats.get(
        "total_area_m2"
    )

    valid_area_value = coverage_stats.get(
        "valid_area_m2"
    )

    if total_area_value and total_area_value > 0:

        valid_coverage_percentage = round(
            (
                (valid_area_value or 0)
                / total_area_value
            ) * 100,
            2
        )

    else:

        valid_coverage_percentage = None

    # Sentinel-2 reflectance bands scaled to 0-1
    blue = composite.select("B2").divide(10000)
    green = composite.select("B3").divide(10000)
    red = composite.select("B4").divide(10000)
    nir = composite.select("B8").divide(10000)
    swir = composite.select("B11").divide(10000)

    # NDVI
    ndvi = composite.expression(
        "(nir - red) / (nir + red)",
        {"nir": nir, "red": red}
    ).rename("NDVI")

    # NDBI
    ndbi = composite.expression(
        "(swir - nir) / (swir + nir)",
        {"swir": swir, "nir": nir}
    ).rename("NDBI")

    # NDWI
    ndwi = composite.expression(
        "(green - nir) / (green + nir)",
        {"green": green, "nir": nir}
    ).rename("NDWI")

    # EVI
    evi = composite.expression(
        "2.5 * (nir - red) / "
        "(nir + 6 * red - 7.5 * blue + 1)",
        {
            "nir": nir,
            "red": red,
            "blue": blue
        }
    ).rename("EVI")

    # SAVI
    savi = composite.expression(
        "1.5 * (nir - red) / (nir + red + 0.5)",
        {"nir": nir, "red": red}
    ).rename("SAVI")

    # BSI
    bsi = composite.expression(
        "((swir + red) - (nir + blue)) / "
        "((swir + red) + (nir + blue))",
        {
            "swir": swir,
            "red": red,
            "nir": nir,
            "blue": blue
        }
    ).rename("BSI")

    # Shared colour scale for normalized indices
    vegetation_palette = [
        "8c510a",
        "d8b365",
        "f6e8c3",
        "c7eae5",
        "5ab4ac",
        "01665e"
    ]

    index_palette = [
        "2166ac",
        "67a9cf",
        "f7f7f7",
        "ef8a62",
        "b2182b"
    ]

    soil_palette = [
        "2166ac",
        "67a9cf",
        "f7f7f7",
        "d8b365",
        "a6611a"
    ]

    # Create map tiles
    true_colour_map = composite.getMapId({
        "bands": ["B4", "B3", "B2"],
        "min": 0,
        "max": 3000,
        "gamma": 1.3
    })

    ndvi_map = ndvi.getMapId({
        "min": -1,
        "max": 1,
        "palette": vegetation_palette
    })

    ndbi_map = ndbi.getMapId({
        "min": -1,
        "max": 1,
        "palette": index_palette
    })

    ndwi_map = ndwi.getMapId({
        "min": -1,
        "max": 1,
        "palette": [
            "8c510a",
            "d8b365",
            "f6e8c3",
            "c7eae5",
            "5ab4ac",
            "01665e"
        ]
    })

    evi_map = evi.getMapId({
        "min": -1,
        "max": 1,
        "palette": vegetation_palette
    })

    savi_map = savi.getMapId({
        "min": -1,
        "max": 1,
        "palette": vegetation_palette
    })

    bsi_map = bsi.getMapId({
        "min": -1,
        "max": 1,
        "palette": soil_palette
    })

    is_national = (
        county is None or county == "All Kenya"
    )

    return {
        "image_count": image_count,
        "valid_coverage_percentage": (
            valid_coverage_percentage
        ),

        "coverage_scale": coverage_scale,

        "true_colour": (
            true_colour_map["tile_fetcher"].url_format
        ),

        "ndvi": (
            ndvi_map["tile_fetcher"].url_format
        ),

        "ndbi": (
            ndbi_map["tile_fetcher"].url_format
        ),

        "ndwi": (
            ndwi_map["tile_fetcher"].url_format
        ),

        "evi": (
            evi_map["tile_fetcher"].url_format
        ),

        "savi": (
            savi_map["tile_fetcher"].url_format
        ),

        "bsi": (
            bsi_map["tile_fetcher"].url_format
        ),

        "study_area": (
            "All Kenya"
            if is_national
            else (
                f"{sub_county}, {county}"
                if sub_county
                else county
            )
        ),

        "county": (
            None if is_national else county
        ),

        "sub_county": sub_county,

        "cloud_percentage": cloud_percentage,

        "latest_acquisition_datetime_utc": (
            latest_acquisition_datetime
        ),

        "latest_scene_cloud_percentage": (
            latest_scene_cloud_percentage
        ),

        "latest_scene_id": latest_scene_id
    }


# ============================================================
# 7. LANDSAT CLOUD MASKING AND TEMPERATURE
# ============================================================

def mask_landsat_clouds(image):
    """
    Mask invalid pixels, dilated clouds, cirrus,
    cloud, cloud shadow and snow using QA_PIXEL.
    """

    qa = image.select("QA_PIXEL")

    clear_mask = qa.bitwiseAnd(63).eq(0)

    return image.updateMask(clear_mask)


def calculate_landsat_temperature(image):
    """
    Convert Landsat Collection 2 Level 2 surface
    temperature to degrees Celsius.
    """

    temperature = (

        image.select("ST_B10")

        .multiply(0.00341802)

        .add(149.0)

        .subtract(273.15)

        .rename("LST_Celsius")

    )

    return (

        temperature

        .updateMask(
            temperature.gt(-50).And(
                temperature.lt(80)
            )
        )

        .copyProperties(
            image,
            ["system:time_start"]
        )

    )

# ============================================================
# LAND SURFACE TEMPERATURE CLASSIFICATION
# ============================================================

def classify_land_surface_temperature(temperature_image):
    """
    Classify land surface temperature into four categories.

    1 = Cool       (< 20°C)
    2 = Moderate   (20°C to < 30°C)
    3 = Warm       (30°C to < 40°C)
    4 = Hot        (>= 40°C)
    """

    classified = (
        ee.Image(temperature_image)
        .select("LST_Celsius")
        .expression(
            """
            (b(0) < 20) ? 1 :
            (b(0) < 30) ? 2 :
            (b(0) < 40) ? 3 : 4
            """
        )
        .rename("LST_Class")
        .toByte()
    )

    return classified


# ============================================================
# LAND SURFACE TEMPERATURE ANALYSIS
# ============================================================

def get_land_surface_temperature(
    latitude,
    longitude,
    start_date,
    end_date,
    radius_km=10,
    county=None,
    sub_county=None
):
    """
    Estimate land surface temperature using Landsat 8
    and Landsat 9 Collection 2 Level 2 observations.

    Results are expressed in degrees Celsius.

    Important:
    Land surface temperature is not air temperature.
    Landsat thermal observations have approximately
    100 m native resolution, although products are
    distributed on a 30 m grid.
    """

    if county is None or county == "All Kenya":
        study_area_name = "All Kenya"
    elif sub_county:
        study_area_name = f"{sub_county}, {county}"
    else:
        study_area_name = county

    try:

        # --------------------------------------------
        # STUDY AREA
        # --------------------------------------------

        study_area = get_study_area_geometry(
            county,
            sub_county
        )

        is_national = (
            county is None or county == "All Kenya"
        )

        analysis_scale = (
            1000 if is_national else 30
        )

        # --------------------------------------------
        # LOAD LANDSAT 8 AND LANDSAT 9
        # --------------------------------------------

        landsat8 = (
            ee.ImageCollection(LANDSAT8_DATASET)
            .filterBounds(study_area)
            .filterDate(start_date, end_date)
        )

        landsat9 = (
            ee.ImageCollection(LANDSAT9_DATASET)
            .filterBounds(study_area)
            .filterDate(start_date, end_date)
        )

        # --------------------------------------------
        # MERGE COLLECTIONS AND MASK CLOUDS
        # --------------------------------------------

        collection = (
            landsat8
            .merge(landsat9)
            .map(mask_landsat_clouds)
        )

        image_count = collection.size().getInfo()

        # --------------------------------------------
        # HANDLE EMPTY COLLECTION
        # --------------------------------------------

        if image_count == 0:

            return {
                "image_count": 0,
                "average_temperature": None,
                "temperature_map": None,
                "classification_map": None,
                "class_area_stats": {},
                "study_area": study_area_name,
                "analysis_scale": analysis_scale,
                "latest_acquisition_datetime_utc": None,
                "latest_satellite": None,
                "latest_scene_cloud_percentage": None,
                "latest_scene_id": None,
                "message": (
                    "No Landsat 8 or Landsat 9 images "
                    "were found for this date range."
                )
            }

        # --------------------------------------------
        # LATEST LANDSAT OBSERVATION METADATA
        # --------------------------------------------

        latest_image = (
            collection
            .sort("system:time_start", False)
            .first()
        )

        latest_acquisition_datetime = (
            ee.Date(
                latest_image.get("system:time_start")
            )
            .format("YYYY-MM-dd HH:mm")
            .getInfo()
        )

        latest_satellite = (
            latest_image
            .get("SPACECRAFT_ID")
            .getInfo()
        )

        latest_scene_cloud_percentage = (
            latest_image
            .get("CLOUD_COVER")
            .getInfo()
        )

        latest_scene_id = (
            latest_image
            .get("system:index")
            .getInfo()
        )

        # --------------------------------------------
        # LANDSAT TEMPERATURE PROCESSING
        # --------------------------------------------

        temperature_collection = collection.map(
            calculate_landsat_temperature
        )

        mean_temperature = (
            temperature_collection
            .mean()
            .clip(study_area)
        )

        # --------------------------------------------
        # CALCULATE MEAN STUDY AREA TEMPERATURE
        # --------------------------------------------

        temperature_value = (
            mean_temperature
            .reduceRegion(
                reducer=ee.Reducer.mean(),
                geometry=study_area,
                scale=analysis_scale,
                maxPixels=1e13,
                bestEffort=True,
                tileScale=4
            )
            .get("LST_Celsius")
            .getInfo()
        )

        if temperature_value is None:

            return {
                "image_count": image_count,
                "average_temperature": None,
                "temperature_map": None,
                "classification_map": None,
                "class_area_stats": {},
                "study_area": study_area_name,
                "analysis_scale": analysis_scale,
                "latest_acquisition_datetime_utc": (
                    latest_acquisition_datetime
                ),
                "latest_satellite": latest_satellite,
                "latest_scene_cloud_percentage": (
                    latest_scene_cloud_percentage
                ),
                "latest_scene_id": latest_scene_id,
                "message": (
                    "Landsat images were found, but no valid "
                    "temperature pixels were available "
                    "within the selected study area."
                )
            }

        average_temperature = round(
            float(temperature_value),
            2
        )

        # --------------------------------------------
        # TEMPERATURE VISUALIZATION SETTINGS
        # --------------------------------------------

        visualization_min = 15
        visualization_max = 45

        temperature_palette = [
            "#313695",
            "#4575b4",
            "#74add1",
            "#abd9e9",
            "#ffffbf",
            "#fdae61",
            "#f46d43",
            "#d73027",
            "#a50026"
        ]

        classification_palette = [
            "#2c7bb6",
            "#abd9e9",
            "#fdae61",
            "#d7191c"
        ]

        # --------------------------------------------
        # TEMPERATURE CLASSIFICATION
        # --------------------------------------------

        classified_temperature = (
            classify_land_surface_temperature(
                mean_temperature
            )
        )

        # --------------------------------------------
        # GENERATE TEMPERATURE MAP
        # --------------------------------------------

        temperature_map = (
            mean_temperature
            .getMapId(
                {
                    "min": visualization_min,
                    "max": visualization_max,
                    "palette": temperature_palette
                }
            )["tile_fetcher"].url_format
        )

        # --------------------------------------------
        # GENERATE CLASSIFICATION MAP
        # --------------------------------------------

        classification_map = (
            classified_temperature
            .getMapId(
                {
                    "min": 1,
                    "max": 4,
                    "palette": classification_palette
                }
            )["tile_fetcher"].url_format
        )

        # --------------------------------------------
        # TEMPERATURE CLASS AREA STATISTICS
        # --------------------------------------------

        class_area_stats = {}

        try:

            area_image = (
                ee.Image.pixelArea()
                .divide(1_000_000)
                .rename("area_km2")
                .updateMask(
                    classified_temperature.mask()
                )
                .addBands(
                    classified_temperature.rename("class")
                )
            )

            area_results = (
                area_image.reduceRegion(
                    reducer=(
                        ee.Reducer.sum().group(
                            groupField=1,
                            groupName="class"
                        )
                    ),
                    geometry=study_area,
                    scale=analysis_scale,
                    maxPixels=1e13,
                    bestEffort=True,
                    tileScale=4
                )
                .getInfo()
            )

            class_groups = (
                area_results.get("groups", [])
                if area_results
                else []
            )

            total_classified_area = sum(
                group.get("sum", 0)
                for group in class_groups
            )

            class_names = {
                1: "Cool",
                2: "Moderate",
                3: "Warm",
                4: "Hot"
            }

            for class_number, class_name in (
                class_names.items()
            ):

                matching_group = next(
                    (
                        group
                        for group in class_groups
                        if int(
                            group.get("class", 0)
                        ) == class_number
                    ),
                    {}
                )

                area_km2 = matching_group.get(
                    "sum",
                    0
                )

                percentage = (
                    (
                        area_km2
                        / total_classified_area
                    ) * 100
                    if total_classified_area > 0
                    else 0
                )

                class_area_stats[class_name] = {
                    "area_km2": round(
                        area_km2,
                        2
                    ),
                    "percentage": round(
                        percentage,
                        2
                    )
                }

        except Exception as area_error:

            print(
                "Temperature area calculation failed:",
                area_error
            )

        # --------------------------------------------
        # SUCCESSFUL ANALYSIS RESULTS
        # --------------------------------------------

        return {
            "image_count": image_count,
            "average_temperature": average_temperature,
            "temperature_map": temperature_map,
            "classification_map": classification_map,
            "class_area_stats": class_area_stats,
            "visualization_min": visualization_min,
            "visualization_max": visualization_max,
            "analysis_scale": analysis_scale,
            "study_area": study_area_name,
            "latest_acquisition_datetime_utc": (
                latest_acquisition_datetime
            ),
            "latest_satellite": latest_satellite,
            "latest_scene_cloud_percentage": (
                latest_scene_cloud_percentage
            ),
            "latest_scene_id": latest_scene_id,
            "message": (
                "Land surface temperature analysis completed "
                "successfully."
            )
        }

    except Exception as error:

        raise RuntimeError(
            "Land surface temperature analysis failed: "
            f"{error}"
        ) from error


# ============================================================
# POINT-LEVEL LAND SURFACE TEMPERATURE INSPECTOR
# ============================================================

def get_point_land_surface_temperature(
    latitude,
    longitude,
    start_date,
    end_date
):
    """
    Estimate Landsat-derived land surface temperature
    at a selected geographic coordinate.

    The function reports:
    - Mean temperature at the selected point.
    - Temperature classification.
    - Number of Landsat scenes found.
    - Number of valid temperature observations at the point.
    - Latest Landsat acquisition metadata.

    Land surface temperature is not air temperature.
    """

    try:

        # --------------------------------------------
        # CREATE POINT GEOMETRY
        # --------------------------------------------

        point = ee.Geometry.Point(
            [
                longitude,
                latitude
            ]
        )

        # --------------------------------------------
        # LOAD LANDSAT COLLECTIONS
        # --------------------------------------------

        landsat8 = (
            ee.ImageCollection(LANDSAT8_DATASET)
            .filterBounds(point)
            .filterDate(start_date, end_date)
            .filter(
                ee.Filter.lt(
                    "CLOUD_COVER",
                    30
                )
            )
        )

        landsat9 = (
            ee.ImageCollection(LANDSAT9_DATASET)
            .filterBounds(point)
            .filterDate(start_date, end_date)
            .filter(
                ee.Filter.lt(
                    "CLOUD_COVER",
                    30
                )
            )
        )

        collection = (
            landsat8
            .merge(landsat9)
            .map(mask_landsat_clouds)
        )

        image_count = collection.size().getInfo()

        # --------------------------------------------
        # HANDLE EMPTY COLLECTION
        # --------------------------------------------

        if image_count == 0:

            return {
                "temperature": None,
                "classification": "Unavailable",
                "image_count": 0,
                "valid_observation_count": 0,
                "latitude": latitude,
                "longitude": longitude,
                "latest_acquisition_datetime_utc": None,
                "latest_satellite": None,
                "latest_scene_cloud_percentage": None,
                "latest_scene_id": None,
                "message": (
                    "No suitable Landsat images were found "
                    "at this location for the selected "
                    "date range."
                )
            }

        # --------------------------------------------
        # LATEST OBSERVATION METADATA
        # --------------------------------------------

        latest_image = (
            collection
            .sort("system:time_start", False)
            .first()
        )

        latest_acquisition_datetime = (
            ee.Date(
                latest_image.get("system:time_start")
            )
            .format("YYYY-MM-dd HH:mm")
            .getInfo()
        )

        latest_satellite = (
            latest_image
            .get("SPACECRAFT_ID")
            .getInfo()
        )

        latest_scene_cloud_percentage = (
            latest_image
            .get("CLOUD_COVER")
            .getInfo()
        )

        latest_scene_id = (
            latest_image
            .get("system:index")
            .getInfo()
        )

        # --------------------------------------------
        # CALCULATE TEMPERATURE FOR EACH IMAGE
        # --------------------------------------------

        temperature_collection = collection.map(
            calculate_landsat_temperature
        )

        # --------------------------------------------
        # COUNT VALID TEMPERATURE OBSERVATIONS
        # AT THE SELECTED POINT
        # --------------------------------------------

        valid_observation_result = (
            temperature_collection
            .select("LST_Celsius")
            .count()
            .reduceRegion(
                reducer=ee.Reducer.first(),
                geometry=point,
                scale=30,
                maxPixels=1e8,
                bestEffort=True
            )
            .getInfo()
        )

        valid_observation_count = (
            valid_observation_result.get(
                "LST_Celsius",
                0
            )
            or 0
        )

        valid_observation_count = int(
            valid_observation_count
        )

        # --------------------------------------------
        # CALCULATE MEAN POINT TEMPERATURE
        # --------------------------------------------

        mean_temperature = (
            temperature_collection
            .mean()
        )

        temperature_result = (
            mean_temperature
            .reduceRegion(
                reducer=ee.Reducer.mean(),
                geometry=point,
                scale=30,
                maxPixels=1e8,
                bestEffort=True
            )
            .getInfo()
        )

        temperature_value = (
            temperature_result.get(
                "LST_Celsius"
            )
        )

        # --------------------------------------------
        # HANDLE INVALID OR MASKED PIXELS
        # --------------------------------------------

        if temperature_value is None:

            return {
                "temperature": None,
                "classification": "Unavailable",
                "image_count": image_count,
                "valid_observation_count": (
                    valid_observation_count
                ),
                "latitude": latitude,
                "longitude": longitude,
                "latest_acquisition_datetime_utc": (
                    latest_acquisition_datetime
                ),
                "latest_satellite": latest_satellite,
                "latest_scene_cloud_percentage": (
                    latest_scene_cloud_percentage
                ),
                "latest_scene_id": latest_scene_id,
                "message": (
                    "Landsat scenes were found near this "
                    "location, but no valid temperature "
                    "pixels were available at the selected "
                    "point after cloud and quality masking."
                )
            }

        temperature = float(
            temperature_value
        )

        # --------------------------------------------
        # CLASSIFY POINT TEMPERATURE
        # --------------------------------------------

        if temperature < 20:
            classification = "Cool"

        elif temperature < 30:
            classification = "Moderate"

        elif temperature < 40:
            classification = "Warm"

        else:
            classification = "Hot"

        # --------------------------------------------
        # SUCCESSFUL POINT INSPECTION RESULTS
        # --------------------------------------------

        return {
            "temperature": round(
                temperature,
                2
            ),
            "classification": classification,
            "image_count": image_count,
            "valid_observation_count": (
                valid_observation_count
            ),
            "latitude": latitude,
            "longitude": longitude,
            "latest_acquisition_datetime_utc": (
                latest_acquisition_datetime
            ),
            "latest_satellite": latest_satellite,
            "latest_scene_cloud_percentage": (
                latest_scene_cloud_percentage
            ),
            "latest_scene_id": latest_scene_id,
            "message": (
                "Point-level land surface temperature "
                "inspection completed successfully."
            )
        }

    except Exception as error:

        raise RuntimeError(
            "Point-level land surface temperature "
            f"inspection failed: {error}"
        ) from error





# ============================================================


_LATEST_CHIRPS_DATE_CACHE = None


def get_latest_chirps_date(fallback="2026-10-31"):
    """Return the latest available ISO date string in CHIRPS v3 DAILY_SAT (cached)."""
    global _LATEST_CHIRPS_DATE_CACHE
    if _LATEST_CHIRPS_DATE_CACHE:
        return _LATEST_CHIRPS_DATE_CACHE
    try:
        col = ee.ImageCollection("UCSB-CHC/CHIRPS/V3/DAILY_SAT")
        max_ms = col.aggregate_max("system:time_start").getInfo()
        if max_ms is not None:
            iso = ee.Date(max_ms).format("YYYY-MM-dd").getInfo()
            if iso:
                _LATEST_CHIRPS_DATE_CACHE = str(iso)[:10]
                return _LATEST_CHIRPS_DATE_CACHE
    except Exception:
        pass
    return fallback

# 8. CHIRPS RAINFALL INTELLIGENCE
# ============================================================

def get_rainfall_analysis(
    start_date,
    end_date,
    county=None,
    sub_county=None
):
    """
    Analyse accumulated rainfall using CHIRPS Version 3.

    Dataset:
    UCSB-CHC/CHIRPS/V3/DAILY_SAT

    Rainfall units: millimetres (mm).

    The end_date is exclusive, following Earth Engine's
    filterDate convention.
    """

    try:

        # ----------------------------------------------------
        # 1. SELECT STUDY AREA
        # ----------------------------------------------------

        study_area = get_study_area_geometry(
            county,
            sub_county
        )

        # ----------------------------------------------------
        # 2. LOAD CHIRPS DAILY RAINFALL
        # ----------------------------------------------------

        rainfall_collection = (
            ee.ImageCollection(
                "UCSB-CHC/CHIRPS/V3/DAILY_SAT"
            )
            .filterBounds(study_area)
            .filterDate(start_date, end_date)
            .select("precipitation")
        )

        image_count = rainfall_collection.size().getInfo()

        if image_count == 0:

            raise ValueError(
                "No CHIRPS rainfall observations were found "
                "for the selected study area and date range."
            )

        # ----------------------------------------------------
        # 3. CALCULATE ACCUMULATED RAINFALL
        # ----------------------------------------------------

        total_rainfall = (
            rainfall_collection
            .sum()
            .rename("rainfall_total_mm")
            .clip(study_area)
        )

        # ----------------------------------------------------
        # 4. CALCULATE STUDY AREA STATISTICS
        # ----------------------------------------------------

        rainfall_statistics = total_rainfall.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=study_area,
            scale=5566,
            maxPixels=1e13,
            bestEffort=True
        ).getInfo()

        average_rainfall = rainfall_statistics.get(
            "rainfall_total_mm"
        )

        if average_rainfall is None:

            raise ValueError(
                "Rainfall statistics could not be calculated "
                "for the selected study area."
            )

        # ----------------------------------------------------
        # 5. GENERATE RAINFALL MAP
        # ----------------------------------------------------

        rainfall_visualization = {
            "min": 0,
            "max": 100,
            "palette": [
                "fff7ec",
                "fee8c8",
                "fdbb84",
                "fc8d59",
                "e34a33",
                "b30000",
                "54278f"
            ]
        }

        rainfall_map = total_rainfall.getMapId(
            rainfall_visualization
        )

        # ----------------------------------------------------
        # 6. RETURN RESULTS
        # ----------------------------------------------------

        return {

            "image_count": image_count,

            "average_rainfall_mm": round(
                average_rainfall, 2
            ),

            "rainfall_map": (
                rainfall_map["tile_fetcher"].url_format
            ),

            "study_area": (
                "All Kenya"
                if county is None or county == "All Kenya"
                else (
                    f"{sub_county}, {county}"
                    if sub_county
                    else county
                )
            ),

            "start_date": start_date,

            "end_date": end_date,

            "dataset": "CHIRPS Version 3 Daily Satellite",

            "spatial_resolution_m": 5566

        }

    except Exception as error:

        raise RuntimeError(
            f"Rainfall analysis failed: {error}"
        ) from error


def get_county_rainfall_statistics(start_date, end_date):
    """
    Calculate average accumulated CHIRPS rainfall
    separately for every county in Kenya.

    Rainfall units: millimetres (mm).
    End date is exclusive.
    """

    try:

        # ----------------------------------------------------
        # 1. LOAD KENYA COUNTY BOUNDARIES
        # ----------------------------------------------------

        counties = get_kenya_counties()

        kenya_boundary = get_kenya_boundary()

        # ----------------------------------------------------
        # 2. LOAD CHIRPS DAILY RAINFALL
        # ----------------------------------------------------

        rainfall_collection = (
            ee.ImageCollection(
                "UCSB-CHC/CHIRPS/V3/DAILY_SAT"
            )
            .filterBounds(kenya_boundary)
            .filterDate(start_date, end_date)
            .select("precipitation")
        )

        image_count = rainfall_collection.size().getInfo()

        if image_count == 0:

            raise ValueError(
                "No CHIRPS rainfall observations were found "
                "for the selected dates."
            )

        # ----------------------------------------------------
        # 3. CALCULATE ACCUMULATED RAINFALL
        # ----------------------------------------------------

        total_rainfall = (
            rainfall_collection
            .sum()
            .rename("rainfall_total_mm")
            .clip(kenya_boundary)
        )

        # ----------------------------------------------------
        # 4. CALCULATE RAINFALL FOR EACH COUNTY
        # ----------------------------------------------------

        county_results = total_rainfall.reduceRegions(
            collection=counties,
            reducer=ee.Reducer.mean(),
            scale=5566,
            tileScale=4
        )

        county_data = county_results.getInfo()

        # ----------------------------------------------------
        # 5. EXTRACT COUNTY STATISTICS
        # ----------------------------------------------------

        statistics = []

        missing_counties = []

        for feature in county_data.get("features", []):

            properties = feature.get("properties", {})

            county_name = properties.get("GAUL1_NAME")

            rainfall_value = properties.get("mean")

            if county_name is None:
                continue

            if rainfall_value is not None:

                statistics.append({

                    "county": county_name,

                    "average_rainfall_mm": round(
                        rainfall_value, 2
                    )

                })

            else:

                missing_counties.append(county_name)

        if not statistics:

            raise ValueError(
                "No county rainfall statistics could be calculated."
            )

        # ----------------------------------------------------
        # 6. SORT COUNTIES BY RAINFALL
        # ----------------------------------------------------

        statistics.sort(
            key=lambda item: item["average_rainfall_mm"],
            reverse=True
        )

        # ----------------------------------------------------
        # 7. RETURN RESULTS
        # ----------------------------------------------------

        return {

            "county_statistics": statistics,

            "county_count": len(statistics),

            "missing_counties": missing_counties,

            "missing_county_count": len(missing_counties),

            "expected_county_count": len(
                county_data.get("features", [])
            ),

            "image_count": image_count,

            "start_date": start_date,

            "end_date": end_date,

            "dataset": "CHIRPS Version 3 Daily Satellite"

        }

    except Exception as error:

        raise RuntimeError(
            f"County rainfall analysis failed: {error}"
        ) from error


def get_monthly_rainfall_analysis(
    start_date,
    end_date,
    county=None,
    sub_county=None
):
    """
    Calculate monthly accumulated CHIRPS rainfall
    and mean rainfall across the selected study area.

    Rainfall units: millimetres (mm).
    The end_date is exclusive.

    Status:
    success = Valid rainfall statistics calculated.
    no_observations = No CHIRPS images available.
    no_valid_data = Images available but no valid
                    rainfall statistic calculated.
    """

    try:

        # ----------------------------------------------------
        # 1. SELECT STUDY AREA
        # ----------------------------------------------------

        study_area = get_study_area_geometry(
            county,
            sub_county
        )

        start_day = date.fromisoformat(str(start_date)[:10])
        end_day = date.fromisoformat(str(end_date)[:10])

        if start_day >= end_day:

            raise ValueError(
                "The end date must be later than the start date."
            )

        # ----------------------------------------------------
        # 2. PREPARE MONTHLY ANALYSIS
        # ----------------------------------------------------

        monthly_statistics = []

        missing_months = []

        total_observations = 0

        requested_month_count = 0

        current_month = date(
            start_day.year,
            start_day.month,
            1
        )

        # ----------------------------------------------------
        # 3. PROCESS EACH MONTH
        # ----------------------------------------------------

        while current_month < end_day:

            requested_month_count += 1

            if current_month.month == 12:

                next_month = date(
                    current_month.year + 1,
                    1,
                    1
                )

            else:

                next_month = date(
                    current_month.year,
                    current_month.month + 1,
                    1
                )

            period_start = max(
                current_month,
                start_day
            )

            period_end = min(
                next_month,
                end_day
            )

            rainfall_collection = (
                ee.ImageCollection(
                    "UCSB-CHC/CHIRPS/V3/DAILY_SAT"
                )
                .filterBounds(study_area)
                .filterDate(
                    period_start.isoformat(),
                    period_end.isoformat()
                )
                .select("precipitation")
            )

            image_count = rainfall_collection.size().getInfo()

            total_observations += image_count

            # ------------------------------------------------
            # 4. CHECK OBSERVATION AVAILABILITY
            # ------------------------------------------------

            if image_count == 0:

                missing_months.append({

                    "month": period_start.strftime("%b %Y"),

                    "start_date": period_start.isoformat(),

                    "end_date": period_end.isoformat(),

                    "daily_observations": 0,

                    "status": "no_observations"

                })

            else:

                # --------------------------------------------
                # 5. CALCULATE MONTHLY ACCUMULATED RAINFALL
                # --------------------------------------------

                monthly_total = (
                    rainfall_collection
                    .sum()
                    .rename("monthly_rainfall_mm")
                    .clip(study_area)
                )

                monthly_result = monthly_total.reduceRegion(

                    reducer=ee.Reducer.mean(),

                    geometry=study_area,

                    scale=5566,

                    maxPixels=1e13,

                    bestEffort=True

                ).getInfo()

                rainfall_value = (
                    monthly_result.get("monthly_rainfall_mm")
                    if monthly_result
                    else None
                )

                # --------------------------------------------
                # 6. RECORD VALID MONTHLY RESULTS
                # --------------------------------------------

                if rainfall_value is not None:

                    monthly_statistics.append({

                        "month": period_start.strftime("%b %Y"),

                        "start_date": period_start.isoformat(),

                        "end_date": period_end.isoformat(),

                        "average_rainfall_mm": round(
                            rainfall_value,
                            2
                        ),

                        "daily_observations": image_count,

                        "status": "success"

                    })

                else:

                    # ----------------------------------------
                    # 7. RECORD MISSING STATISTICS
                    # ----------------------------------------

                    missing_months.append({

                        "month": period_start.strftime("%b %Y"),

                        "start_date": period_start.isoformat(),

                        "end_date": period_end.isoformat(),

                        "daily_observations": image_count,

                        "status": "no_valid_data"

                    })

            current_month = next_month

        # ----------------------------------------------------
        # 8. VALIDATE AND SORT MONTHLY RESULTS
        # ----------------------------------------------------

        if not monthly_statistics:

            raise ValueError(
                "No monthly rainfall statistics were generated."
            )

        monthly_statistics.sort(
            key=lambda item: item["start_date"]
        )

        # ----------------------------------------------------
        # 9. IDENTIFY WETTEST AND DRIEST MONTHS
        # ----------------------------------------------------

        wettest_month = max(
            monthly_statistics,
            key=lambda item: item["average_rainfall_mm"]
        )

        driest_month = min(
            monthly_statistics,
            key=lambda item: item["average_rainfall_mm"]
        )

        # ----------------------------------------------------
        # 10. CALCULATE DATA COVERAGE
        # ----------------------------------------------------

        valid_month_count = len(monthly_statistics)

        missing_month_count = len(missing_months)

        coverage_percentage = (
            (valid_month_count / requested_month_count) * 100
            if requested_month_count > 0
            else 0
        )

        # ----------------------------------------------------
        # 11. RETURN RESULTS
        # ----------------------------------------------------

        return {

            "monthly_statistics": monthly_statistics,

            "missing_months": missing_months,

            "month_count": valid_month_count,

            "missing_month_count": missing_month_count,

            "requested_month_count": requested_month_count,

            "coverage_percentage": round(
                coverage_percentage,
                2
            ),

            "total_observations": total_observations,

            "wettest_month": wettest_month,

            "driest_month": driest_month,

            "start_date": start_day.isoformat(),

            "end_date": end_day.isoformat(),

            "study_area": (
                "All Kenya"
                if county is None or county == "All Kenya"
                else (
                    f"{sub_county}, {county}"
                    if sub_county
                    else county
                )
            ),

            "dataset": "CHIRPS Version 3 Daily Satellite"

        }

    except Exception as error:

        raise RuntimeError(
            f"Monthly rainfall analysis failed: {error}"
        ) from error

def get_point_rainfall(
    latitude,
    longitude,
    start_date,
    end_date,
    county=None,
    sub_county=None
):
    """
    Retrieve accumulated CHIRPS rainfall at a clicked map location.
    """

    try:

        # 1. Create the clicked point
        point = ee.Geometry.Point([
            longitude,
            latitude
        ])

        # 2. Get the selected study area
        study_area = get_study_area_geometry(
            county,
            sub_county
        )

        # 3. Load CHIRPS rainfall observations
        rainfall_collection = (
            ee.ImageCollection(
                "UCSB-CHC/CHIRPS/V3/DAILY_SAT"
            )
            .filterBounds(point)
            .filterDate(start_date, end_date)
            .select("precipitation")
        )

        image_count = rainfall_collection.size().getInfo()

        if image_count == 0:
            raise ValueError(
                "No rainfall observations found."
            )
        # Retrieve the latest rainfall observation date
        latest_image = (
            rainfall_collection
            .sort("system:time_start", False)
            .first()
        )

        latest_observation_date = (
            ee.Date(
                latest_image.get("system:time_start")
            )
            .format("YYYY-MM-dd")
            .getInfo()
        )

        # 4. Calculate accumulated rainfall
        total_rainfall = (
            rainfall_collection
            .sum()
            .rename("rainfall_total_mm")
            .clip(study_area)
        )

        # 5. Extract rainfall at the clicked location
        point_result = total_rainfall.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=5566,
            maxPixels=1e9
        ).getInfo()

        rainfall_value = point_result.get(
            "rainfall_total_mm"
        )

        if rainfall_value is None:
            return None

        return {
            "rainfall_mm": round(
                float(rainfall_value), 2
            ),
            "latitude": latitude,
            "longitude": longitude,
            "image_count": image_count,
            "latest_observation_date": (
                latest_observation_date
            ),
            "dataset": "CHIRPS Version 3 Daily Satellite",
            "spatial_resolution_m": 5566,
            "start_date": start_date,
            "end_date": end_date
        }

    except Exception as error:

        raise RuntimeError(
            f"Point rainfall inspection failed: {error}"
        ) from error