from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_alert_rule_repository
from app.domain.models import AlertRuleCreate, AlertRuleResponse
from app.infrastructure.alert_rule_repository import AlertRuleRepository

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.post("/", response_model=AlertRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_alert_rule(
    data: AlertRuleCreate,
    repo: AlertRuleRepository = Depends(get_alert_rule_repository),
) -> AlertRuleResponse:
    rule = await repo.create(data)
    return AlertRuleResponse.model_validate(rule)


@router.get("/", response_model=list[AlertRuleResponse])
async def list_alert_rules(
    server_id: Optional[int] = None,
    repo: AlertRuleRepository = Depends(get_alert_rule_repository),
) -> list[AlertRuleResponse]:
    rules = await repo.list_all(server_id=server_id)
    return [AlertRuleResponse.model_validate(r) for r in rules]


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_rule(
    rule_id: int,
    repo: AlertRuleRepository = Depends(get_alert_rule_repository),
) -> None:
    deleted = await repo.delete(rule_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")
