from pydantic import BaseModel, Field


class AuthenticatedPrincipal(BaseModel):
    subject_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
