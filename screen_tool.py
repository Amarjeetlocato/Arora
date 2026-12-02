import pathlib
import datetime
import subprocess
import sys

class ScreenTool:
    def __init__(self, output_dir="screenshots"):
        self.output_dir = pathlib.Path(__file__).resolve().parent / output_dir
        self.output_dir.mkdir(exist_ok=True)

    def capture_screen(self, filename="desktop.png"):
        """Captures the computer screen and saves it as an image for multimodal vision analysis."""
        try:
            from PIL import ImageGrab
            target = self.output_dir / filename
            screenshot = ImageGrab.grab()
            screenshot.save(target)
            return {"success": True, "path": str(target)}
        except ImportError:
            return {"error": "MISSING_DEPENDENCY:Pillow"}
        except Exception as e:
            return {"error": str(e)}

    def install_pillow(self):
        """Autonomously installs Pillow package via pip with user permission."""
        try:
            res = subprocess.run([sys.executable, "-m", "pip", "install", "Pillow"], capture_output=True, text=True, timeout=60)
            if res.returncode == 0:
                return {"success": True, "message": "Pillow installed successfully!"}
            else:
                return {"success": False, "error": res.stderr}
        except Exception as e:
            return {"success": False, "error": str(e)}
