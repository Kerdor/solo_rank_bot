import tempfile
import unittest
from pathlib import Path

from economy.resource_ledger import ResourceLedger


class ResourceLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ledger = ResourceLedger(Path(self.temp_dir.name) / "resources.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_inventory_snapshot_and_available_quantity(self):
        self.ledger.update_inventory("donor", {"Грубая кожа": 14})
        self.assertEqual(self.ledger.available("donor", "Грубая кожа"), 14)

    def test_active_trade_reserves_items_until_terminal_status(self):
        self.ledger.update_inventory("donor", {"Кожа": 10})
        trade = self.ledger.plan_transfer("donor", "recipient", "Кожа", 6)
        self.assertEqual(self.ledger.available("donor", "Кожа"), 4)

        self.ledger.set_status(trade["id"], "preparing")
        self.ledger.set_status(trade["id"], "sent")
        self.ledger.set_status(trade["id"], "accepting")
        self.ledger.set_status(trade["id"], "completed")
        # До обновления снимка старый остаток не должен снова стать доступным.
        self.assertEqual(self.ledger.available("donor", "Кожа"), 4)
        self.ledger.update_inventory("donor", {"Кожа": 4})
        self.assertEqual(self.ledger.available("donor", "Кожа"), 4)

    def test_cannot_reserve_same_items_twice(self):
        self.ledger.update_inventory("donor", {"Зелье": 5})
        self.ledger.plan_transfer("donor", "one", "Зелье", 4)
        with self.assertRaises(ValueError):
            self.ledger.plan_transfer("donor", "two", "Зелье", 2)

    def test_team_transfer_splits_across_donors_into_separate_trades(self):
        self.ledger.update_inventory("alpha", {"Руда": 3})
        self.ledger.update_inventory("beta", {"Руда": 5})
        trades = self.ledger.plan_team_transfer("recipient", "Руда", 7)

        self.assertEqual(len(trades), 2)
        self.assertEqual({trade["item"] for trade in trades}, {"Руда"})
        self.assertEqual(sum(trade["quantity"] for trade in trades), 7)
        self.assertTrue(all(trade["status"] == "queued" for trade in trades))
        self.assertEqual(self.ledger.team_available("Руда"), 1)

    def test_insufficient_team_stock_does_not_create_partial_reservations(self):
        self.ledger.update_inventory("alpha", {"Руда": 2})
        self.ledger.update_inventory("beta", {"Руда": 1})
        with self.assertRaises(ValueError):
            self.ledger.plan_team_transfer("recipient", "Руда", 4)

        self.assertEqual(self.ledger.list_transfers(), [])
        self.assertEqual(self.ledger.team_available("Руда"), 3)

    def test_invalid_status_transition_is_rejected(self):
        self.ledger.update_inventory("donor", {"Кожа": 2})
        trade = self.ledger.plan_transfer("donor", "recipient", "Кожа", 1)
        with self.assertRaises(ValueError):
            self.ledger.set_status(trade["id"], "completed")

    def test_state_survives_reload(self):
        path = Path(self.temp_dir.name) / "resources.json"
        self.ledger.update_inventory("donor", {"Кожа": 8})
        trade = self.ledger.plan_transfer("donor", "recipient", "Кожа", 3)

        reloaded = ResourceLedger(path)
        self.assertEqual(reloaded.available("donor", "Кожа"), 5)
        self.assertEqual(reloaded.get_transfer(trade["id"])["recipient"], "recipient")


if __name__ == "__main__":
    unittest.main()
