import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from todo.store import TodoStore  # noqa: E402


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = TodoStore(Path(self.tmp.name) / "todos.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_list(self):
        self.store.add("우유 사기")
        self.store.add("메일 답장")
        self.assertEqual([t.title for t in self.store.list()], ["우유 사기", "메일 답장"])

    def test_complete(self):
        todo = self.store.add("우유 사기")
        self.store.complete(todo.id)
        self.assertEqual(self.store.list(include_done=False), [])

    def test_complete_missing(self):
        with self.assertRaises(KeyError):
            self.store.complete(99)


if __name__ == "__main__":
    unittest.main()
