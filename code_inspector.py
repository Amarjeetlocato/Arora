import ast
import pathlib

class CodeInspector:
    def __init__(self, workspace_path=None):
        self.workspace_path = pathlib.Path(workspace_path).resolve() if workspace_path else pathlib.Path.cwd()

    def inspect_python_file(self, filepath):
        target = (self.workspace_path / filepath).resolve()
        if not target.exists() or not target.suffix == '.py':
            return {"error": "Invalid or non-existent Python file."}
        try:
            source = target.read_text(encoding='utf-8', errors='ignore')
            tree = ast.parse(source)
            classes = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
            functions = [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for n in node.names:
                        imports.append(n.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)
            return {
                "file": str(target.relative_to(self.workspace_path)),
                "classes": classes,
                "functions": functions,
                "imports": list(set(imports))
            }
        except Exception as e:
            return {"error": str(e)}
