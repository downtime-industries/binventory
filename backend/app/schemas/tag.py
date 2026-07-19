from pydantic import BaseModel, ConfigDict

__all__ = ["TagRef", "TagWithCount"]


class TagRef(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class TagWithCount(TagRef):
    item_count: int = 0
