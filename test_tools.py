import unittest
import pathlib
import os
from tool_system import ToolSystem

class TestToolSystem(unittest.TestCase):
    def setUp(self):
        self.tool = ToolSystem(workspace_path=pathlib.Path(__file__).resolve().parent)

    def test_workspace_setting(self):
        res = self.tool.set_workspace(pathlib.Path(__file__).resolve().parent)
        self.assertTrue(res)

    def test_list_files(self):
        res = self.tool.list_files(max_depth=1)
        self.assertIn("files", res)
        self.assertIn("config.json", res["files"])

    def test_read_file(self):
        res = self.tool.read_file("config.json")
        self.assertIn("content", res)
        self.assertIn("ollama_url", res["content"])

    def test_search_files(self):
        res = self.tool.search_files("config")
        self.assertIn("matches", res)
        self.assertIn("config.json", res["matches"])

    def test_analyze_project(self):
        analysis = self.tool.analyze_project()
        self.assertIn("workspace", analysis)
        self.assertIn("languages", analysis)

if __name__ == "__main__":
    unittest.main()
