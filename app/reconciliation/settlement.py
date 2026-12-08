from pathlib import Path

from app.reconciliation.models import SettlementRecord


def read_settlement_file(
    file_path: str | Path,
) -> list[SettlementRecord]:
    raise NotImplementedError