from fastapi import APIRouter, HTTPException, Query, Depends
from typing import List, Optional
from app.models.alert import AlertCreate, AlertResponse, AlertStatusUpdate
from app.services.alert_service import alert_service
from app.routes.auth import get_current_user

router = APIRouter(prefix="/alerts", tags=["Alerts"])

@router.get("", response_model=List[AlertResponse])
async def get_alerts(limit: int = Query(50, ge=1, le=200), user: dict = Depends(get_current_user)):
    alerts = await alert_service.get_alerts(limit=limit)
    return [AlertResponse(**a) for a in alerts]

@router.post("", response_model=AlertResponse)
async def create_manual_alert(alert_in: AlertCreate, user: dict = Depends(get_current_user)):
    return await alert_service.create_alert(alert_in)

@router.patch("/{alert_id}", response_model=dict)
async def update_alert_status(alert_id: str, status_update: AlertStatusUpdate, user: dict = Depends(get_current_user)):
    success = await alert_service.update_alert_status(
        alert_id=alert_id,
        resolved=status_update.resolved,
        notes=status_update.notes
    )
    if not success:
        raise HTTPException(status_code=404, detail="Alert not found.")
    return {"message": "Alert status updated successfully.", "alert_id": alert_id, "resolved": status_update.resolved}
