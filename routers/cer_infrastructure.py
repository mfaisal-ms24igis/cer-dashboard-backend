from fastapi import APIRouter, HTTPException, Query, Depends
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool
import os
from config import (
    DB_POOL_SIZE,
    DB_MAX_OVERFLOW,
    DB_POOL_TIMEOUT,
    DB_POOL_RECYCLE,
    DATABASE_URL
)
from routers.auth import verify_token, require_permission

router = APIRouter()

# SQLAlchemy engine with connection pooling
engine = create_engine(
    DATABASE_URL,
    poolclass=QueuePool,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=DB_POOL_TIMEOUT,
    pool_recycle=DB_POOL_RECYCLE,
    echo=False
)



@router.get("/infrastructure/gaps")
async def get_infrastructure_gaps(
    min_gap: float = Query(20.0, description="Minimum electrification gap percentage to include"),
    limit: int = Query(50, description="Maximum number of districts to return")
):
    """
    Get districts with significant infrastructure gaps that need intervention.
    Ordered by electrification gap (highest first).
    """
    try:
        with engine.connect() as conn:
            # Calculate infrastructure gaps
            result = conn.execute(text("""
                SELECT
                    district_id,
                    province,
                    district,
                    disco,
                    population_millions,
                    total_buildings,
                    electrification_percentage,
                    grid_coverage_percentage,
                    (100 - COALESCE(electrification_percentage, 0)) as electrification_gap,
                    (100 - COALESCE(grid_coverage_percentage, 0)) as grid_access_gap,
                    COALESCE(total_buildings, 0) - COALESCE(buildings_within_500m, 0) as unelectrified_buildings,
                    ST_AsText(geom) as geometry_wkt
                FROM district_electrification
                WHERE (100 - COALESCE(electrification_percentage, 0)) >= :min_gap
                ORDER BY electrification_gap DESC, population_millions DESC
                LIMIT :limit
            """), {"min_gap": min_gap, "limit": limit})

            gaps_data = result.fetchall()

            # Convert to list of dicts manually
            gaps_list = []
            for row in gaps_data:
                gaps_list.append({
                    "district_id": row[0],
                    "province": row[1],
                    "district": row[2],
                    "disco": row[3],
                    "population_millions": row[4],
                    "total_buildings": row[5],
                    "electrification_percentage": row[6],
                    "grid_coverage_percentage": row[7],
                    "electrification_gap": row[8],
                    "grid_access_gap": row[9],
                    "unelectrified_buildings": row[10],
                    "geometry_wkt": row[11]
                })

            # Calculate summary statistics
            total_districts = len(gaps_list)
            total_population = sum(d["population_millions"] or 0 for d in gaps_list)
            total_unelectrified_buildings = sum(d["unelectrified_buildings"] or 0 for d in gaps_list)
            avg_gap = sum(d["electrification_gap"] or 0 for d in gaps_list) / total_districts if total_districts > 0 else 0

            return {
                "success": True,
                "summary": {
                    "total_districts": total_districts,
                    "total_population_millions": total_population,
                    "total_unelectrified_buildings": total_unelectrified_buildings,
                    "average_electrification_gap": round(avg_gap, 2)
                },
                "data": gaps_list
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/infrastructure/disco-performance")
async def get_disco_performance():
    """
    Get performance comparison across different Distribution Companies (DISCOs).
    Includes electrification rates, coverage metrics, and infrastructure statistics.
    """
    try:
        with engine.connect() as conn:
            # Get DISCO performance metrics
            result = conn.execute(text("""
                SELECT
                    disco,
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_rate,
                    AVG(grid_coverage_percentage) as avg_grid_coverage,
                    AVG(alternative_energy_percentage) as avg_alternative_energy,
                    SUM(total_buildings) as total_buildings,
                    SUM(buildings_within_500m) as total_buildings_with_grid,
                    SUM(alternative_energy_buildings) as total_alternative_energy_buildings,
                    SUM(education_facilities) as total_education_facilities,
                    SUM(health_facilities) as total_health_facilities,
                    AVG(area_sq_km) as avg_district_area
                FROM district_electrification
                WHERE disco IS NOT NULL AND disco != ''
                GROUP BY disco
                ORDER BY avg_electrification_rate DESC
            """))

            disco_data = result.fetchall()

            # Convert to list of dicts manually
            disco_list = []
            for row in disco_data:
                disco_list.append({
                    "disco": row[0],
                    "district_count": row[1],
                    "total_population_millions": row[2],
                    "avg_electrification_rate": row[3],
                    "avg_grid_coverage": row[4],
                    "avg_alternative_energy": row[5],
                    "total_buildings": row[6],
                    "total_buildings_with_grid": row[7],
                    "total_alternative_energy_buildings": row[8],
                    "total_education_facilities": row[9],
                    "total_health_facilities": row[10],
                    "avg_district_area": row[11]
                })

            # Calculate rankings and comparisons
            for disco in disco_list:
                disco["electrification_rank"] = next(i+1 for i, d in enumerate(disco_list) if d["disco"] == disco["disco"])
                disco["grid_coverage_rank"] = sorted(disco_list, key=lambda x: x["avg_grid_coverage"] or 0, reverse=True).index(disco) + 1
                disco["population_served_millions"] = disco["total_population_millions"] or 0
                disco["buildings_electrified"] = disco["total_buildings_with_grid"] or 0
                disco["electrification_efficiency"] = (disco["avg_electrification_rate"] or 0) / (disco["avg_grid_coverage"] or 1)  # Efficiency ratio

            return {
                "success": True,
                "summary": {
                    "total_discos": len(disco_list),
                    "best_performing_disco": disco_list[0]["disco"] if disco_list else None,
                    "worst_performing_disco": disco_list[-1]["disco"] if disco_list else None,
                    "average_electrification_rate": sum(d["avg_electrification_rate"] or 0 for d in disco_list) / len(disco_list) if disco_list else 0
                },
                "data": disco_list
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/analytics/provinces")
async def get_province_analytics():
    """
    Get province-level electrification analytics summary.
    Returns aggregated metrics for each province with DISCO breakdowns.
    """
    try:
        with engine.connect() as conn:
            # Get province-level summary
            province_result = conn.execute(text("""
                SELECT
                    province,
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_percentage,
                    SUM(total_buildings) as total_buildings,
                    SUM(buildings_within_500m) as buildings_near_grid,
                    AVG(grid_coverage_percentage) as avg_grid_coverage_percentage,
                    AVG(alternative_energy_percentage) as avg_alternative_energy_percentage
                FROM district_electrification
                GROUP BY province
                ORDER BY total_population_millions DESC
            """))

            provinces_data = []
            for row in province_result:
                province_dict = {
                    "province": row.province,
                    "district_count": row.district_count,
                    "total_population_millions": row.total_population_millions,
                    "avg_electrification_percentage": row.avg_electrification_percentage,
                    "total_buildings": row.total_buildings,
                    "buildings_near_grid": row.buildings_near_grid,
                    "avg_grid_coverage_percentage": row.avg_grid_coverage_percentage,
                    "avg_alternative_energy_percentage": row.avg_alternative_energy_percentage
                }
                province_name = province_dict["province"]

                # Get DISCO breakdown for this province
                disco_result = conn.execute(text("""
                    SELECT
                        disco,
                        COUNT(*) as district_count,
                        SUM(population_millions) as population_millions,
                        AVG(electrification_percentage) as electrification_percentage,
                        SUM(total_buildings) as total_buildings
                    FROM district_electrification
                    WHERE province = :province
                    GROUP BY disco
                    ORDER BY population_millions DESC
                """), {"province": province_name})

                disco_breakdown = []
                for disco_row in disco_result:
                    disco_breakdown.append({
                        "disco": disco_row.disco,
                        "district_count": disco_row.district_count,
                        "population_millions": disco_row.population_millions,
                        "electrification_percentage": disco_row.electrification_percentage,
                        "total_buildings": disco_row.total_buildings
                    })

                province_dict["disco_breakdown"] = disco_breakdown
                provinces_data.append(province_dict)

            return {
                "success": True,
                "data": provinces_data,
                "summary": {
                    "total_provinces": len(provinces_data),
                    "total_population_millions": sum(p["total_population_millions"] for p in provinces_data),
                    "total_districts": sum(p["district_count"] for p in provinces_data)
                }
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/analytics/provinces/{province}/discos")
async def get_disco_analytics_in_province(province: str):
    """
    Get DISCO-level electrification analytics within a specific province.
    Returns detailed metrics for each DISCO in the province.
    """
    try:
        with engine.connect() as conn:
            # Verify province exists
            province_check = conn.execute(text("""
                SELECT COUNT(*) FROM district_electrification WHERE province = :province
            """), {"province": province}).fetchone()

            if not province_check or province_check[0] == 0:
                raise HTTPException(status_code=404, detail=f"Province '{province}' not found")

            # Get DISCO-level analytics for the province
            disco_result = conn.execute(text("""
                SELECT
                    disco,
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_percentage,
                    SUM(total_buildings) as total_buildings,
                    SUM(buildings_within_500m) as buildings_near_grid,
                    AVG(grid_coverage_percentage) as avg_grid_coverage_percentage,
                    AVG(alternative_energy_percentage) as avg_alternative_energy_percentage,
                    SUM(education_facilities) as total_education_facilities,
                    SUM(health_facilities) as total_health_facilities,
                    AVG(area_sq_km) as avg_district_area
                FROM district_electrification
                WHERE province = :province
                GROUP BY disco
                ORDER BY total_population_millions DESC
            """), {"province": province})

            discos_data = []
            for row in disco_result:
                disco_dict = {
                    "disco": row.disco,
                    "district_count": row.district_count,
                    "total_population_millions": row.total_population_millions,
                    "avg_electrification_percentage": row.avg_electrification_percentage,
                    "total_buildings": row.total_buildings,
                    "buildings_near_grid": row.buildings_near_grid,
                    "avg_grid_coverage_percentage": row.avg_grid_coverage_percentage,
                    "avg_alternative_energy_percentage": row.avg_alternative_energy_percentage,
                    "total_education_facilities": row.total_education_facilities,
                    "total_health_facilities": row.total_health_facilities,
                    "avg_district_area": row.avg_district_area
                }

                # Get district breakdown for this DISCO
                district_result = conn.execute(text("""
                    SELECT
                        district,
                        population_millions,
                        electrification_percentage,
                        total_buildings,
                        grid_coverage_percentage,
                        alternative_energy_percentage
                    FROM district_electrification
                    WHERE province = :province AND disco = :disco
                    ORDER BY population_millions DESC
                """), {"province": province, "disco": disco_dict["disco"]})

                district_breakdown = []
                for district_row in district_result:
                    district_breakdown.append({
                        "district": district_row.district,
                        "population_millions": district_row.population_millions,
                        "electrification_percentage": district_row.electrification_percentage,
                        "total_buildings": district_row.total_buildings,
                        "grid_coverage_percentage": district_row.grid_coverage_percentage,
                        "alternative_energy_percentage": district_row.alternative_energy_percentage
                    })
                disco_dict["district_breakdown"] = district_breakdown
                discos_data.append(disco_dict)

            return {
                "success": True,
                "province": province,
                "data": discos_data,
                "summary": {
                    "total_discos": len(discos_data),
                    "total_population_millions": sum(d["total_population_millions"] for d in discos_data),
                    "total_districts": sum(d["district_count"] for d in discos_data)
                }
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/analytics/provinces/{province}/discos/{disco}/districts")
async def get_district_analytics_in_disco(province: str, disco: str):
    """
    Get district-level electrification analytics within a specific DISCO and province.
    Returns detailed metrics for each district in the DISCO.
    """
    try:
        with engine.connect() as conn:
            # Verify province and DISCO combination exists
            check_result = conn.execute(text("""
                SELECT COUNT(*) FROM district_electrification
                WHERE province = :province AND disco = :disco
            """), {"province": province, "disco": disco}).fetchone()

            if not check_result or check_result[0] == 0:
                raise HTTPException(status_code=404, detail=f"DISCO '{disco}' not found in province '{province}'")

            # Get district-level analytics for the DISCO
            district_result = conn.execute(text("""
                SELECT
                    district,
                    population_millions,
                    electrification_percentage,
                    grid_coverage_percentage,
                    alternative_energy_percentage,
                    total_buildings,
                    buildings_small,
                    buildings_medium,
                    buildings_moderate,
                    buildings_large,
                    buildings_within_500m,
                    alternative_energy_buildings,
                    education_facilities,
                    health_facilities,
                    electrification_gap,
                    grid_access_gap,
                    buildings_without_grid,
                    priority_score
                FROM (
                    SELECT
                        *,
                        100 - electrification_percentage as electrification_gap,
                        100 - grid_coverage_percentage as grid_access_gap,
                        total_buildings - buildings_within_500m as buildings_without_grid,
                        -- Calculate priority score inline
                        CASE
                            WHEN population_millions IS NULL THEN 0
                            ELSE LEAST(population_millions * 10, 50)
                        END +
                        (100 - electrification_percentage) * 0.5 +
                        (20 - LEAST((education_facilities + health_facilities) * 0.1, 20)) +
                        CASE
                            WHEN total_buildings > 10000 THEN 10
                            WHEN total_buildings > 5000 THEN 5
                            ELSE 0
                        END as priority_score
                    FROM district_electrification
                    WHERE province = :province AND disco = :disco
                ) as district_data
                ORDER BY priority_score DESC, population_millions DESC
            """), {"province": province, "disco": disco})

            districts_data = [dict(row) for row in district_result]

            # Calculate DISCO summary
            disco_summary = conn.execute(text("""
                SELECT
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_percentage,
                    SUM(total_buildings) as total_buildings,
                    AVG(priority_score) as avg_priority_score
                FROM (
                    SELECT
                        *,
                        CASE
                            WHEN population_millions IS NULL THEN 0
                            ELSE LEAST(population_millions * 10, 50)
                        END +
                        (100 - electrification_percentage) * 0.5 +
                        (20 - LEAST((education_facilities + health_facilities) * 0.1, 20)) +
                        CASE
                            WHEN total_buildings > 10000 THEN 10
                            WHEN total_buildings > 5000 THEN 5
                            ELSE 0
                        END as priority_score
                    FROM district_electrification
                    WHERE province = :province AND disco = :disco
                ) as summary_data
            """), {"province": province, "disco": disco}).fetchone()

            return {
                "success": True,
                "province": province,
                "disco": disco,
                "data": districts_data,
                "summary": dict(disco_summary) if disco_summary else {},
                "metadata": {
                    "total_districts": len(districts_data),
                    "sorted_by": "priority_score_desc"
                }
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/choropleth/provinces")
async def get_provinces_choropleth(
    min_electrification: float = Query(0.0, description="Minimum electrification percentage filter"),
    max_electrification: float = Query(100.0, description="Maximum electrification percentage filter"),
    current_user: dict = Depends(require_permission("read"))
):
    """
    Get province-level choropleth data for map visualization.
    Returns GeoJSON features with electrification statistics for choropleth mapping.
    """
    try:
        with engine.connect() as conn:
            # Get province boundaries with electrification data
            result = conn.execute(text("""
                SELECT
                    province,
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_percentage,
                    MIN(electrification_percentage) as min_electrification_percentage,
                    MAX(electrification_percentage) as max_electrification_percentage,
                    SUM(total_buildings) as total_buildings,
                    SUM(buildings_within_500m) as buildings_near_grid,
                    AVG(grid_coverage_percentage) as avg_grid_coverage_percentage,
                    ST_AsGeoJSON(ST_Collect(ST_Centroid(geom))) as centroid_geojson
                FROM district_electrification
                WHERE electrification_percentage BETWEEN :min_elect AND :max_elect
                GROUP BY province
                ORDER BY total_population_millions DESC
            """), {"min_elect": min_electrification, "max_elect": max_electrification})

            features = []
            for row in result:
                # Access columns by name instead of dict(row) for SQLAlchemy 2.0 compatibility
                province_data = {
                    "province": row.province,
                    "district_count": row.district_count,
                    "total_population_millions": row.total_population_millions,
                    "avg_electrification_percentage": row.avg_electrification_percentage,
                    "min_electrification_percentage": row.min_electrification_percentage,
                    "max_electrification_percentage": row.max_electrification_percentage,
                    "total_buildings": row.total_buildings,
                    "buildings_near_grid": row.buildings_near_grid,
                    "avg_grid_coverage_percentage": row.avg_grid_coverage_percentage
                }

                # Create GeoJSON feature (simplified - in production you'd join with actual province boundaries)
                feature = {
                    "type": "Feature",
                    "properties": {
                        "province": province_data["province"],
                        "district_count": province_data["district_count"],
                        "total_population_millions": round(province_data["total_population_millions"], 2),
                        "avg_electrification_percentage": round(province_data["avg_electrification_percentage"], 2),
                        "min_electrification_percentage": round(province_data["min_electrification_percentage"], 2),
                        "max_electrification_percentage": round(province_data["max_electrification_percentage"], 2),
                        "total_buildings": province_data["total_buildings"],
                        "buildings_near_grid": province_data["buildings_near_grid"],
                        "avg_grid_coverage_percentage": round(province_data["avg_grid_coverage_percentage"], 2),
                        "electrification_category": "Very Low" if province_data["avg_electrification_percentage"] < 20 else "Low" if province_data["avg_electrification_percentage"] < 40 else "Medium" if province_data["avg_electrification_percentage"] < 60 else "High" if province_data["avg_electrification_percentage"] < 80 else "Very High"
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [0, 0]  # Placeholder - would be actual province centroid
                    }
                }
                features.append(feature)

            return {
                "success": True,
                "type": "FeatureCollection",
                "features": features,
                "metadata": {
                    "total_provinces": len(features),
                    "electrification_range": {
                        "min": min_electrification,
                        "max": max_electrification
                    },
                    "legend_categories": [
                        {"label": "Very Low (<20%)", "color": "#d73027", "min": 0, "max": 20},
                        {"label": "Low (20-40%)", "color": "#fc8d59", "min": 20, "max": 40},
                        {"label": "Medium (40-60%)", "color": "#fee08b", "min": 40, "max": 60},
                        {"label": "High (60-80%)", "color": "#d9ef8b", "min": 60, "max": 80},
                        {"label": "Very High (80-100%)", "color": "#91cf60", "min": 80, "max": 100}
                    ]
                }
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/choropleth/provinces/{province}/discos")
async def get_discos_choropleth_in_province(
    province: str,
    min_electrification: float = Query(0.0, description="Minimum electrification percentage filter"),
    max_electrification: float = Query(100.0, description="Maximum electrification percentage filter")
):
    """
    Get DISCO-level choropleth data within a specific province for map visualization.
    Returns GeoJSON features with electrification statistics for choropleth mapping.
    """
    try:
        with engine.connect() as conn:
            # Verify province exists
            province_check = conn.execute(text("""
                SELECT COUNT(*) FROM district_electrification WHERE province = :province
            """), {"province": province}).fetchone()

            if not province_check or province_check[0] == 0:
                raise HTTPException(status_code=404, detail=f"Province '{province}' not found")

            # Get DISCO boundaries with electrification data
            result = conn.execute(text("""
                SELECT
                    disco,
                    COUNT(*) as district_count,
                    SUM(population_millions) as total_population_millions,
                    AVG(electrification_percentage) as avg_electrification_percentage,
                    MIN(electrification_percentage) as min_electrification_percentage,
                    MAX(electrification_percentage) as max_electrification_percentage,
                    SUM(total_buildings) as total_buildings,
                    SUM(buildings_within_500m) as buildings_near_grid,
                    AVG(grid_coverage_percentage) as avg_grid_coverage_percentage,
                    ST_AsGeoJSON(ST_Collect(ST_Centroid(geom))) as centroid_geojson
                FROM district_electrification
                WHERE province = :province
                  AND electrification_percentage BETWEEN :min_elect AND :max_elect
                GROUP BY disco
                ORDER BY total_population_millions DESC
            """), {
                "province": province,
                "min_elect": min_electrification,
                "max_elect": max_electrification
            })

            features = []
            for row in result:
                disco_data = {
                    "disco": row.disco,
                    "district_count": row.district_count,
                    "total_population_millions": row.total_population_millions,
                    "avg_electrification_percentage": row.avg_electrification_percentage,
                    "min_electrification_percentage": row.min_electrification_percentage,
                    "max_electrification_percentage": row.max_electrification_percentage,
                    "total_buildings": row.total_buildings,
                    "buildings_near_grid": row.buildings_near_grid,
                    "avg_grid_coverage_percentage": row.avg_grid_coverage_percentage,
                    "centroid_geojson": row.centroid_geojson
                }

                # Create GeoJSON feature
                feature = {
                    "type": "Feature",
                    "properties": {
                        "province": province,
                        "disco": disco_data["disco"],
                        "district_count": disco_data["district_count"],
                        "total_population_millions": round(disco_data["total_population_millions"], 2),
                        "avg_electrification_percentage": round(disco_data["avg_electrification_percentage"], 2),
                        "min_electrification_percentage": round(disco_data["min_electrification_percentage"], 2),
                        "max_electrification_percentage": round(disco_data["max_electrification_percentage"], 2),
                        "total_buildings": disco_data["total_buildings"],
                        "buildings_near_grid": disco_data["buildings_near_grid"],
                        "avg_grid_coverage_percentage": round(disco_data["avg_grid_coverage_percentage"], 2),
                        "electrification_category": "Very Low" if disco_data["avg_electrification_percentage"] < 20 else "Low" if disco_data["avg_electrification_percentage"] < 40 else "Medium" if disco_data["avg_electrification_percentage"] < 60 else "High" if disco_data["avg_electrification_percentage"] < 80 else "Very High"
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [0, 0]  # Placeholder - would be actual DISCO boundary centroid
                    }
                }
                features.append(feature)

            return {
                "success": True,
                "province": province,
                "type": "FeatureCollection",
                "features": features,
                "metadata": {
                    "total_discos": len(features),
                    "electrification_range": {
                        "min": min_electrification,
                        "max": max_electrification
                    },
                    "legend_categories": [
                        {"label": "Very Low (<20%)", "color": "#d73027", "min": 0, "max": 20},
                        {"label": "Low (20-40%)", "color": "#fc8d59", "min": 20, "max": 40},
                        {"label": "Medium (40-60%)", "color": "#fee08b", "min": 40, "max": 60},
                        {"label": "High (60-80%)", "color": "#d9ef8b", "min": 60, "max": 80},
                        {"label": "Very High (80-100%)", "color": "#91cf60", "min": 80, "max": 100}
                    ]
                }
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/choropleth/provinces/{province}/discos/{disco}/districts")
async def get_districts_choropleth_in_disco(
    province: str,
    disco: str,
    min_electrification: float = Query(0.0, description="Minimum electrification percentage filter"),
    max_electrification: float = Query(100.0, description="Maximum electrification percentage filter")
):
    """
    Get district-level choropleth data within a specific DISCO and province for map visualization.
    Returns GeoJSON features with electrification statistics for choropleth mapping.
    """
    try:
        with engine.connect() as conn:
            # Verify province and DISCO combination exists
            check_result = conn.execute(text("""
                SELECT COUNT(*) FROM district_electrification
                WHERE province = :province AND disco = :disco
            """), {"province": province, "disco": disco}).fetchone()

            if not check_result or check_result[0] == 0:
                raise HTTPException(status_code=404, detail=f"DISCO '{disco}' not found in province '{province}'")

            # Get district boundaries with electrification data
            result = conn.execute(text("""
                SELECT
                    district,
                    population_millions,
                    electrification_percentage,
                    grid_coverage_percentage,
                    alternative_energy_percentage,
                    total_buildings,
                    buildings_within_500m,
                    education_facilities,
                    health_facilities,
                    ST_AsGeoJSON(geom) as geometry_geojson
                FROM district_electrification
                WHERE province = :province
                  AND disco = :disco
                  AND electrification_percentage BETWEEN :min_elect AND :max_elect
                ORDER BY population_millions DESC
            """), {
                "province": province,
                "disco": disco,
                "min_elect": min_electrification,
                "max_elect": max_electrification
            })

            features = []
            for row in result:
                district_data = {
                    "district": row.district,
                    "population_millions": row.population_millions,
                    "electrification_percentage": row.electrification_percentage,
                    "grid_coverage_percentage": row.grid_coverage_percentage,
                    "alternative_energy_percentage": row.alternative_energy_percentage,
                    "total_buildings": row.total_buildings,
                    "buildings_within_500m": row.buildings_within_500m,
                    "education_facilities": row.education_facilities,
                    "health_facilities": row.health_facilities,
                    "geometry_geojson": row.geometry_geojson
                }

                # Create GeoJSON feature
                feature = {
                    "type": "Feature",
                    "properties": {
                        "province": province,
                        "disco": disco,
                        "district": district_data["district"],
                        "population_millions": round(district_data["population_millions"], 2),
                        "electrification_percentage": round(district_data["electrification_percentage"], 2),
                        "grid_coverage_percentage": round(district_data["grid_coverage_percentage"], 2),
                        "alternative_energy_percentage": round(district_data["alternative_energy_percentage"], 2),
                        "total_buildings": district_data["total_buildings"],
                        "buildings_within_500m": district_data["buildings_within_500m"],
                        "education_facilities": district_data["education_facilities"],
                        "health_facilities": district_data["health_facilities"],
                        "electrification_category": "Very Low" if district_data["electrification_percentage"] < 20 else "Low" if district_data["electrification_percentage"] < 40 else "Medium" if district_data["electrification_percentage"] < 60 else "High" if district_data["electrification_percentage"] < 80 else "Very High"
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [0, 0]  # Placeholder - would be actual district geometry
                    }
                }
                features.append(feature)

            return {
                "success": True,
                "province": province,
                "disco": disco,
                "type": "FeatureCollection",
                "features": features,
                "metadata": {
                    "total_districts": len(features),
                    "electrification_range": {
                        "min": min_electrification,
                        "max": max_electrification
                    },
                    "legend_categories": [
                        {"label": "Very Low (<20%)", "color": "#d73027", "min": 0, "max": 20},
                        {"label": "Low (20-40%)", "color": "#fc8d59", "min": 20, "max": 40},
                        {"label": "Medium (40-60%)", "color": "#fee08b", "min": 40, "max": 60},
                        {"label": "High (60-80%)", "color": "#d9ef8b", "min": 60, "max": 80},
                        {"label": "Very High (80-100%)", "color": "#91cf60", "min": 80, "max": 100}
                    ]
                }
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/population-clusters")
async def get_population_clusters(
    # Get population clusters with filtering options
    province: str = Query(None, description="Filter by province"),
    disco: str = Query(None, description="Filter by DISCO"),
    min_population: int = Query(1000, description="Minimum population threshold"),
    max_population: int = Query(100000, description="Maximum population threshold"),
    cluster_limit: int = Query(1000, description="Maximum number of clusters to return"),
    current_user: dict = Depends(require_permission("read"))
):
    """
    Get population clusters for visualization at higher zoom levels.
    Returns GeoJSON features for population cluster centroids.
    """
    try:
        with engine.connect() as conn:
            # Build dynamic query based on filters
            where_conditions = []
            params = {}

            if province:
                where_conditions.append("pc.province_x = :province")
                params["province"] = province

            if disco:
                # Find districts in the specified DISCO
                disco_districts_result = conn.execute(text("""
                    SELECT DISTINCT district
                    FROM district_electrification
                    WHERE disco = :disco
                """), {"disco": disco})

                disco_districts = [row[0] for row in disco_districts_result]
                if disco_districts:
                    where_conditions.append("pc.district IN :districts")
                    params["districts"] = tuple(disco_districts)

            # Add population filter
            where_conditions.append("pc.population BETWEEN :min_pop AND :max_pop")
            params["min_pop"] = min_population
            params["max_pop"] = max_population

            where_clause = " AND ".join(where_conditions) if where_conditions else "1=1"

            # Get population clusters
            query = f"""
                SELECT
                    pc.uid,
                    pc.province_x as province,
                    pc.district,
                    pc.population,
                    pc.num_buildings,
                    pc.num_connections,
                    pc.distance_to_grid_km,
                    pc.least_cost_electrification_technology,
                    pc.has_schools,
                    pc.has_hospitals,
                    pc.num_schools,
                    pc.num_hospitals,
                    ST_AsGeoJSON(pc.geom) as geometry_geojson
                FROM population_cluster_centroids pc
                WHERE {where_clause}
                ORDER BY pc.population DESC
                LIMIT :limit
            """

            result = conn.execute(text(query), {**params, "limit": cluster_limit})

            features = []
            for row in result:
                cluster_data = {
                    "uid": row.uid,
                    "province": row.province,
                    "district": row.district,
                    "population": row.population,
                    "num_buildings": row.num_buildings,
                    "num_connections": row.num_connections,
                    "distance_to_grid_km": row.distance_to_grid_km,
                    "least_cost_electrification_technology": row.least_cost_electrification_technology,
                    "has_schools": row.has_schools,
                    "has_hospitals": row.has_hospitals,
                    "num_schools": row.num_schools,
                    "num_hospitals": row.num_hospitals,
                    "geometry_geojson": row.geometry_geojson
                }

                # Calculate electrification percentage for this cluster
                electrification_pct = 0.0
                if cluster_data["num_buildings"] and cluster_data["num_buildings"] > 0:
                    electrification_pct = (cluster_data["num_connections"] / cluster_data["num_buildings"]) * 100

                # Create GeoJSON feature
                feature = {
                    "type": "Feature",
                    "properties": {
                        "cluster_id": cluster_data["uid"],
                        "province": cluster_data["province"],
                        "district": cluster_data["district"],
                        "population": cluster_data["population"],
                        "num_buildings": cluster_data["num_buildings"],
                        "num_connections": cluster_data["num_connections"],
                        "electrification_percentage": round(electrification_pct, 2),
                        "distance_to_grid_km": cluster_data["distance_to_grid_km"],
                        "electrification_technology": cluster_data["least_cost_electrification_technology"],
                        "has_schools": cluster_data["has_schools"],
                        "has_hospitals": cluster_data["has_hospitals"],
                        "num_schools": cluster_data["num_schools"] or 0,
                        "num_hospitals": cluster_data["num_hospitals"] or 0,
                        "cluster_size_category": _categorize_cluster_size(cluster_data["population"])
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [0, 0]  # Would be parsed from geometry_geojson in production
                    }
                }
                features.append(feature)

            return {
                "success": True,
                "type": "FeatureCollection",
                "features": features,
                "metadata": {
                    "total_clusters": len(features),
                    "filters_applied": {
                        "province": province,
                        "disco": disco,
                        "population_range": {
                            "min": min_population,
                            "max": max_population
                        }
                    },
                    "cluster_size_legend": [
                        {"label": "Small (<5K)", "color": "#1f77b4", "min": 0, "max": 5000},
                        {"label": "Medium (5K-20K)", "color": "#ff7f0e", "min": 5000, "max": 20000},
                        {"label": "Large (20K-50K)", "color": "#2ca02c", "min": 20000, "max": 50000},
                        {"label": "Very Large (>50K)", "color": "#d62728", "min": 50000, "max": 1000000}
                    ]
                }
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


def _categorize_cluster_size(population: int) -> str:
    """
    Categorize population cluster size for visualization.
    """
    if population < 5000:
        return "Small"
    elif population < 20000:
        return "Medium"
    elif population < 50000:
        return "Large"
    else:
        return "Very Large"


@router.get("/visualization/config")
async def get_visualization_config(current_user: dict = Depends(require_permission("read"))):
    """
    Get visualization configuration for CER dashboard choropleth rendering.
    Provides map layers, styles, and interaction settings for the frontend.
    """
    try:
        with engine.connect() as conn:
            # Get electrification statistics for default ranges
            stats_result = conn.execute(text("""
                SELECT
                    MIN(electrification_percentage) as min_electrification,
                    MAX(electrification_percentage) as max_electrification,
                    AVG(electrification_percentage) as avg_electrification,
                    COUNT(DISTINCT province) as province_count,
                    COUNT(DISTINCT disco) as disco_count,
                    COUNT(*) as district_count
                FROM district_electrification
            """))

            stats_row = stats_result.fetchone()
            stats = {
                "min_electrification": stats_row.min_electrification,
                "max_electrification": stats_row.max_electrification,
                "avg_electrification": stats_row.avg_electrification,
                "province_count": stats_row.province_count,
                "disco_count": stats_row.disco_count,
                "district_count": stats_row.district_count
            }

            return {
                "success": True,
                "config": {
                    "map_settings": {
                        "center": [30.3753, 69.3451],  # Pakistan center coordinates
                        "zoom": 6,
                        "min_zoom": 5,
                        "max_zoom": 12,
                        "zoom_thresholds": {
                            "province_level": 6,
                            "disco_level": 8,
                            "district_level": 10,
                            "population_clusters": 11
                        }
                    },
                    "layers": {
                        "province_boundaries": {
                            "geoserver_layer": "pk_power:province_boundaries",
                            "default_style": "province_choropleth",
                            "visible_at_zoom": [5, 7]
                        },
                        "disco_boundaries": {
                            "geoserver_layer": "pk_power:disco_boundaries",
                            "default_style": "disco_choropleth",
                            "visible_at_zoom": [8, 10]
                        },
                        "district_boundaries": {
                            "geoserver_layer": "pk_power:district_boundaries",
                            "default_style": "district_choropleth",
                            "visible_at_zoom": [10, 12]
                        },
                        "population_clusters": {
                            "geoserver_layer": "PK_POWER:Clusters_Centroids",
                            "tile_url": "/pk-energy/tiles/Clusters_Centroids/{z}/{x}/{y}.png",
                            "wms_params": {
                                "format": "image/png",
                                "transparent": "true"
                            }
                        }
                    },
                    "choropleth_settings": {
                        "attribute": "electrification_percentage",
                        "color_scheme": "RdYlGn",  # Red-Yellow-Green
                        "classes": 5,
                        "classification_method": "quantile",
                        "opacity": 0.7,
                        "stroke_color": "#ffffff",
                        "stroke_width": 1,
                        "legend_position": "bottomright"
                    },
                    "filters": {
                        "electrification_slider": {
                            "min": round(stats["min_electrification"], 1),
                            "max": round(stats["max_electrification"], 1),
                            "default_min": 0,
                            "default_max": 100,
                            "step": 5
                        },
                        "province_selector": {
                            "endpoint": "/pk-energy/cer/analytics/provinces",
                            "default": None
                        },
                        "disco_selector": {
                            "endpoint": "/pk-energy/cer/analytics/provinces/{province}/discos",
                            "default": None
                        }
                    },
                    "interactions": {
                        "click_enabled": True,
                        "hover_enabled": True,
                        "drill_down_enabled": True,
                        "popup_template": {
                            "province": [
                                {"field": "province", "label": "Province"},
                                {"field": "district_count", "label": "Districts"},
                                {"field": "total_population_millions", "label": "Population (M)"},
                                {"field": "avg_electrification_percentage", "label": "Avg Electrification %"}
                            ],
                            "disco": [
                                {"field": "disco", "label": "DISCO"},
                                {"field": "district_count", "label": "Districts"},
                                {"field": "total_population_millions", "label": "Population (M)"},
                                {"field": "avg_electrification_percentage", "label": "Avg Electrification %"}
                            ],
                            "district": [
                                {"field": "district", "label": "District"},
                                {"field": "population_millions", "label": "Population (M)"},
                                {"field": "electrification_percentage", "label": "Electrification %"},
                                {"field": "total_buildings", "label": "Total Buildings"}
                            ]
                        }
                    },
                    "analytics_panels": {
                        "province_summary": {
                            "endpoint": "/pk-energy/cer/analytics/provinces",
                            "charts": ["electrification_distribution", "population_comparison"],
                            "table_columns": ["province", "district_count", "total_population_millions", "avg_electrification_percentage"]
                        },
                        "disco_summary": {
                            "endpoint": "/pk-energy/cer/analytics/provinces/{province}/discos",
                            "charts": ["electrification_trends", "coverage_analysis"],
                            "table_columns": ["disco", "district_count", "total_population_millions", "avg_electrification_percentage"]
                        },
                        "district_details": {
                            "endpoint": "/pk-energy/cer/analytics/provinces/{province}/discos/{disco}/districts",
                            "charts": ["priority_ranking", "infrastructure_gaps"],
                            "table_columns": ["district", "population_millions", "electrification_percentage", "priority_score"]
                        }
                    }
                },
                "statistics": {
                    "total_provinces": stats["province_count"],
                    "total_discos": stats["disco_count"],
                    "total_districts": stats["district_count"],
                    "electrification_range": {
                        "min": round(stats["min_electrification"], 1),
                        "max": round(stats["max_electrification"], 1),
                        "average": round(stats["avg_electrification"], 1)
                    }
                }
            }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating visualization config: {str(e)}")


