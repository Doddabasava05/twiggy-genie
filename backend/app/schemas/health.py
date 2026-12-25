from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app: str
    database: str
    environment: str
    database_backend: str
    database_name: str | None
    isolated_evaluation_database: bool
