"""Choose a worker from explicitly supplied metadata; never dispatch anything."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class WorkloadKind(StrEnum):
    ASR = "asr"
    LLM = "llm"


class SelectionReason(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"
    LOCAL_FALLBACK = "local_fallback"


class NoEligibleWorker(LookupError):
    """No available worker matches both the assignment and its policy."""


def _identifier(value: object) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 128
        and value.isprintable()
        and not any(c.isspace() for c in value)
    )


@dataclass(frozen=True)
class Workload:
    kind: WorkloadKind
    model: str

    def __post_init__(self) -> None:
        if type(self.kind) is not WorkloadKind or not _identifier(self.model):
            raise ValueError("workload requires a supported kind and model")


@dataclass(frozen=True)
class Capability:
    workload: Workload
    units_per_second: float

    def __post_init__(self) -> None:
        if not isinstance(self.workload, Workload):
            raise ValueError("capability requires a typed workload")
        if type(self.units_per_second) not in (int, float) or not 0 < self.units_per_second <= 1e9:
            raise ValueError("capability requires a positive bounded rate")


@dataclass(frozen=True)
class WorkerSnapshot:
    worker_id: str
    local: bool
    available: bool
    load_percent: int
    capabilities: tuple[Capability, ...]

    def __post_init__(self) -> None:
        if not _identifier(self.worker_id) or type(self.local) is not bool or type(self.available) is not bool:
            raise ValueError("invalid worker identity or availability")
        if type(self.load_percent) is not int or not 0 <= self.load_percent <= 100:
            raise ValueError("worker load must be an integer from 0 to 100")
        if not isinstance(self.capabilities, tuple) or any(
            not isinstance(capability, Capability) for capability in self.capabilities
        ):
            raise ValueError("worker capabilities must be a tuple of typed capabilities")
        if len({capability.workload for capability in self.capabilities}) != len(self.capabilities):
            raise ValueError("worker contains duplicate capabilities")


@dataclass(frozen=True)
class Selection:
    worker_id: str
    reason: SelectionReason


def select_worker(
    workload: Workload,
    workers: Iterable[WorkerSnapshot],
    *,
    manual_worker_id: str | None = None,
    allow_local_fallback: bool = False,
    local_only: bool = False,
) -> Selection:
    """Use expected free throughput for auto mode, with stable tie-breaks.

    In manual mode, select only the assigned worker unless a local fallback
    was explicitly allowed. Fallback still requires the exact model/kind.
    """
    if not isinstance(workload, Workload):
        raise ValueError("selection requires a typed workload")
    if manual_worker_id is not None and not _identifier(manual_worker_id):
        raise ValueError("invalid selected worker identity")
    if type(allow_local_fallback) is not bool or type(local_only) is not bool:
        raise ValueError("invalid selection policy")

    seen: set[str] = set()
    eligible: list[tuple[float, WorkerSnapshot]] = []
    for worker in workers:
        if not isinstance(worker, WorkerSnapshot) or worker.worker_id in seen:
            raise ValueError("invalid or duplicate worker snapshot")
        seen.add(worker.worker_id)
        if not worker.available or worker.load_percent == 100 or (local_only and not worker.local):
            continue
        for capability in worker.capabilities:
            if capability.workload == workload:
                estimated_rate = capability.units_per_second * (100 - worker.load_percent) / 100
                eligible.append((estimated_rate, worker))
                break

    if manual_worker_id is not None:
        if any(worker.worker_id == manual_worker_id for _, worker in eligible):
            return Selection(manual_worker_id, SelectionReason.MANUAL)
        if not allow_local_fallback:
            raise NoEligibleWorker("the selected worker is unavailable or incompatible")
        eligible = [(rate, worker) for rate, worker in eligible if worker.local]
        reason = SelectionReason.LOCAL_FALLBACK
    else:
        reason = SelectionReason.AUTOMATIC

    if not eligible:
        raise NoEligibleWorker("no available worker supports this workload")
    best = min(eligible, key=lambda item: (-item[0], not item[1].local, item[1].worker_id))[1]
    return Selection(best.worker_id, reason)
