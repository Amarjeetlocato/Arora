import unittest
from screen_tool import ScreenTool
from self_improver import SelfImprover
from memory_manager import MemoryManager

class TestAdvancedFeatures(unittest.TestCase):
    def test_screen_tool_init(self):
        st = ScreenTool()
        self.assertIsNotNone(st)

    def test_self_improver(self):
        mem = MemoryManager(db_path="test_improve.db")
        si = SelfImprover(mem)
        si.record_outcome("Test task", success=False, error_message="SyntaxError")

        facts = mem.get_facts(min_importance=1)
        self.assertIsNotNone(facts)
        mem.close()

if __name__ == "__main__":
    unittest.main()
