from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers.cer_infrastructure import router as cer_infrastructure_router
from routers.auth import router as auth_router

app = FastAPI(
    title="CER Dashboard Backend",
    version="1.0.0",
    description="Pakistan CER Dashboard API with Authentication"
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

# Include CER Infrastructure router (district electrification data and population clusters)
app.include_router(cer_infrastructure_router, prefix="/pk-energy", tags=["CER Infrastructure"])

@app.get("/healthcheck")
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}

@app.get("/healthcheck")
def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}