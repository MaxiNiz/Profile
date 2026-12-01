from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

class GrupoCreate(BaseModel):
    nombre: str
    descripcion: Optional[str] = ""
    creado_por: str

class GrupoResponse(BaseModel):
    id: str
    nombre: str
    descripcion: Optional[str]
    creado_por: str
    codigo_invite: str
    fecha_creacion: datetime
    activo: bool

class MiembroCreate(BaseModel):
    grupo_id: str
    alias: str
    email: Optional[str] = ""

class GastoCreate(BaseModel):
    grupo_id: str
    nombre: str
    monto: float
    pagado_por: str
    participantes: List[str]  # Lista de aliases
    descripcion: Optional[str] = ""
    montos_individuales: Optional[dict] = None  # {alias: monto} para gastos no equitativos

class DeudaResponse(BaseModel):
    deudor: str
    acreedor: str
    monto: float
    pagada: bool