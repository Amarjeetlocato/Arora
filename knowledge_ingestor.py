from web_tool import WebTool
from memory_manager import MemoryManager

class KnowledgeIngestor:
    def __init__(self, memory_manager):
        self.memory = memory_manager
        self.web = WebTool()

    def ingest_url(self, url, category="web_documentation"):
        """Fetches a URL, extracts its text, and stores key knowledge into Arora's permanent SQLite memory."""
        res = self.web.fetch_web_page(url)
        if not res["success"]:
            return {"success": False, "error": res["error"]}

        content = res["content"]
        # Summarize or take first 3000 chars as learned fact
        summary = content[:3000]
        self.memory.add_fact(category, f"Source URL: {url}\nSummary: {summary}", importance=3)
        return {"success": True, "url": url, "bytes_ingested": len(content)}
