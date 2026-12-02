import unittest
import pathlib
import os
from memory_manager import MemoryManager

class TestMemoryManager(unittest.TestCase):
    def setUp(self):
        self.test_db = "test_memory.db"
        if os.path.exists(self.test_db):
            os.remove(self.test_db)
        self.mem = MemoryManager(db_path=self.test_db)

    def tearDown(self):
        self.mem.close()
        if os.path.exists(self.test_db):
            os.remove(self.test_db)

    def test_user_profile(self):
        self.mem.set_profile("language", "Hinglish")
        self.assertEqual(self.mem.get_profile("language"), "Hinglish")

        # Test update (replace)
        self.mem.set_profile("language", "English")
        self.assertEqual(self.mem.get_profile("language"), "English")

    def test_facts(self):
        self.mem.add_fact("preference", "User prefers small code chunks", importance=3)
        self.mem.add_fact("trivia", "Python version is 3.11", importance=1)

        facts = self.mem.get_facts(min_importance=2)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["content"], "User prefers small code chunks")

    def test_bugs_and_fixes(self):
        self.mem.add_bug_fix("NullPointerException", "Uninitialized object", "Add null check", verified=True)
        fix = self.mem.get_bug_fix("NullPointerException")
        self.assertIsNotNone(fix)
        self.assertEqual(fix["solution"], "Add null check")

    def test_tasks(self):
        tid = self.mem.add_task("Implement Phase 2")
        pending = self.mem.get_pending_tasks()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["description"], "Implement Phase 2")

        self.mem.complete_task(tid)
        pending_after = self.mem.get_pending_tasks()
        self.assertEqual(len(pending_after), 0)

    def test_conversations(self):
        self.mem.log_message("user", "Hello Arora")
        self.mem.log_message("assistant", "Hello Sir!")
        history = self.mem.get_recent_conversations(limit=2)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["role"], "assistant")

if __name__ == "__main__":
    unittest.main()
