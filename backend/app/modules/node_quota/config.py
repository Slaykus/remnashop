"""Fork node-traffic quota config (env). Disabled unless NODE_QUOTA_SQUAD_UUID set;
dry-run by default so live restrictions are a human decision."""

import os
from dataclasses import dataclass, field
from typing import Optional


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() == "true"


@dataclass(frozen=True, kw_only=True)
class NodeQuotaConfig:
    squad_uuid: Optional[str] = None
    node_uuids: list[str] = field(default_factory=list)
    monthly_limit_gb: float = 100.0
    dry_run: bool = True
    circuit_breaker_pct: float = 20.0
    reset_price_rub: int = 0

    @property
    def enabled(self) -> bool:
        return bool(self.squad_uuid) and bool(self.node_uuids)


def load_node_quota_config() -> NodeQuotaConfig:
    nodes = [
        n.strip()
        for n in os.environ.get("NODE_QUOTA_NODE_UUIDS", "").split(",")
        if n.strip()
    ]
    return NodeQuotaConfig(
        squad_uuid=os.environ.get("NODE_QUOTA_SQUAD_UUID", "").strip() or None,
        node_uuids=nodes,
        monthly_limit_gb=float(os.environ.get("NODE_QUOTA_MONTHLY_LIMIT_GB", "100")),
        dry_run=_env_bool("NODE_QUOTA_DRY_RUN", True),
        circuit_breaker_pct=float(os.environ.get("NODE_QUOTA_CIRCUIT_BREAKER_PCT", "20")),
        reset_price_rub=int(os.environ.get("NODE_QUOTA_RESET_PRICE_RUB", "0")),
    )
