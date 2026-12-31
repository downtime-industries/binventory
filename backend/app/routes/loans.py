from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access, get_current_workspace, require_owner
from ..database import get_session
from ..schemas import LendingSettings, LoanList, LoanOut, LoanStatus, LoanUpdate
from ..services.lending import LoanError

router = APIRouter()

MAX_ID = 2**31 - 1


@router.get("/loans", response_model=LoanList)
async def list_loans(
    status: LoanStatus = LoanStatus.all,
    item_id: Optional[int] = Query(None, ge=1, le=MAX_ID),
    skip: int = Query(0, ge=0, le=MAX_ID),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    """Who has had what, latest first. Borrowers see only their own."""
    loans, total = await services.lending.list_loans(
        session,
        access.workspace_id,
        status=status,
        item_id=item_id,
        user_id=access.user_id if access.is_borrower else None,
        skip=skip,
        limit=limit,
    )
    for loan in loans:
        loan.mine = access.user_id is not None and loan.borrower_user_id == access.user_id
    return {"loans": loans, "total": total}


@router.patch("/loans/{loan_id}", response_model=LoanOut)
async def change_due_date(
    data: LoanUpdate,
    loan_id: int = Path(ge=1, le=MAX_ID),
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        loan = await services.lending.change_due_on(session, workspace_id, loan_id, data.due_on)
    except LoanError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    return loan


@router.get("/lending", response_model=LendingSettings)
async def get_lending_settings(
    session: AsyncSession = Depends(get_session), access: Access = Depends(get_access)
):
    return {"loan_days": await services.lending.get_loan_days(session, access.workspace_id)}


@router.put("/lending", response_model=LendingSettings)
async def set_lending_settings(
    data: LendingSettings,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    await services.lending.set_loan_days(session, workspace_id, data.loan_days)
    return data
