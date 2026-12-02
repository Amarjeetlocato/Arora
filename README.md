# Arora Agent Starter

A small local chat agent connected to Ollama. This starter is deliberately simple: it uses Python standard library only and stores conversation history locally.

## Requirements
- Windows 10/11 (or other OS with Python)
- Python 3.10+
- Ollama installed and running
- Model downloaded (example: `ollama run qwen2.5-coder:3b`)

## Run
1. Open CMD in this folder.
2. Run `python arora.py`
3. Chat; type `/exit` to quit or `/clear` to clear conversation history.

Edit `config.json` to change the model name or Ollama URL. Conversation is saved to `memory.json`.

**Note:** This starter does not clone ChatGPT/Gemini, train model weights, execute shell commands, or edit project files automatically.
