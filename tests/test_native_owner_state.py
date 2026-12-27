import unittest
from apps.controller.native_owner_state import FreshSession, MemberBinding, NativeOwnerState, OutputRoute
from apps.controller.output_consent import OutputConsent
from packages.memory.short_term import Turn


class OwnerStateTests(unittest.TestCase):
    def test_last_source_guard_mutation_denies_old_route(self):
        owner = NativeOwnerState()
        route = OutputRoute('1', '2', '3', 1)
        owner.set_route(route)
        policy = OutputConsent(route, owner)
        def guard(context):
            owner.set_route(OutputRoute('1', '2', '4', 2))
            return True
        policy.bind_source_guard(guard)
        self.assertTrue(policy.set('5', True))
        self.assertIsNone(policy('2', (Turn('5', 0, 'synthetic'),)))
        self.assertFalse(policy.set('5', True))
        with self.assertRaises(ValueError):
            owner.set_route(route)

    def test_owner_generation_changes_even_on_revoke_restore(self):
        owner = NativeOwnerState()
        native = object()
        receipt = FreshSession(native, 1)
        owner.set_fresh(receipt)
        binding = MemberBinding(1, 2, 3, 4, 1, False)
        owner.set_member(4, binding)
        snapshot = owner.snapshot()
        owner.set_fresh(None)
        with self.assertRaises(ValueError):
            owner.set_fresh(receipt)
        owner.set_fresh(FreshSession(native, 2))
        self.assertIsNot(snapshot, owner.snapshot())
        self.assertGreater(owner.snapshot().generation, snapshot.generation)
        owner.set_member(4, None)
        with self.assertRaises(ValueError):
            owner.set_member(4, binding)
