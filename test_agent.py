import unittest
from skill_manager import SkillManager
from memory_manager import MemoryManager
from tool_system import ToolSystem
from model_engine import ModelEngine
from agent_loop import AgentLoop

class TestAgentAndSkills(unittest.TestCase):
    def test_skill_manager(self):
        sm = SkillManager()
        skills = sm.list_skills()
        self.assertIn("flutter", skills)
        self.assertIn("spring_boot", skills)
        self.assertIn("kubernetes", skills)

        content = sm.get_skill_content("flutter")
        self.assertIsNotNone(content)
        self.assertIn("Riverpod", content)

        relevant = sm.find_relevant_skills("How to build a Flutter app with Riverpod?")
        self.assertTrue(len(relevant) > 0)

    def test_agent_loop_init(self):
        mem = MemoryManager(db_path="test_agent.db")
        cfg = {"model": "test", "ollama_url": "http://localhost:11434"}
        engine = ModelEngine(cfg)
        tools = ToolSystem()
        agent = AgentLoop(cfg, mem, engine, tools)
        self.assertIsNotNone(agent)
        mem.close()

if __name__ == "__main__":
    unittest.main()
