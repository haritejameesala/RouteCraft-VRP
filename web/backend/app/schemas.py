from __future__ import annotations

import uuid
from pydantic import BaseModel, EmailStr, Field, model_validator


class AuthRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class AuthLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class Coordinate(BaseModel):
    latitude: float = Field(ge=-85.05112878, le=85.05112878)
    longitude: float = Field(ge=-180, le=180)


class RegionResolveRequest(BaseModel):
    locations: list[Coordinate] = Field(min_length=1, max_length=10001)
    buffer_km: float = Field(default=5.0, ge=0, le=100)


class RegionExtractResponse(BaseModel):
    region_id: str
    name: str
    pbf_url: str
    bounds: tuple[float, float, float, float]


class RegionResolveResponse(BaseModel):
    requested_bbox: dict[str, float]
    extracts: list[RegionExtractResponse]


class EnsureGraphRequest(RegionResolveRequest):
    pass


class EnsureGraphResponse(BaseModel):
    status: str
    graph_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    access_token: str | None = None
    reused: bool = False


class LocationInput(BaseModel):
    id: int
    name: str = ""
    latitude: float = Field(ge=-85.05112878, le=85.05112878)
    longitude: float = Field(ge=-180, le=180)
    demand: int = Field(default=0, ge=0)


class DepotInput(LocationInput):
    dedicated_vehicles: int = Field(default=2, ge=0, le=10000)
    max_adhoc_vehicles: int = Field(default=1, ge=0, le=10000)

    @model_validator(mode="after")
    def depot_has_no_demand(self):
        if self.demand != 0:
            raise ValueError("Depot demand must be zero.")
        return self


class FleetInput(BaseModel):
    vehicle_capacity: int = Field(gt=0, le=1000000)


class WeightsInput(BaseModel):
    distance: float = Field(default=0.40, ge=0)
    time: float = Field(default=0.35, ge=0)
    cost: float = Field(default=0.25, ge=0)

    @model_validator(mode="after")
    def positive_total(self):
        if self.distance + self.time + self.cost <= 0:
            raise ValueError("At least one objective weight must be positive.")
        return self


class OptimizationRequest(BaseModel):
    graph_id: uuid.UUID
    customers: list[LocationInput] = Field(max_length=5000)
    depots: list[DepotInput] = Field(min_length=1, max_length=100)
    fleet: FleetInput
    weights: WeightsInput = Field(default_factory=WeightsInput)
    algorithm: str = Field(default="savings", pattern="^(savings|nearest_neighbor)$")

    @model_validator(mode="after")
    def validate_ids_and_demands(self):
        customer_ids = [item.id for item in self.customers]
        depot_ids = [item.id for item in self.depots]
        if len(customer_ids) != len(set(customer_ids)):
            raise ValueError("Customer IDs must be unique.")
        if len(depot_ids) != len(set(depot_ids)):
            raise ValueError("Depot IDs must be unique.")
        if set(customer_ids) & set(depot_ids):
            raise ValueError("Depot and customer IDs must not overlap.")
        if any(item.demand > self.fleet.vehicle_capacity for item in self.customers):
            raise ValueError("A customer demand exceeds vehicle capacity.")
        return self


class JobResponse(BaseModel):
    id: uuid.UUID
    status: str
    progress: int
    graph_id: uuid.UUID | None = None
    error_message: str | None = None
    access_token: str | None = None


class OptimizationJobResponse(JobResponse):
    result: dict | None = None
