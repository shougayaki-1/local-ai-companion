import unittest

from packages.scheduler.worker_selection import (
    Capability,
    NoEligibleWorker,
    SelectionReason,
    WorkerSnapshot,
    Workload,
    WorkloadKind,
)


class WorkerSelectionTests(unittest.TestCase):
    def test_auto_considers_model_kind_load_and_local_tie_break(self):
        from packages.scheduler.worker_selection import select_worker

        reply = Workload(WorkloadKind.LLM, "local-model")
        speech = Workload(WorkloadKind.ASR, "local-model")
        workers = [
            WorkerSnapshot("worker-rem", False, True, 50, (Capability(reply, 80),)),
            WorkerSnapshot("worker-loc", True, True, 0, (Capability(reply, 40),)),
            WorkerSnapshot("worker-asr", False, True, 0, (Capability(speech, 900),)),
            WorkerSnapshot("worker-off", False, False, 0, (Capability(reply, 900),)),
        ]
        self.assertEqual(select_worker(reply, workers).worker_id, "worker-loc")
        self.assertEqual(select_worker(reply, reversed(workers)).worker_id, "worker-loc")
        self.assertEqual(select_worker(speech, workers).worker_id, "worker-asr")
        self.assertEqual(select_worker(reply, [workers[0], workers[2]]).worker_id, "worker-rem")

    def test_manual_exact_selection_and_explicit_local_only_fallback(self):
        from packages.scheduler.worker_selection import select_worker

        task = Workload(WorkloadKind.ASR, "whisper-small")
        other = Workload(WorkloadKind.ASR, "whisper-medium")
        remote = WorkerSnapshot("windows", False, True, 20, (Capability(task, 80),))
        local = WorkerSnapshot("mac", True, True, 50, (Capability(task, 30),))
        wrong_model = WorkerSnapshot("spare", True, True, 0, (Capability(other, 900),))
        self.assertEqual(select_worker(task, [remote, local], manual_worker_id="mac").reason, SelectionReason.MANUAL)
        with self.assertRaises(NoEligibleWorker):
            select_worker(task, [remote, local], manual_worker_id="missing")
        chosen = select_worker(task, [remote, local, wrong_model], manual_worker_id="missing", allow_local_fallback=True)
        self.assertEqual((chosen.worker_id, chosen.reason), ("mac", SelectionReason.LOCAL_FALLBACK))
        with self.assertRaises(NoEligibleWorker):
            select_worker(task, [remote, wrong_model], manual_worker_id="missing", allow_local_fallback=True)
        with self.assertRaises(NoEligibleWorker):
            select_worker(task, [remote], local_only=True)
