import json
import urllib.request
import urllib.error
import base64
import pathlib

class ModelEngine:
    def __init__(self, config):
        self.config = config
        self.model = config.get("model", "qwen2.5-coder:3b")
        self.ollama_url = config.get("ollama_url", "http://127.0.0.1:11434")
        self.timeout = config.get("timeout", 180)
        self.temperature = config.get("temperature", 0.4)
        self.num_ctx = config.get("num_ctx", 4096)
        self.num_predict = config.get("num_predict", 1024)

    def generate_chat_response(self, messages, image_paths=None):
        """Generates a response from Ollama with a robust timeout for model loading."""
        formatted_messages = list(messages)

        if image_paths:
            base64_images = []
            for img_path in image_paths:
                p = pathlib.Path(img_path)
                if p.exists():
                    img_bytes = p.read_bytes()
                    encoded = base64.b64encode(img_bytes).decode('utf-8')
                    base64_images.append(encoded)

            if base64_images and formatted_messages:
                for m in reversed(formatted_messages):
                    if m["role"] == "user":
                        m["images"] = base64_images
                        break

        payload = {
            "model": self.model,
            "messages": formatted_messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            }
        }
        req = urllib.request.Request(
            f"{self.ollama_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8", errors="ignore"))
                return result.get("message", {}).get("content", "")
        except urllib.error.URLError as e:
            return f"[Ollama Connection Error]: Could not connect to Ollama at {self.ollama_url}. Make sure Ollama is running. Details: {e.reason}"
        except Exception as e:
            return f"[Model Engine Error]: {str(e)}"
