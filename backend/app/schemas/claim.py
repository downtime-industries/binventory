from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict

__all__ = ["ClaimPreview", "ClaimRequest", "ClaimOut"]


class ClaimPreview(BaseModel):
    status: str
    expires_at: datetime
    inventory_name: Optional[str] = None
    item_count: int = 0
    item_names: List[str] = []

    model_config = ConfigDict(from_attributes=True)


class ClaimRequest(BaseModel):
    keep_agent_access: bool = True


class ClaimOut(BaseModel):
    workspace_id: int
