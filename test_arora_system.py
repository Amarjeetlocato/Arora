import unittest
from memory_manager import MemoryManager
from model_engine import ModelEngine

class TestAroraSystem(unittest.TestCase):
    def test_model_engine_config(self):
        cfg = {"model": "test-model", "ollama_url": "http://localhost:11434", "timeout": 10}
        engine = ModelEngine(cfg)
        self.assertEqual(engine.model, "test-model")
        self.assertEqual(engine.ollama_url, "http://localhost:11434")
        self.assertEqual(engine.timeout, 10)

    def test_memory_integration(self):
        mem = MemoryManager(db_path="test_integration.db")
        mem.set_profile("name", "Sir")
        mem.add_fact("coding", "Lates python features", importance=3)
        tid = mem.add_task("Test task execution")

        self.assertEqual(mem.get_profile("name"), "Sir")
        self.assertEqual(len(mem.get_facts()), 1)
        self.assertEqual(len(mem.get_pending_tasks()), 1)

        mem.complete_task(tid)
        self.assertEqual(len(mem.get_pending_tasks()), 0)
        mem.close()

if __name__ == "__main__":
    unittest.main()
