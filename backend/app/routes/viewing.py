"""What of an item each caller gets to see."""

from ..auth.workspace import Access
from ..schemas import ItemOut
from ..services import lending


def show_items(items: list[ItemOut], access: Access) -> list[ItemOut]:
    if access.is_borrower:
        items = [lending.for_borrower(item, access.user_id) for item in items]
    for item in items:
        for loan in item.loans:
            loan.mine = access.user_id is not None and loan.borrower_user_id == access.user_id
    return items
