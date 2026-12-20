"""Device / NAS / template repository ports."""

from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.nas_repository import NasRepository
from app.devices.domain.repositories.template_repository import TemplateRepository

__all__ = ["DeviceRepository", "NasRepository", "TemplateRepository"]
