import pathlib
import shutil
import subprocess
import sys


class SelfHealer:
    def __init__(self, workspace_path=None):
        self.workspace_path = pathlib.Path(workspace_path).resolve() if workspace_path else pathlib.Path.cwd()

    def detect_test_command(self):
        """Auto-detects the most appropriate test command for the current workspace."""
        ws = self.workspace_path
        if (ws / "pubspec.yaml").exists() and shutil.which("flutter"):
            return "flutter test"
        if (ws / "package.json").exists() and shutil.which("npm"):
            return "npm test"
        if (ws / "go.mod").exists() and shutil.which("go"):
            return "go test ./..."
        if (ws / "Cargo.toml").exists() and shutil.which("cargo"):
            return "cargo test"
        if ((ws / "gradlew.bat").exists() or (ws / "gradlew").exists()):
            return "gradlew.bat test" if (ws / "gradlew.bat").exists() else "./gradlew test"
        return f'"{sys.executable}" -m unittest'

    def run_tests_and_diagnose(self, test_command="auto"):
        """Runs test command, captures stdout/stderr diagnostics, and returns structured results."""
        cmd = str(test_command or "auto").strip()
        if cmd.lower() == "auto":
            cmd = self.detect_test_command()
        try:
            res = subprocess.run(
                cmd,
                shell=True,
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=90,
            )
            success = res.returncode == 0
            combined = "\n".join(part for part in (res.stdout.strip(), res.stderr.strip()) if part)
            return {
                "success": success,
                "command": cmd,
                "exit_code": res.returncode,
                "output": combined[-2500:],
            }
        except Exception as e:
            return {"success": False, "command": cmd, "output": str(e)}
