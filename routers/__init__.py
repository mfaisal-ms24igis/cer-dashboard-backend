from .general import router as general_router
from .pk_energy_infrastructure import router as pk_energy_infrastructure_router
from .cer_infrastructure import router as cer_infrastructure_router
from .auth import router as auth_router

__all__ = ['general_router', 'pk_energy_infrastructure_router', 'cer_infrastructure_router', 'auth_router']