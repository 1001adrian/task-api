import unittest
from tasks import TaskStore

class TestTaskStore(unittest.TestCase):
    def setUp(self):
        self.store = TaskStore()
    def test_create_and_get(self):
        t = self.store.create("Study REST")
        self.assertEqual(t["id"], 1)
        self.assertFalse(t["done"])
        self.assertEqual(self.store.get(1)["title"], "Study REST")
    def test_create_requires_title(self):
        with self.assertRaises(ValueError):
            self.store.create("  ")
    def test_update_and_delete(self):
        self.store.create("A")
        self.assertTrue(self.store.update(1, done=True)["done"])
        self.assertTrue(self.store.delete(1))
        self.assertIsNone(self.store.get(1))
        self.assertFalse(self.store.delete(99))

if __name__ == "__main__":
    unittest.main()
