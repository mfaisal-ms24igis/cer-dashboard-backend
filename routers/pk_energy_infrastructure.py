from fastapi import APIRouter, HTTPException, Response, Query, Request
from fastapi.responses import JSONResponse
import requests
from utils.cache import get_cached_tile, set_cached_tile
from utils.tile_utils import tile_to_bbox, bbox_to_wms_bbox, bbox_to_webmercator_bbox
from typing import Optional
from lxml import etree
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
import os
from config import (
    GEOSERVER_BASE_URL,
    WORKSPACE,
    GEOSERVER_USER,
    GEOSERVER_PASS,
    get_db_config,
    DB_POOL_SIZE,
    DB_MAX_OVERFLOW,
    DB_POOL_TIMEOUT,
    DB_POOL_RECYCLE,
    DATABASE_URL
)

router = APIRouter()

# Use settings for GeoServer configuration
GEOSERVER_BASE_URL = GEOSERVER_BASE_URL
WORKSPACE = WORKSPACE
ANALYTICS_LAYER = "Admin_Building_NightLight_Pop_Cluster"  # Layer group containing population cluster centroids

# GeoServer credentials from settings
GEOSERVER_USER = GEOSERVER_USER
GEOSERVER_PASS = GEOSERVER_PASS

# PostGIS database configuration
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "PK_POWER_GRID")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "admin")
DB_SCHEMA = os.getenv("DB_SCHEMA", "public")
DB_TABLE = os.getenv("DB_TABLE", "population_cluster_centroids")

# SQLAlchemy engine with connection pooling
engine = create_engine(
    DATABASE_URL,
    poolclass=QueuePool,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=DB_POOL_TIMEOUT,
    pool_recycle=DB_POOL_RECYCLE,
    echo=False  # Set to True for debugging SQL queries
)

def get_db_connection():
    """Get a database connection from the SQLAlchemy connection pool."""
    try:
        conn = engine.connect()
        return conn
    except Exception as e:
        print(f"Database connection failed: {e}")
        raise Exception(f"Failed to connect to database: {str(e)}")


def format_cluster_properties(properties: dict) -> dict:
    """
    Format population cluster properties into structured sections for layperson-friendly display.
    Returns organized data instead of flat key-value pairs.
    """
    formatted = {
        "location_demographics": {},
        "electrification_infrastructure": {},
        "energy_profile": {},
        "key_challenges": {}
    }

    # 1. Location & Demographics
    location_parts = []
    if "district" in properties and properties["district"]:
        location_parts.append(str(properties["district"]))
    if "province" in properties and properties["province"]:
        location_parts.append(str(properties["province"]))

    if location_parts:
        formatted["location_demographics"]["location"] = f"{location_parts[0]} District, {location_parts[1]}."

    if "population" in properties:
        pop = properties["population"]
        if isinstance(pop, (int, float)):
            formatted["location_demographics"]["population"] = f"{int(pop)} people."
        else:
            formatted["location_demographics"]["population"] = f"{str(pop)} people."

    if "building_density_percent" in properties:
        density = properties["building_density_percent"]
        if isinstance(density, (int, float)):
            formatted["location_demographics"]["settlement_size"] = f"{int(density)} small buildings."

    # Socioeconomic status
    socioeconomic = []
    if "relative_wealth_index" in properties:
        wealth = properties["relative_wealth_index"]
        if isinstance(wealth, (int, float)):
            if wealth < -0.5:
                socioeconomic.append(f"The Relative Wealth Index is very low ({wealth:.3f})")
            elif wealth < 0:
                socioeconomic.append(f"The Relative Wealth Index is low ({wealth:.3f})")

    if "multidimensional_poverty_index" in properties:
        poverty = properties["multidimensional_poverty_index"]
        if isinstance(poverty, (int, float)):
            if poverty > 0.3:
                socioeconomic.append(f"and the Multidimensional Poverty Index is high ({poverty:.3f})")

    if socioeconomic:
        formatted["location_demographics"]["socioeconomic_status"] = f"This is a high-need area. {' '.join(socioeconomic)}."

    # 2. Current Electrification & Infrastructure
    if "has_nightlight" in properties and properties["has_nightlight"] is not None:
        has_light = properties["has_nightlight"]
        if not has_light:
            formatted["electrification_infrastructure"]["current_status"] = "Completely un-electrified (Has Nighlight: false)."

            # Add distance to electricity if available
            if "distance_to_grid_km" in properties:
                dist = properties["distance_to_grid_km"]
                if isinstance(dist, (int, float)) and dist > 0:
                    formatted["electrification_infrastructure"]["current_status"] += f" The nearest sign of electricity is over {dist:.1f} km away."

    if "distance_to_grid_km" in properties:
        dist = properties["distance_to_grid_km"]
        if isinstance(dist, (int, float)):
            formatted["electrification_infrastructure"]["grid_access"] = f"The cluster is {dist:.2f} km from the main national grid."

    # Other infrastructure
    infrastructure = []
    if "has_road" in properties and properties["has_road"] is not None:
        infrastructure.append("no road access" if not properties["has_road"] else "road access")
    if "has_hospitals" in properties and properties["has_hospitals"] is not None:
        infrastructure.append("no hospitals" if not properties["has_hospitals"] else "hospitals")
    if "has_schools" in properties and properties["has_schools"] is not None:
        if properties["has_schools"]:
            infrastructure.append("one school")

    if infrastructure:
        infra_text = []
        for item in infrastructure:
            if "no " in item:
                infra_text.append(f"has {item}")
            else:
                infra_text.append(f"has {item}")
        formatted["electrification_infrastructure"]["other_infrastructure"] = f"The community has {', '.join(infra_text)}."

    # 3. Energy Profile & Recommendation
    if "energy_demand" in properties and "estimated_connections" in properties:
        demand = properties["energy_demand"]
        connections = properties["estimated_connections"]
        if isinstance(demand, (int, float)) and isinstance(connections, (int, float)):
            formatted["energy_profile"]["estimated_demand"] = f"The total energy demand is {demand:.2f} units, to be distributed across an estimated {int(connections)} connections."

    if "least_cost_electrification_technology" in properties:
        tech = str(properties["least_cost_electrification_technology"])
        formatted["energy_profile"]["recommended_technology"] = f'The least-cost electrification technology is a "{tech}".'

        # Add context for grid extension
        if "distance_to_grid_km" in properties and tech.lower() != "grid":
            dist = properties["distance_to_grid_km"]
            if isinstance(dist, (int, float)):
                formatted["energy_profile"]["recommended_technology"] += f" Extending the main grid by ~{int(dist)} km is likely not cost-effective for this small population."

    # Renewable potential
    renewable = []
    if "wind_capacity" in properties:
        wind = properties["wind_capacity"]
        if isinstance(wind, (int, float)) and wind > 50:
            renewable.append(f"exceptional wind capacity ({wind:.2f} units)")
    if "pv_capacity" in properties:
        pv = properties["pv_capacity"]
        if isinstance(pv, (int, float)) and pv > 1:
            renewable.append(f"viable solar (PV) capacity ({pv:.2f} units)")

    if renewable:
        formatted["energy_profile"]["renewable_potential"] = f"The site has {' and '.join(renewable)}, making a renewable-powered mini-grid a highly practical solution."

    # 4. Key Challenges
    if "security_risk" in properties:
        risk = str(properties["security_risk"]).lower()
        if risk == "high":
            formatted["key_challenges"]["security"] = 'This is a "high" security risk area.'

            # Add incident details if available
            if "incidents_25km" in properties and "fatalities_25km" in properties:
                incidents = properties["incidents_25km"]
                fatalities = properties["fatalities_25km"]
                if isinstance(incidents, (int, float)) and isinstance(fatalities, (int, float)):
                    formatted["key_challenges"]["security"] += f" There have been {int(incidents)} security incidents (resulting in {int(fatalities)} fatalities) within a 25 km radius."

    if "distance_to_major_hub_km" in properties:
        dist = properties["distance_to_major_hub_km"]
        if isinstance(dist, (int, float)) and dist > 50:
            hub_name = properties.get("major_hub_name", "nearest major hub")
            formatted["key_challenges"]["remoteness"] = f"The site is extremely remote, located {dist:.2f} km from the {hub_name}."

            # Add road access issue
            if "has_road" in properties and not properties["has_road"]:
                formatted["key_challenges"]["remoteness"] += " The lack of road access further complicates logistics for any construction or maintenance."

    return formatted


async def compute_analytics_postgis(
    min_population, max_population, province, district, tehsil,
    has_road, has_schools, has_hospitals, security_risk,
    max_incidents_25km, max_incidents_50km, max_distance_to_grid, max_distance_to_road,
    min_wealth_index, max_wealth_index, min_building_density, max_building_density,
    electrification_tech, min_pv_capacity, max_pv_capacity,
    min_wind_capacity, max_wind_capacity, min_energy_demand, max_energy_demand
):
    """Compute analytics using direct PostGIS queries for optimal performance."""
    try:
        with engine.connect() as conn:
            # Build WHERE clause
            where_conditions = []
            params = {}

            if min_population is not None:
                where_conditions.append("population >= :min_population")
                params["min_population"] = min_population
            if max_population is not None:
                where_conditions.append("population <= :max_population")
                params["max_population"] = max_population

            if province:
                where_conditions.append("province_x = :province")
                params["province"] = province
            if district:
                where_conditions.append("district = :district")
                params["district"] = district
            if tehsil:
                where_conditions.append("tehsil = :tehsil")
                params["tehsil"] = tehsil

            if has_road:
                where_conditions.append("has_road = :has_road")
                params["has_road"] = has_road
            if has_schools:
                where_conditions.append("has_schools = :has_schools")
                params["has_schools"] = has_schools
            if has_hospitals:
                where_conditions.append("has_hospitals = :has_hospitals")
                params["has_hospitals"] = has_hospitals

            if security_risk:
                where_conditions.append("security_risk = :security_risk")
                params["security_risk"] = security_risk
            if max_incidents_25km is not None:
                where_conditions.append("total_incidents_25km <= :max_incidents_25km")
                params["max_incidents_25km"] = max_incidents_25km
            if max_incidents_50km is not None:
                where_conditions.append("total_incidents_50km <= :max_incidents_50km")
                params["max_incidents_50km"] = max_incidents_50km

            if max_distance_to_grid is not None:
                where_conditions.append("distance_to_grid_km <= :max_distance_to_grid")
                params["max_distance_to_grid"] = max_distance_to_grid
            if max_distance_to_road is not None:
                where_conditions.append("distance_to_road_km <= :max_distance_to_road")
                params["max_distance_to_road"] = max_distance_to_road

            if min_wealth_index is not None:
                where_conditions.append("relative_wealth_index >= :min_wealth_index")
                params["min_wealth_index"] = min_wealth_index
            if max_wealth_index is not None:
                where_conditions.append("relative_wealth_index <= :max_wealth_index")
                params["max_wealth_index"] = max_wealth_index
            if min_building_density is not None:
                where_conditions.append("building_density_percent >= :min_building_density")
                params["min_building_density"] = min_building_density
            if max_building_density is not None:
                where_conditions.append("building_density_percent <= :max_building_density")
                params["max_building_density"] = max_building_density

            if electrification_tech:
                where_conditions.append("least_cost_electrification_technology = :electrification_tech")
                params["electrification_tech"] = electrification_tech
            if min_pv_capacity is not None:
                where_conditions.append("pv_capacity >= :min_pv_capacity")
                params["min_pv_capacity"] = min_pv_capacity
            if max_pv_capacity is not None:
                where_conditions.append("pv_capacity <= :max_pv_capacity")
                params["max_pv_capacity"] = max_pv_capacity
            if min_wind_capacity is not None:
                where_conditions.append("wind_capacity >= :min_wind_capacity")
                params["min_wind_capacity"] = min_wind_capacity
            if max_wind_capacity is not None:
                where_conditions.append("wind_capacity <= :max_wind_capacity")
                params["max_wind_capacity"] = max_wind_capacity
            if min_energy_demand is not None:
                where_conditions.append("energy_demand >= :min_energy_demand")
                params["min_energy_demand"] = min_energy_demand
            if max_energy_demand is not None:
                where_conditions.append("energy_demand <= :max_energy_demand")
                params["max_energy_demand"] = max_energy_demand

            where_clause = " AND ".join(where_conditions) if where_conditions else "1=1"

            # Single query to get all analytics data
            query = f"""
            SELECT
                COUNT(*) as total_clusters,
                COALESCE(SUM(population), 0) as total_population,
                COALESCE(AVG(population), 0) as avg_population,
                COALESCE(SUM(energy_demand), 0) as total_energy_demand,
                COALESCE(AVG(energy_demand), 0) as avg_energy_demand,
                COALESCE(MIN(population), 0) as min_population,
                COALESCE(MAX(population), 0) as max_population,
                COALESCE(MIN(energy_demand), 0) as min_energy_demand,
                COALESCE(MAX(energy_demand), 0) as max_energy_demand,
                COALESCE(MIN(pv_capacity), 0) as min_pv_capacity,
                COALESCE(MAX(pv_capacity), 0) as max_pv_capacity,
                COALESCE(AVG(pv_capacity), 0) as avg_pv_capacity,
                COALESCE(MIN(wind_capacity), 0) as min_wind_capacity,
                COALESCE(MAX(wind_capacity), 0) as max_wind_capacity,
                COALESCE(AVG(wind_capacity), 0) as avg_wind_capacity,
                COALESCE(MIN(building_density_percent), 0) as min_building_density,
                COALESCE(MAX(building_density_percent), 0) as max_building_density,
                COALESCE(AVG(building_density_percent), 0) as avg_building_density,
                COALESCE(MIN(relative_wealth_index), 0) as min_wealth_index,
                COALESCE(MAX(relative_wealth_index), 0) as max_wealth_index,
                COALESCE(AVG(relative_wealth_index), 0) as avg_wealth_index
            FROM {DB_SCHEMA}.{DB_TABLE}
            WHERE {where_clause}
            """

            result = conn.execute(text(query), params).fetchone()

            # Get categorical distributions
            distributions = {}

            # Security risk distribution
            result_security = conn.execute(text(f"""
                SELECT security_risk, COUNT(*) as count
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE {where_clause} AND security_risk IS NOT NULL
                GROUP BY security_risk
                ORDER BY count DESC
            """), params)
            distributions["security_risk"] = {row["security_risk"]: row["count"] for row in result_security.fetchall()}

            # Province distribution
            result_province = conn.execute(text(f"""
                SELECT province_x, COUNT(*) as count
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE {where_clause} AND province_x IS NOT NULL
                GROUP BY province_x
                ORDER BY count DESC
            """), params)
            distributions["province"] = {row["province_x"]: row["count"] for row in result_province.fetchall()}

            # Electrification technology distribution
            result_tech = conn.execute(text(f"""
                SELECT least_cost_electrification_technology, COUNT(*) as count
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE {where_clause} AND least_cost_electrification_technology IS NOT NULL
                GROUP BY least_cost_electrification_technology
                ORDER BY count DESC
            """), params)
            distributions["electrification_technology"] = {row["least_cost_electrification_technology"]: row["count"] for row in result_tech.fetchall()}        # Build analytics response
        analytics = {
            "summary": {
                "total_population": float(result["total_population"]),
                "total_energy_demand": float(result["total_energy_demand"]),
                "avg_population": float(result["avg_population"]),
                "avg_energy_demand": float(result["avg_energy_demand"]),
                "total_clusters": result["total_clusters"]
            },
            "distributions": distributions,
            "ranges": {
                "population": {
                    "min": float(result["min_population"]),
                    "max": float(result["max_population"]),
                    "avg": float(result["avg_population"])
                },
                "energy_demand": {
                    "min": float(result["min_energy_demand"]),
                    "max": float(result["max_energy_demand"]),
                    "avg": float(result["avg_energy_demand"])
                },
                "pv_capacity": {
                    "min": float(result["min_pv_capacity"]),
                    "max": float(result["max_pv_capacity"]),
                    "avg": float(result["avg_pv_capacity"])
                },
                "wind_capacity": {
                    "min": float(result["min_wind_capacity"]),
                    "max": float(result["max_wind_capacity"]),
                    "avg": float(result["avg_wind_capacity"])
                },
                "building_density": {
                    "min": float(result["min_building_density"]),
                    "max": float(result["max_building_density"]),
                    "avg": float(result["avg_building_density"])
                },
                "wealth_index": {
                    "min": float(result["min_wealth_index"]),
                    "max": float(result["max_wealth_index"]),
                    "avg": float(result["avg_wealth_index"])
                }
            }
        }

        applied_filters = where_clause if where_conditions else None

        return {
            "total_clusters": result["total_clusters"],
            "applied_filters": applied_filters,
            "analytics": analytics
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


async def compute_analytics_geoserver(
    min_population, max_population, province, district, tehsil,
    has_road, has_schools, has_hospitals, security_risk,
    max_incidents_25km, max_incidents_50km, max_distance_to_grid, max_distance_to_road,
    min_wealth_index, max_wealth_index, min_building_density, max_building_density,
    electrification_tech, min_pv_capacity, max_pv_capacity,
    min_wind_capacity, max_wind_capacity, min_energy_demand, max_energy_demand
):
    """Fallback analytics computation using GeoServer WFS (slower but reliable)."""
    # Build CQL filter (reuse logic from filter-clusters)
    cql_filters = []

    if min_population is not None:
        cql_filters.append(f"population >= {min_population}")
    if max_population is not None:
        cql_filters.append(f"population <= {max_population}")

    if province:
        cql_filters.append(f"province_x = '{province}'")
    if district:
        cql_filters.append(f"district = '{district}'")
    if tehsil:
        cql_filters.append(f"tehsil = '{tehsil}'")

    if has_road:
        cql_filters.append(f"has_road = '{has_road}'")
    if has_schools:
        cql_filters.append(f"has_schools = '{has_schools}'")
    if has_hospitals:
        cql_filters.append(f"has_hospitals = '{has_hospitals}'")

    if security_risk:
        cql_filters.append(f"security_risk = '{security_risk}'")
    if max_incidents_25km is not None:
        cql_filters.append(f"total_incidents_25km <= {max_incidents_25km}")
    if max_incidents_50km is not None:
        cql_filters.append(f"total_incidents_50km <= {max_incidents_50km}")

    if max_distance_to_grid is not None:
        cql_filters.append(f"distance_to_grid_km <= {max_distance_to_grid}")
    if max_distance_to_road is not None:
        cql_filters.append(f"distance_to_road_km <= {max_distance_to_road}")

    if min_wealth_index is not None:
        cql_filters.append(f"relative_wealth_index >= {min_wealth_index}")
    if max_wealth_index is not None:
        cql_filters.append(f"relative_wealth_index <= {max_wealth_index}")
    if min_building_density is not None:
        cql_filters.append(f"building_density_percent >= {min_building_density}")
    if max_building_density is not None:
        cql_filters.append(f"building_density_percent <= {max_building_density}")

    if electrification_tech:
        cql_filters.append(f"least_cost_electrification_technology = '{electrification_tech}'")
    if min_pv_capacity is not None:
        cql_filters.append(f"pv_capacity >= {min_pv_capacity}")
    if max_pv_capacity is not None:
        cql_filters.append(f"pv_capacity <= {max_pv_capacity}")
    if min_wind_capacity is not None:
        cql_filters.append(f"wind_capacity >= {min_wind_capacity}")
    if max_wind_capacity is not None:
        cql_filters.append(f"wind_capacity <= {max_wind_capacity}")
    if min_energy_demand is not None:
        cql_filters.append(f"energy_demand >= {min_energy_demand}")
    if max_energy_demand is not None:
        cql_filters.append(f"energy_demand <= {max_energy_demand}")

    cql_filter = " AND ".join(cql_filters) if cql_filters else None

    # For large datasets, use sampling to avoid performance issues
    # Sample 5000 records for analytics computation
    params = {
        "service": "WFS",
        "version": "1.0.0",
        "request": "GetFeature",
        "typeName": f"{WORKSPACE}:population_cluster_centroids",
        "outputFormat": "json",
        "maxFeatures": 5000  # Sample for performance
    }

    if cql_filter:
        params["cql_filter"] = cql_filter

    response = requests.get(f"{GEOSERVER_BASE_URL}/PK_POWER/ows", params=params, timeout=60)
    response.raise_for_status()

    data = response.json()
    features = data.get("features", [])

    # Compute analytics from sample
    analytics = compute_analytics(features)

    return {
        "total_clusters": len(features),  # Note: this is sample size, not total
        "applied_filters": cql_filter,
        "analytics": analytics,
        "note": "Results based on sample of 5000 records for performance"
    }

@router.get("/filter-options")
async def get_filter_options():
    """
    Get distinct values for filter dropdowns (provinces, districts, tehsils).
    Returns hierarchical data for cascading dropdowns.
    """
    try:
        with engine.connect() as conn:
            # Get distinct provinces
            result_provinces = conn.execute(text(f"""
                SELECT DISTINCT province_x as province
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE province_x IS NOT NULL
                ORDER BY province_x
            """))
            provinces = [row["province"] for row in result_provinces.fetchall()]

            # Get province-district mapping
            result_province_districts = conn.execute(text(f"""
                SELECT DISTINCT province_x as province, district
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE province_x IS NOT NULL AND district IS NOT NULL
                ORDER BY province_x, district
            """))
            province_districts = {}
            for row in result_province_districts.fetchall():
                province = row["province"]
                district = row["district"]
                if province not in province_districts:
                    province_districts[province] = []
                if district not in province_districts[province]:
                    province_districts[province].append(district)

            # Get district-tehsil mapping
            result_district_tehsils = conn.execute(text(f"""
                SELECT DISTINCT district, tehsil
                FROM {DB_SCHEMA}.{DB_TABLE}
                WHERE district IS NOT NULL AND tehsil IS NOT NULL
                ORDER BY district, tehsil
            """))
            district_tehsils = {}
            for row in result_district_tehsils.fetchall():
                district = row["district"]
                tehsil = row["tehsil"]
                if district not in district_tehsils:
                    district_tehsils[district] = []
                if tehsil not in district_tehsils[district]:
                    district_tehsils[district].append(tehsil)

            return JSONResponse(content={
                "success": True,
                "data": {
                    "provinces": provinces,
                    "province_districts": province_districts,
                    "district_tehsils": district_tehsils
                }
            })

    except Exception as e:
        return JSONResponse(content={
            "success": False,
            "error": f"Failed to fetch filter options: {str(e)}"
        }, status_code=500)


@router.get("/visualization-config")
async def get_visualization_config(request: Request):
    """
    Return configuration for frontend visualization:
    - available layer groups (queried from GeoServer REST)
    - explicit single layers (buildings, night_light) with tile URLs and GetFeatureInfo URL
    """
    try:
        # Query GeoServer for current layer groups in workspace
        url = f"{GEOSERVER_BASE_URL}/rest/workspaces/{WORKSPACE}/layergroups.json"
        resp = requests.get(url, auth=(GEOSERVER_USER, GEOSERVER_PASS), timeout=10)
        resp.raise_for_status()
        data = resp.json()
        groups = [lg["name"] for lg in data.get("layerGroups", {}).get("layerGroup", [])]
    except requests.RequestException:
        # Fallback to a safe default if GeoServer REST is unavailable
        groups = ["Network", "Poles", "Substations"]

    # Use the request base URL so the frontend can consume the endpoints on the same host
    api_base = str(request.base_url).rstrip('/')

    # Add single layers with tile template and feature info URL for population cluster centroids
    single_layers = {
        "buildings": {
            "tileUrl": f"{api_base}/dre-atlas/tiles/buildings/{{z}}/{{x}}/{{y}}.png",
            "minzoom": 12,  # SLD: 1-2.5K scale
            "maxzoom": 18
        },
        "night_light": {
            "tileUrl": f"{api_base}/dre-atlas/tiles/night_light/{{z}}/{{x}}/{{y}}.png",
            "minzoom": 6,   # SLD: 50K-100M scale
            "maxzoom": 18
        }
    }

    # Feature info endpoint for population cluster centroids
    feature_info = {
        "url": f"{api_base}/dre-atlas/getfeatureinfo",
        "layer": "population_cluster_centroids",
        "info_format": "application/json"
    }

    # Filtering endpoint for population clusters
    cluster_filtering = {
        "url": f"{api_base}/dre-atlas/clusters",
        "analytics_url": f"{api_base}/dre-atlas/clusters",
        "available_filters": {
            "demographics": ["population"],
            "location": ["province_x", "district", "tehsil"],
            "infrastructure": ["has_road", "has_schools", "has_hospitals"],
            "security": ["security_risk", "total_incidents_25km", "total_incidents_50km"],
            "distances": ["distance_to_grid_km", "distance_to_road_km"],
            "economic": ["relative_wealth_index", "building_density_percent"],
            "energy": ["least_cost_electrification_technology", "pv_capacity", "wind_capacity", "energy_demand"]
        }
    }

    return {
        "layer_groups": groups,
        "single_layers": single_layers,
        "cluster_filtering": cluster_filtering
    }

@router.get("/clusters")
async def get_clusters(
    # Population filters
    min_population: Optional[int] = Query(None, description="Minimum population"),
    max_population: Optional[int] = Query(None, description="Maximum population"),
    
    # Location filters
    province: Optional[str] = Query(None, description="Province name"),
    district: Optional[str] = Query(None, description="District name"),
    tehsil: Optional[str] = Query(None, description="Tehsil name"),
    
    # Infrastructure filters
    has_road: Optional[str] = Query(None, description="Has road access (Yes/No)"),
    has_schools: Optional[str] = Query(None, description="Has schools (Yes/No)"),
    has_hospitals: Optional[str] = Query(None, description="Has hospitals (Yes/No)"),
    
    # Security and risk filters
    security_risk: Optional[str] = Query(None, description="Security risk level"),
    max_incidents_25km: Optional[int] = Query(None, description="Maximum incidents within 25km"),
    max_incidents_50km: Optional[int] = Query(None, description="Maximum incidents within 50km"),
    
    # Distance filters
    max_distance_to_grid: Optional[float] = Query(None, description="Maximum distance to grid (km)"),
    max_distance_to_road: Optional[float] = Query(None, description="Maximum distance to road (km)"),
    
    # Economic and development filters
    min_wealth_index: Optional[float] = Query(None, description="Minimum relative wealth index"),
    max_wealth_index: Optional[float] = Query(None, description="Maximum relative wealth index"),
    min_building_density: Optional[float] = Query(None, description="Minimum building density (%)"),
    max_building_density: Optional[float] = Query(None, description="Maximum building density (%)"),
    
    # Energy and electrification filters
    electrification_tech: Optional[str] = Query(None, description="Least cost electrification technology"),
    min_pv_capacity: Optional[float] = Query(None, description="Minimum PV capacity"),
    max_pv_capacity: Optional[float] = Query(None, description="Maximum PV capacity"),
    min_wind_capacity: Optional[float] = Query(None, description="Minimum wind capacity"),
    max_wind_capacity: Optional[float] = Query(None, description="Maximum wind capacity"),
    min_energy_demand: Optional[float] = Query(None, description="Minimum energy demand"),
    max_energy_demand: Optional[float] = Query(None, description="Maximum energy demand"),
    
    # Response options
    include_data: bool = Query(True, description="Include cluster feature data in response"),
    max_features: int = Query(50000, description="Maximum number of features to return")
):
    """
    Unified endpoint for cluster filtering and analytics.
    Always returns analytics, optionally includes feature data for mapping.
    """
    try:
        # Always compute analytics first (fast operation)
        analytics = await compute_analytics_postgis(
            min_population, max_population, province, district, tehsil,
            has_road, has_schools, has_hospitals, security_risk,
            max_incidents_25km, max_incidents_50km, max_distance_to_grid, max_distance_to_road,
            min_wealth_index, max_wealth_index, min_building_density, max_building_density,
            electrification_tech, min_pv_capacity, max_pv_capacity,
            min_wind_capacity, max_wind_capacity, min_energy_demand, max_energy_demand
        )

        response_data = {
            "success": True,
            "analytics": analytics["analytics"],
            "total_clusters": analytics["total_clusters"],
            "applied_filters": analytics["applied_filters"],
            "method": "postgis"
        }

        # Only fetch feature data if requested
        if include_data:
            # Build CQL filter from query parameters (same logic as filter-clusters)
            cql_filters = []
            
            # Population range
            if min_population is not None:
                cql_filters.append(f"population >= {min_population}")
            if max_population is not None:
                cql_filters.append(f"population <= {max_population}")
            
            # Location filters
            if province:
                cql_filters.append(f"province_x = '{province}'")
            if district:
                cql_filters.append(f"district_x = '{district}'")
            if tehsil:
                cql_filters.append(f"tehsil_x = '{tehsil}'")
            
            # Infrastructure filters
            if has_road:
                cql_filters.append(f"has_road = '{has_road}'")
            if has_schools:
                cql_filters.append(f"has_schools = '{has_schools}'")
            if has_hospitals:
                cql_filters.append(f"has_hospitals = '{has_hospitals}'")
            
            # Security filters
            if security_risk:
                cql_filters.append(f"security_risk = '{security_risk}'")
            if max_incidents_25km is not None:
                cql_filters.append(f"total_incidents_25km <= {max_incidents_25km}")
            if max_incidents_50km is not None:
                cql_filters.append(f"total_incidents_50km <= {max_incidents_50km}")
            
            # Distance filters
            if max_distance_to_grid is not None:
                cql_filters.append(f"distance_to_grid_km <= {max_distance_to_grid}")
            if max_distance_to_road is not None:
                cql_filters.append(f"distance_to_road_km <= {max_distance_to_road}")
            
            # Economic filters
            if min_wealth_index is not None:
                cql_filters.append(f"relative_wealth_index >= {min_wealth_index}")
            if max_wealth_index is not None:
                cql_filters.append(f"relative_wealth_index <= {max_wealth_index}")
            if min_building_density is not None:
                cql_filters.append(f"building_density_percent >= {min_building_density}")
            if max_building_density is not None:
                cql_filters.append(f"building_density_percent <= {max_building_density}")
            
            # Energy filters
            if electrification_tech:
                cql_filters.append(f"least_cost_electrification_technology = '{electrification_tech}'")
            if min_pv_capacity is not None:
                cql_filters.append(f"pv_capacity >= {min_pv_capacity}")
            if max_pv_capacity is not None:
                cql_filters.append(f"pv_capacity <= {max_pv_capacity}")
            if min_wind_capacity is not None:
                cql_filters.append(f"wind_capacity >= {min_wind_capacity}")
            if max_wind_capacity is not None:
                cql_filters.append(f"wind_capacity <= {max_wind_capacity}")
            if min_energy_demand is not None:
                cql_filters.append(f"energy_demand >= {min_energy_demand}")
            if max_energy_demand is not None:
                cql_filters.append(f"energy_demand <= {max_energy_demand}")
            
            # Combine all filters with AND
            cql_filter = " AND ".join(cql_filters) if cql_filters else None
            
            # Prepare WFS request
            params = {
                "service": "WFS",
                "version": "1.0.0",
                "request": "GetFeature",
                "typeName": f"{WORKSPACE}:population_cluster_centroids",
                "outputFormat": "json",
                "maxFeatures": str(max_features)
            }
            
            if cql_filter:
                params["cql_filter"] = cql_filter
            
            # Make the request
            wfs_response = requests.get(f"{GEOSERVER_BASE_URL}/PK_POWER/ows", params=params, timeout=30)
            wfs_response.raise_for_status()
            
            wfs_data = wfs_response.json()
            response_data.update({
                "data": wfs_data,
                "total_features": len(wfs_data.get("features", [])),
                "cql_filter": cql_filter
            })

        return JSONResponse(content=response_data)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing clusters request: {str(e)}")


def compute_analytics(features):
    """Compute comprehensive analytics from cluster features."""
    if not features:
        return {
            "summary": {"total_population": 0, "total_energy_demand": 0, "avg_population": 0},
            "distributions": {},
            "ranges": {}
        }
    
    # Extract numeric and categorical properties
    populations = [f["properties"].get("population", 0) for f in features if f["properties"].get("population")]
    energy_demands = [f["properties"].get("energy_demand", 0) for f in features if f["properties"].get("energy_demand")]
    pv_capacities = [f["properties"].get("pv_capacity", 0) for f in features if f["properties"].get("pv_capacity")]
    wind_capacities = [f["properties"].get("wind_capacity", 0) for f in features if f["properties"].get("wind_capacity")]
    building_densities = [f["properties"].get("building_density_percent", 0) for f in features if f["properties"].get("building_density_percent")]
    wealth_indices = [f["properties"].get("relative_wealth_index", 0) for f in features if f["properties"].get("relative_wealth_index")]
    
    # Categorical distributions
    security_risks = [f["properties"].get("security_risk") for f in features if f["properties"].get("security_risk")]
    provinces = [f["properties"].get("province_x") for f in features if f["properties"].get("province_x")]
    electrification_techs = [f["properties"].get("least_cost_electrification_technology") for f in features if f["properties"].get("least_cost_electrification_technology")]
    
    # Summary stats
    summary = {
        "total_population": sum(populations),
        "total_energy_demand": sum(energy_demands),
        "avg_population": sum(populations) / len(populations) if populations else 0,
        "avg_energy_demand": sum(energy_demands) / len(energy_demands) if energy_demands else 0,
        "total_clusters": len(features)
    }
    
    # Distributions
    distributions = {
        "security_risk": count_distribution(security_risks),
        "province": count_distribution(provinces),
        "electrification_technology": count_distribution(electrification_techs)
    }
    
    # Ranges and averages
    ranges = {
        "population": {"min": min(populations) if populations else 0, "max": max(populations) if populations else 0, "avg": summary["avg_population"]},
        "energy_demand": {"min": min(energy_demands) if energy_demands else 0, "max": max(energy_demands) if energy_demands else 0, "avg": summary["avg_energy_demand"]},
        "pv_capacity": {"min": min(pv_capacities) if pv_capacities else 0, "max": max(pv_capacities) if pv_capacities else 0, "avg": sum(pv_capacities) / len(pv_capacities) if pv_capacities else 0},
        "wind_capacity": {"min": min(wind_capacities) if wind_capacities else 0, "max": max(wind_capacities) if wind_capacities else 0, "avg": sum(wind_capacities) / len(wind_capacities) if wind_capacities else 0},
        "building_density": {"min": min(building_densities) if building_densities else 0, "max": max(building_densities) if building_densities else 0, "avg": sum(building_densities) / len(building_densities) if building_densities else 0},
        "wealth_index": {"min": min(wealth_indices) if wealth_indices else 0, "max": max(wealth_indices) if wealth_indices else 0, "avg": sum(wealth_indices) / len(wealth_indices) if wealth_indices else 0}
    }
    
    return {
        "summary": summary,
        "distributions": distributions,
        "ranges": ranges
    }


def count_distribution(values):
    """Count occurrences of each value in a list."""
    counts = {}
    for value in values:
        if value is not None:
            counts[value] = counts.get(value, 0) + 1
    return counts

