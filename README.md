# CER Dashboard Backend

A FastAPI-based backend service for the Pakistan CER (Customer Electrification Record) Dashboard, providing authentication, choropleth data, and population cluster analytics.

## Features

- **JWT Authentication** with role-based access control (GUEST, USER, ADMIN)
- **Choropleth Data** for province, DISCO, and district-level electrification statistics
- **Population Clusters** with filtering and analytics
- **Visualization Configuration** for map rendering settings
- **PostgreSQL + PostGIS** for spatial data management
- **GeoServer Integration** for map tile serving

## Prerequisites

- Python 3.8+
- PostgreSQL with PostGIS extension
- GeoServer (optional, for tile serving)

## Quick Start

### 1. Clone and Setup

```bash
git clone <your-repo-url>
cd cer-dashboard-backend
```

### 2. Create Virtual Environment

```bash
python -m venv venv
# On Windows:
venv\Scripts\activate
# On macOS/Linux:
source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Environment Configuration

Copy the example environment file and configure your settings:

```bash
cp .env.example .env
```

Edit `.env` with your actual values:

```bash
# Database Configuration
DATABASE_URL="postgresql://username:password@localhost:5432/your_database"

# JWT Configuration
SECRET_KEY="your_super_secret_key_here_change_this_in_production_12345678901234567890123456789012"

# GeoServer Configuration (optional)
GEOSERVER_BASE_URL="http://localhost:8085/geoserver"
WORKSPACE="PK_POWER"
GEOSERVER_USER="admin"
GEOSERVER_PASS="geoserver"
```

### 5. Database Setup

Ensure your PostgreSQL database has the required tables:
- `users` table with columns: `id`, `email`, `hashed_password`, `is_active`, `role`
- `district_electrification` table with electrification data
- `population_cluster_centroids` table with cluster data

### 6. Run the Application

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`

## API Endpoints

### Authentication
- `POST /auth/register` - User registration
- `POST /auth/login` - User login
- `POST /auth/refresh` - Refresh access token
- `GET /auth/me` - Get current user info
- `POST /auth/logout` - Logout

### CER Dashboard
- `GET /pk-energy/cer/analytics/provinces` - Province-level choropleth data
- `GET /pk-energy/cer/analytics/provinces/{province}/discos` - DISCO-level data
- `GET /pk-energy/cer/analytics/provinces/{province}/discos/{disco}/districts` - District-level data
- `GET /pk-energy/cer/population-clusters` - Population cluster data
- `GET /pk-energy/visualization/config` - Map visualization configuration

### General Infrastructure
- `GET /tiles/{layer_group}/{z}/{x}/{y}.png` - Generic tile serving for map layers (accessible from any dashboard)
- `GET /pk-energy/tiles/{layer_group}/{z}/{x}/{y}.png` - Tile serving for map layers (backward compatibility)

### PK Energy Infrastructure
- `GET /pk-energy/infrastructure/gaps` - Infrastructure gaps analysis
- `GET /pk-energy/population-clusters` - Population cluster analytics
- `GET /pk-energy/analytics/population-clusters` - Population cluster statistics

### Health Check
- `GET /healthcheck` - Application health status

## User Roles & Permissions

- **GUEST**: Read-only access to choropleth data
- **USER**: Read access to all endpoints
- **ADMIN**: Full read/write access

## Development

### Running Tests

```bash
# Install test dependencies if needed
pip install pytest requests

# Run the comprehensive test suite
python test_comprehensive.py
```

### API Documentation

Once running, visit `http://localhost:8000/docs` for interactive API documentation.

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://postgres:admin@localhost:5432/PK_POWER_GRID` |
| `SECRET_KEY` | JWT signing key | Random string |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT token expiration | `30` |
| `GEOSERVER_BASE_URL` | GeoServer base URL | `http://localhost:8085/geoserver` |
| `GEOSERVER_USER` | GeoServer username | `admin` |
| `GEOSERVER_PASS` | GeoServer password | `geoserver` |

## Project Structure

```
cer-dashboard-backend/
├── main.py                 # FastAPI application
├── config.py              # Configuration settings
├── requirements.txt       # Python dependencies
├── .env.example          # Environment variables template
├── .gitignore            # Git ignore rules
├── routers/
│   ├── __init__.py
│   ├── auth.py           # Authentication endpoints
│   ├── cer_infrastructure.py  # CER dashboard endpoints
│   ├── general.py        # General infrastructure endpoints
│   └── pk_energy_infrastructure.py  # PK Energy infrastructure endpoints
└── utils/
    ├── __init__.py
    ├── cache.py          # Multi-level caching utilities
    └── tile_utils.py     # Tile coordinate utilities
```

## License

This project is part of the Pakistan Power Infrastructure initiative.