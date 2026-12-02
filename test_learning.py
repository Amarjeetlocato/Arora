import unittest
from web_tool import WebTool
from knowledge_ingestor import KnowledgeIngestor
from memory_manager import MemoryManager

class TestLearningCapabilities(unittest.TestCase):
    def test_web_tool_extractor(self):
        wt = WebTool()
        # Test basic structure with a reliable public URL or mock
        self.assertIsNotNone(wt)

    def test_knowledge_ingestor(self):
        mem = MemoryManager(db_path="test_learn.db")
        ki = KnowledgeIngestor(mem)
        self.assertIsNotNone(ki)
        mem.close()

if __name__ == "__main__":
    unittest.main()
