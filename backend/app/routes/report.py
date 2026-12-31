from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import get_current_workspace
from ..database import get_session
from ..schemas import ReportRequest, ReportSummary
from ..services.report import ReportError

router = APIRouter()


@router.get("/report", response_model=ReportSummary)
async def get_report_summary(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.report.get_summary(session, workspace_id)


@router.post("/report", response_class=Response)
async def create_report(
    options: ReportRequest,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    """The insurance report, as a PDF."""
    try:
        pdf = await services.report.create_report(session, workspace_id, options)
    except ReportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="home-inventory.pdf"'},
    )
