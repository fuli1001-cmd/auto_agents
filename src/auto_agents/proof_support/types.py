"""Small controller-owned contracts; plans are prose, not authority tokens."""
from dataclasses import dataclass
from typing import Any, Dict


class RepairBlocked(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FailureIncident:
    identity: str
    owner: Dict[str, Any]
    phase: str
    code: str
    check: str
    event: Dict[str, Any]
    candidate: str = ''
    status: str = 'open'
    revision: int = 1
    version: int = 1
    domain: str = 'unknown'


@dataclass(frozen=True)
class ProofAmendmentReceipt:
    policy: str
    inputs: str
    decision: str
    changes: Dict[str, Any]
    verdict: Dict[str, Any]
    version: int = 1
