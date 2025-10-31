"""
Simple configuration for DRE Atlas Backend
"""
import os

# Database Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:admin@localhost:5432/PK_POWER_GRID")

# Database Connection Pool Settings
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))
DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "20"))
DB_POOL_TIMEOUT = int(os.getenv("DB_POOL_TIMEOUT", "30"))
DB_POOL_RECYCLE = int(os.getenv("DB_POOL_RECYCLE", "3600"))

# GeoServer Configuration
GEOSERVER_BASE_URL = os.getenv("GEOSERVER_BASE_URL", "http://localhost:8085/geoserver")
WORKSPACE = os.getenv("WORKSPACE", "PK_POWER")
GEOSERVER_USER = os.getenv("GEOSERVER_USER", "admin")
GEOSERVER_PASS = os.getenv("GEOSERVER_PASS", "geoserver")

# JWT Configuration
SECRET_KEY = os.getenv("SECRET_KEY", "your_super_secret_key_here_change_this_in_production")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))

# API Configuration
API_V1_STR = os.getenv("API_V1_STR", "/api/v1")

# CORS Configuration
BACKEND_CORS_ORIGINS = os.getenv("BACKEND_CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")

# Database connection parameters (extracted from DATABASE_URL for convenience)
def get_db_config():
    """Extract database configuration from DATABASE_URL"""
    from urllib.parse import urlparse
    url = urlparse(DATABASE_URL)

    return {
        'host': url.hostname,
        'port': url.port,
        'database': url.path.lstrip('/'),
        'user': url.username,
        'password': url.password
    }