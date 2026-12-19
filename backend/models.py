from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Role = Literal["volunteer", "shelter-coordinator"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Supply = Literal[
    "Blankets", "Winter jackets", "Sweaters", "Thermal clothing", "Winter socks",
    "Gloves", "Warm hats", "Scarves", "Winter boots", "Sleeping bags",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignIn(Input):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class SignUp(SignIn):
    password: Annotated[str, StringConstraints(min_length=12, max_length=256)]
    role: Role
    phone: Phone


class VolunteerProfile(Input):
    name: Name
    phone: Phone
    description: Description = ""


class ShelterProfile(Input):
    shelterName: Name
    location: Address
    phone: Phone
    description: Description = ""


class RequestItem(Input):
    supply: Supply
    quantity: Annotated[int, Field(strict=True, ge=1, le=9_007_199_254_740_991)]


class AddRequest(Input):
    items: Annotated[list[RequestItem], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def unique_supplies(self):
        if len({item.supply for item in self.items}) != len(self.items):
            raise ValueError("Each supply can appear only once.")
        return self


class AssignDelivery(Input):
    requestId: Identifier
    volunteerEmail: EmailStr
    source: Name
    pickupAddress: Address
    distance: Annotated[Decimal, Field(ge=0, le=50000, max_digits=7, decimal_places=2, allow_inf_nan=False)]


class CompleteDelivery(Input):
    id: Identifier


class RoutePoint(BaseModel):
    position: str
    label: str
