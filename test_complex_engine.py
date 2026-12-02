import unittest
import pathlib
import sys
from code_inspector import CodeInspector
from advanced_planner import AdvancedPlanner
from self_healer import SelfHealer

class TestComplexEngine(unittest.TestCase):
    def test_code_inspector(self):
        inspector = CodeInspector()
        res = inspector.inspect_python_file("code_inspector.py")
        self.assertIn("classes", res)
        self.assertIn("CodeInspector", res["classes"])

    def test_advanced_planner(self):
        planner = AdvancedPlanner(state_file="test_plan.json")
        plan = planner.create_plan("Refactor database layer")
        self.assertEqual(plan["current_step"], 1)

        updated = planner.advance_step()
        self.assertEqual(updated["current_step"], 2)

    def test_self_healer(self):
        healer = SelfHealer()
        # Pass test command list or simple valid python command
        res = healer.run_tests_and_diagnose(f"{sys.executable} -c \"print('Hello')\"")
        self.assertTrue(res["success"])

if __name__ == "__main__":
    unittest.main()
