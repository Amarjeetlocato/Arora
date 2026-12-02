import ast
import urllib.request
import urllib.parse
import json
import pathlib
import subprocess
import sys
from html.parser import HTMLParser

class SearchHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.capture = False

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            for name, value in attrs:
                if name == 'href' and 'duckduckgo.com/l/?uddg=' in value:
                    self.capture = True

    def handle_data(self, data):
        if self.capture:
            self.results.append(data)
            self.capture = False

class AutonomousLearner:
    def __init__(self, workspace_path):
        self.workspace = pathlib.Path(workspace_path)

    def search_web_for_solution(self, query):
        """Searches the web for how an AI agent can implement a missing capability."""
        try:
            encoded_query = urllib.parse.quote_plus(query)
            url = f"https://html.duckduckgo.com/html/?q={encoded_query}"
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                html = response.read().decode('utf-8', errors='ignore')
                parser = SearchHTMLParser()
                parser.feed(html)
                return {"success": True, "sources": parser.results[:5]}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    def _merge_python_module(existing_code, new_code):
        """Preserves non-conflicting imports and top-level definitions when appending/updating a tool module."""
        try:
            old_tree = ast.parse(existing_code)
            new_tree = ast.parse(new_code)
        except SyntaxError:
            return new_code

        new_defs = {
            node.name
            for node in new_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        new_import_srcs = {
            (ast.get_source_segment(new_code, node) or "").strip()
            for node in new_tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
        }

        preserved_imports = []
        preserved_defs = []
        for node in old_tree.body:
            seg = (ast.get_source_segment(existing_code, node) or "").strip()
            if not seg:
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if seg not in new_import_srcs and seg not in preserved_imports:
                    preserved_imports.append(seg)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name not in new_defs:
                    preserved_defs.append(seg)

        if not preserved_defs and not preserved_imports:
            return new_code

        parts = []
        if preserved_imports:
            parts.append("\n".join(preserved_imports))
        if preserved_defs:
            parts.append("\n\n".join(preserved_defs))
        parts.append(new_code.strip())
        return "\n\n".join(parts) + "\n"

    def synthesize_new_tool(self, tool_filename, python_code):
        """Autonomously writes, compiles, and prepares a new Python tool inside workspace/tools/."""
        ws_root = self.workspace.resolve()
        raw_name = str(tool_filename or "").strip()
        if not raw_name.endswith(".py"):
            raw_name += ".py"
        rel_candidate = pathlib.Path(raw_name)
        if not rel_candidate.is_absolute() and len(rel_candidate.parts) == 1:
            rel_candidate = pathlib.Path("tools") / rel_candidate
        target = (ws_root / rel_candidate).resolve()
        try:
            if not target.is_relative_to(ws_root):
                return {"success": False, "error": f"ACCESS_DENIED: '{tool_filename}' escapes workspace."}
        except AttributeError:
            if str(ws_root) not in str(target):
                return {"success": False, "error": f"ACCESS_DENIED: '{tool_filename}' escapes workspace."}

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            prev_content = target.read_text(encoding="utf-8", errors="ignore") if target.exists() else None
            final_code = self._merge_python_module(prev_content, python_code) if prev_content else python_code
            target.write_text(final_code, encoding="utf-8")
            # Verify syntax
            res = subprocess.run([sys.executable, "-m", "py_compile", str(target)], capture_output=True, text=True)
            if res.returncode == 0:
                rel_saved = str(target.relative_to(ws_root))
                return {
                    "success": True,
                    "filepath": rel_saved,
                    "message": f"Successfully synthesized and compiled new tool: {rel_saved}",
                }
            else:
                if prev_content is not None:
                    target.write_text(prev_content, encoding="utf-8")
                else:
                    target.unlink(missing_ok=True)
                return {"success": False, "error": f"Compilation failed: {res.stderr}"}
        except Exception as e:
            return {"success": False, "error": str(e)}
