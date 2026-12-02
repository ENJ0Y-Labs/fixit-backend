from pydantic import BaseModel, ConfigDict


class NotificationReadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    read: bool = True
