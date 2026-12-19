from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator

Role = Literal["volunteer", "shelter-coordinator", "collection-coordinator"]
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
    password: str

    @field_validator("password")
    @classmethod
    def require_password(cls, password: str) -> str:
        if not password:
            raise ValueError("Enter a password.")
        return password


class CollectionStoreDetails(Input):
    storeName: Name
    coordinatorName: Name
    location: Address


class CollectionProfile(CollectionStoreDetails):
    phone: Phone
    description: Description = ""


class SignUp(SignIn):
    role: Role
    phone: Phone
    collectionStore: CollectionStoreDetails | None = None

    @model_validator(mode="after")
    def require_collection_store(self):
        if (self.role == "collection-coordinator") != (self.collectionStore is not None):
            raise ValueError("Collection coordinators must provide one collection store.")
        return self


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


class InventoryItem(Input):
    supply: Supply
    quantity: Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]


class AddRequest(Input):
    collectionId: Identifier | None = None
    items: Annotated[list[RequestItem], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def unique_supplies(self):
        if len({item.supply for item in self.items}) != len(self.items):
            raise ValueError("Each supply can appear only once.")
        return self


class CompleteDelivery(Input):
    id: Identifier


class RoutePoint(BaseModel):
    position: str
    label: str
