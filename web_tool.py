import urllib.request
import urllib.error
from html.parser import HTMLParser

class HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text_chunks = []

    def handle_data(self, data):
        text = data.strip()
        if text:
            self.text_chunks.append(text)

    def get_text(self):
        return " ".join(self.text_chunks)

class WebTool:
    def fetch_web_page(self, url):
        """Fetches a web page or documentation URL and extracts its text content without external dependencies."""
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                html = response.read().decode('utf-8', errors='ignore')
                extractor = HTMLTextExtractor()
                extractor.feed(html)
                text = extractor.get_text()
                if len(text) > 15000:
                    text = text[:15000] + "\n...[Truncated]..."
                return {"success": True, "url": url, "content": text}
        except Exception as e:
            return {"success": False, "error": str(e)}
