#!/usr/bin/env python3
"""Arora local assistant - Upgraded with SQLite Memory (Phase 1), Persona (Phase 2), and Model Engine (Phase 7)."""
import json
import pathlib
import sys
from autonomous_agent import AutonomousAgent
from memory_manager import MemoryManager
from model_engine import ModelEngine

ROOT = pathlib.Path(__file__).resolve().parent
CFG_PATH = ROOT / 'config.json'
PERSONA_PATH = ROOT / 'persona.md'

def load_config():
    try:
        return json.loads(CFG_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {"model": "qwen2.5-coder:3b", "ollama_url": "http://127.0.0.1:11434", "max_history_messages": 24}

def load_persona():
    try:
        return PERSONA_PATH.read_text(encoding='utf-8')
    except Exception:
        return "You are Arora, a helpful local AI coding assistant."

def build_system_prompt(persona, memory):
    prompt = persona + "\n\n### Runtime Context & Memory:\n"

    # Add facts
    facts = memory.get_facts(min_importance=2)
    if facts:
        prompt += "- Key Facts & Preferences:\n"
        for f in facts[:10]:
            prompt += f"  * [{f['category']}] {f['content']}\n"

    # Add pending tasks
    tasks = memory.get_pending_tasks()
    if tasks:
        prompt += "- Pending Tasks:\n"
        for t in tasks:
            prompt += f"  * [ID: {t['id']}] {t['description']}\n"

    return prompt

def cli_permission_prompt(req):
    if req.get("type") == "plan":
        print("\n=== Execution Plan Approval ===")
        print(f"Intent: {req.get('intent')}")
        for idx, step in enumerate(req.get("plan_steps", []), start=1):
            print(f"  {idx}. {step}")
        print(f"Planned Tools: {', '.join(req.get('args', {}).get('mutating_tools', []))}")
        ans = input("Approve plan? [y=step-by-step / a=approve planned edits / n=cancel]: ").strip().lower()
    else:
        print("\n--- Permission Required ---")
        print(f"Tool: {req.get('tool')}")
        if req.get("prefix"):
            print(f"Command Prefix: {req.get('prefix')}")
        if req.get("reason"):
            print(f"Reason: {req.get('reason')}")
        print(f"Args: {json.dumps(req.get('args', {}), ensure_ascii=False)}")
        ans = input("Allow? [y=once / a=always / n=deny]: ").strip().lower()

    if ans == "a":
        return "yes_always"
    if ans in ("y", "yes"):
        return "yes_once"
    return "no"

def cli_clarification_prompt(question):
    print(f"\n[Arora needs clarification]: {question}")
    return input("Your answer: ").strip()

def main():
    cfg = load_config()
    persona = load_persona()
    memory = MemoryManager(db_path=str(ROOT / "memory.db"))
    engine = ModelEngine(cfg)
    agent = AutonomousAgent(engine, memory, workspace_path=str(ROOT))

    print("==================================================")
    print(" Arora AI Coding Agent is ready (Powered by Ollama)")
    print(" Commands: /agent <goal>, /peer <goal>, /peer-reply <text>, /exit, /clear, /tasks, /facts, /profile")
    print("==================================================")

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break

        if not user_input:
            continue
        if user_input == "/exit":
            print("Bye!")
            break
        if user_input.startswith("/peer "):
            topic = user_input[len("/peer "):].strip()
            res = agent.peer.compose_peer_prompt(goal=topic, peer_name="Antigravity", copy_to_clipboard=True)
            print(f"\n[Saved {res.get('prompt_file')} | {res.get('clipboard_status')}]\n{res.get('prompt', '')}")
            continue
        if user_input.startswith("/peer-reply "):
            reply_txt = user_input[len("/peer-reply "):].strip()
            res = agent.peer.ingest_peer_reply(reply_txt, peer_name="Antigravity", learn_rules=True)
            print(f"\n[Peer reply ingested: {len(res.get('learned_rules', []))} rule(s), {len(res.get('suggested_actions', []))} action(s)]")
            continue
        if user_input.startswith("/agent "):
            goal = user_input[len("/agent "):].strip()
            if not goal:
                print("Usage: /agent <your goal>")
                continue
            memory.log_message("user", user_input)
            reply = agent.execute_task(
                goal,
                event_callback=lambda et, msg: print(f"[{et}] {msg}"),
                permission_callback=cli_permission_prompt,
                clarification_callback=cli_clarification_prompt,
            )
            print(f"\nArora: {reply}")
            memory.log_message("assistant", reply)
            continue
        if user_input == "/clear":
            # Clear conversation table
            conn = memory.get_connection()
            conn.execute("DELETE FROM conversations")
            conn.commit()
            print("Conversation memory cleared.")
            continue
        if user_input == "/tasks":
            tasks = memory.get_pending_tasks()
            print("\n--- Pending Tasks ---")
            if not tasks:
                print("No pending tasks.")
            for t in tasks:
                print(f"[{t['id']}] {t['description']} (Created: {t['created_at']})")
            continue
        if user_input == "/facts":
            facts = memory.get_facts(min_importance=1)
            print("\n--- Stored Facts ---")
            if not facts:
                print("No facts recorded.")
            for f in facts:
                print(f"[{f['category']}] {f['content']} (Importance: {f['importance']})")
            continue
        if user_input == "/profile":
            conn = memory.get_connection()
            rows = conn.execute("SELECT key, value FROM user_profile").fetchall()
            print("\n--- User Profile ---")
            if not rows:
                print("No profile settings found.")
            for r in rows:
                print(f"{r['key']}: {r['value']}")
            continue

        # Log user message
        memory.log_message("user", user_input)

        # Build messages context
        system_content = build_system_prompt(persona, memory)
        messages = [{"role": "system", "content": system_content}]

        # Append recent history from DB
        recent = memory.get_recent_conversations(limit=cfg.get("max_history_messages", 24))
        messages.extend(recent)

        try:
            reply = engine.generate_chat_response(messages)
        except Exception as e:
            print("\nError communicating with model engine:", e)
            print("Ensure Ollama is running (`ollama serve`) and the model is downloaded.")
            continue

        print(f"\nArora: {reply}")
        memory.log_message("assistant", reply)

    memory.close()

if __name__ == "__main__":
    main()
