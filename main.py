from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers.general import router as general_router
from routers.pk_energy_infrastructure import router as pk_energy_infrastructure_router
from routers.cer_infrastructure import router as cer_infrastructure_router
from routers.auth import router as auth_router

app = FastAPI(
    title="PK Energy Infrastructure Backend",
    version="3.0.0",
    description="Pakistan Energy Infrastructure and CER Dashboard API"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],  # React dev servers
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include auth router (authentication endpoints)
app.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# Include general router (shared infrastructure like tiles, auth)
app.include_router(general_router, prefix="/pk-energy", tags=["General"])

# Include CER Infrastructure router (district electrification data and population clusters)
app.include_router(cer_infrastructure_router, prefix="/pk-energy", tags=["CER Infrastructure"])

# Include PK Energy Infrastructure router (population clusters and analytics)
app.include_router(pk_energy_infrastructure_router, prefix="/pk-energy", tags=["PK Energy Infrastructure"])

@app.get("/healthcheck")
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}

@app.get("/healthcheck")
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}

@app.get("/healthcheck")
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}