import json
import pathlib
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, simpledialog, ttk

from agent_loop import AgentLoop
from autonomous_agent import AutonomousAgent
from autonomous_learner import AutonomousLearner
from event_bus import EventBus
from memory_manager import MemoryManager
from model_engine import ModelEngine
from screen_tool import ScreenTool
from self_healer import SelfHealer
from tool_system import ToolSystem

ROOT = pathlib.Path(__file__).resolve().parent


def load_config():
    cfg_path = ROOT / "config.json"
    try:
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return {"model": "qwen2.5-coder:3b", "ollama_url": "http://127.0.0.1:11434"}


class SelfCoder:
    """Allows Arora to safely modify and improve its own source code upon user permission."""

    def __init__(self, workspace_path):
        self.workspace = pathlib.Path(workspace_path)

    def self_patch_code(self, filename, new_code):
        target = self.workspace / filename
        if not target.exists():
            return f"Error: File {filename} not found."
        try:
            backup = target.with_suffix(target.suffix + ".bak")
            backup.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
            target.write_text(new_code, encoding="utf-8")

            res = subprocess.run([sys.executable, "-m", "py_compile", str(target)], capture_output=True, text=True)
            if res.returncode == 0:
                return f"Successfully updated and verified {filename}!"
            else:
                target.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
                return f"Compilation failed. Rolled back changes. Error: {res.stderr}"
        except Exception as e:
            return f"Self-patch error: {str(e)}"


class AroraGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Arora AI Coding Agent — Disciplined Autonomous Studio")
        self.root.geometry("1300x850")

        self.bus = EventBus()
        self.bus.subscribe(self.kernel_event_listener)

        self.memory = MemoryManager(db_path=str(ROOT / "memory.db"))
        self.config = load_config()
        self.engine = ModelEngine(self.config)
        self.tools = ToolSystem(workspace_path=str(ROOT))
        self.agent_loop = AgentLoop(self.config, self.memory, self.engine, self.tools)
        self.autonomous_agent = AutonomousAgent(self.engine, self.memory, workspace_path=str(ROOT))
        self.healer = SelfHealer(workspace_path=str(ROOT))
        self.screen = ScreenTool(output_dir=str(ROOT / "screenshots"))
        self.learner = AutonomousLearner(workspace_path=str(ROOT))
        self.coder = SelfCoder(workspace_path=str(ROOT))

        self.setup_ui()
        self.bus.emit("INIT", "GUI_MAIN", "Arora Disciplined Autonomous Studio initialized successfully.")

    def setup_ui(self):
        model_name = self.config.get("model", "qwen2.5-coder:3b")
        self.status_var = tk.StringVar(value=f"Status: Ready | Model: {model_name} | Engine: Ollama")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, font=("Arial", 9))
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Left Frame: Chat & Interaction
        left_frame = ttk.Frame(pane)
        pane.add(left_frame, weight=3)

        chat_label_frame = ttk.LabelFrame(left_frame, text="Conversation with Arora (Understand -> Collect Tools -> Permission -> Execute)")
        chat_label_frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        self.chat_display = scrolledtext.ScrolledText(chat_label_frame, wrap=tk.WORD, font=("Consolas", 11))
        self.chat_display.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.chat_display.config(state=tk.DISABLED)

        input_frame = ttk.Frame(left_frame)
        input_frame.pack(fill=tk.X, padx=2, pady=5)

        self.msg_entry = ttk.Entry(input_frame, font=("Consolas", 11))
        self.msg_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.msg_entry.bind("<Return>", lambda event: self.send_message())

        send_btn = ttk.Button(input_frame, text="Execute Task", command=self.send_message)
        send_btn.pack(side=tk.RIGHT)

        # Right Frame: Tabbed Dashboard
        right_frame = ttk.Frame(pane)
        pane.add(right_frame, weight=2)

        self.notebook = ttk.Notebook(right_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        # Tab 1: Live Activity Logs
        tab_logs = ttk.Frame(self.notebook)
        self.notebook.add(tab_logs, text="Live Logs")

        self.log_display = scrolledtext.ScrolledText(tab_logs, wrap=tk.WORD, font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4")
        self.log_display.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        # Tab 2: Linux Kernel-Style Syslog Trace
        tab_trace = ttk.Frame(self.notebook)
        self.notebook.add(tab_trace, text="Ground-Level Syslog")

        self.trace_display = scrolledtext.ScrolledText(tab_trace, wrap=tk.WORD, font=("Consolas", 9), bg="#090d16", fg="#38bdf8")
        self.trace_display.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        # Tab 3: Memory & Facts Browser
        tab_memory = ttk.Frame(self.notebook)
        self.notebook.add(tab_memory, text="Memory")

        self.memory_display = scrolledtext.ScrolledText(tab_memory, wrap=tk.WORD, font=("Consolas", 9))
        self.memory_display.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        self.refresh_memory_tab()

        # Bottom Action Toolbar
        btn_frame = ttk.Frame(right_frame)
        btn_frame.pack(fill=tk.X, padx=2, pady=5)

        ttk.Button(btn_frame, text="Capture Screen", command=self.action_capture_screen).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_frame, text="Run Tests", command=self.action_run_tests).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_frame, text="Web Research", command=self.action_web_research).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_frame, text="Peer AI Talk", command=self.action_peer_collab).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_frame, text="Refresh Memory", command=self.refresh_memory_tab).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)

        self.append_chat(
            "Arora",
            "Hello! I am Arora.\n"
            "My workflow:\n"
            "1. Understand your intent & clarify if needed\n"
            "2. Collect the required tools & plan the steps\n"
            "3. Ask your permission before any file change or command execution\n"
            "4. Execute, verify, and learn from your feedback.",
        )
        self.bus.emit("STARTUP", "UI_SETUP", "Dashboard mounted successfully.")

    def kernel_event_listener(self, syslog_entry):
        def update():
            try:
                self.trace_display.insert(tk.END, syslog_entry + "\n")
                self.trace_display.see(tk.END)
            except Exception:
                pass

        self.root.after(0, update)

    def append_chat(self, sender, message):
        def update():
            self.chat_display.config(state=tk.NORMAL)
            self.chat_display.insert(tk.END, f"\n{sender}: {message}\n")
            self.chat_display.config(state=tk.DISABLED)
            self.chat_display.see(tk.END)

        self.root.after(0, update)

    def log(self, text):
        def update():
            self.log_display.insert(tk.END, f"\n[LOG] {text}")
            self.log_display.see(tk.END)

        self.root.after(0, update)

    def set_status(self, status_text):
        self.root.after(0, lambda: self.status_var.set(status_text))

    def refresh_memory_tab(self):
        def update():
            self.memory_display.config(state=tk.NORMAL)
            self.memory_display.delete("1.0", tk.END)

            rules = self.memory.get_user_rules(limit=20)
            profile = self.memory.get_all_profile()
            fixes = self.memory.get_recent_verified_fixes(limit=10)
            facts = self.memory.get_facts(min_importance=1)
            tasks = self.memory.get_pending_tasks()

            self.memory_display.insert(tk.END, "=== LEARNED USER RULES (ACTIVE) ===\n")
            for r in rules:
                self.memory_display.insert(tk.END, f"• {r['content']}\n")

            self.memory_display.insert(tk.END, "\n=== USER PROFILE ===\n")
            for k, v in profile.items():
                self.memory_display.insert(tk.END, f"{k}: {v}\n")

            self.memory_display.insert(tk.END, "\n=== VERIFIED FIXES ===\n")
            for fx in fixes:
                self.memory_display.insert(tk.END, f"• {fx['error_signature']} -> {fx['solution']}\n")

            self.memory_display.insert(tk.END, "\n=== PENDING TASKS ===\n")
            for t in tasks:
                self.memory_display.insert(tk.END, f"[{t['id']}] {t['description']}\n")

            self.memory_display.insert(tk.END, "\n=== STORED FACTS & KNOWLEDGE ===\n")
            for f in facts:
                if f["category"] == "user_rule":
                    continue
                self.memory_display.insert(tk.END, f"[{f['category']}] (Importance {f['importance']}): {f['content']}\n\n")

            self.memory_display.config(state=tk.DISABLED)

        self.root.after(0, update)

    def request_clarification_on_ui(self, question):
        """Prompts user for clarification on the Tkinter main thread and blocks worker until answered."""
        done = threading.Event()
        result = {"answer": ""}

        def show_dialog():
            answer = simpledialog.askstring("Arora — Clarify Intent", question, parent=self.root)
            result["answer"] = answer or ""
            done.set()

        self.root.after(0, show_dialog)
        done.wait()
        return result["answer"]

    def request_permission_on_ui(self, req):
        """Prompts user for explicit permission on the Tkinter main thread before mutating/shell actions."""
        done = threading.Event()
        result = {"decision": "no"}

        req_type = req.get("type", "tool")
        tool = req.get("tool", "unknown")
        args = req.get("args", {})
        reason = req.get("reason", "")
        prefix = req.get("prefix")

        if req_type == "plan":
            steps_text = "\n".join(f"  {i + 1}. {s}" for i, s in enumerate(req.get("plan_steps", [])))
            tools_text = ", ".join(args.get("mutating_tools", []))
            preview = (
                f"Intent: {req.get('intent', '')}\n\n"
                f"Execution Plan:\n{steps_text}\n\n"
                f"Tools Needing Permission: {tools_text}\n\n"
                "Choose:\n"
                "• Step-by-Step: Approve plan, prompt on each write/command\n"
                "• Approve Planned Edits: Pre-approve planned file writes for this task"
            )
            title = "Arora — Approve Execution Plan"
            header = "Review Plan & Required Tools"
            once_label = "Step-by-Step"
            always_label = "Approve Planned Edits"
        else:
            preview = json.dumps(args, indent=2, ensure_ascii=False)
            if len(preview) > 800:
                preview = preview[:800] + "\n... [truncated]"
            title = "Arora — Permission Required"
            header = f"Tool: {tool}" + (f"  (Command prefix: '{prefix}')" if prefix else "")
            once_label = "Allow Once"
            always_label = "Always Allow"

        def show_dialog():
            dlg = tk.Toplevel(self.root)
            dlg.title(title)
            dlg.geometry("580x390")
            dlg.transient(self.root)
            dlg.grab_set()

            ttk.Label(dlg, text=header, font=("Arial", 11, "bold")).pack(anchor=tk.W, padx=12, pady=(12, 4))

            if reason:
                ttk.Label(dlg, text=f"Reason: {reason}", wraplength=540).pack(anchor=tk.W, padx=12, pady=4)

            details = scrolledtext.ScrolledText(dlg, height=11, wrap=tk.WORD, font=("Consolas", 9))
            details.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)
            details.insert(tk.END, preview)
            details.config(state=tk.DISABLED)

            btn_row = ttk.Frame(dlg)
            btn_row.pack(fill=tk.X, padx=12, pady=10)

            def choose(val):
                result["decision"] = val
                dlg.destroy()
                done.set()

            ttk.Button(btn_row, text=once_label, command=lambda: choose("yes_once")).pack(side=tk.LEFT, padx=4)
            ttk.Button(btn_row, text=always_label, command=lambda: choose("yes_always")).pack(side=tk.LEFT, padx=4)
            ttk.Button(btn_row, text="Deny", command=lambda: choose("no")).pack(side=tk.RIGHT, padx=4)

            dlg.protocol("WM_DELETE_WINDOW", lambda: choose("no"))

        self.root.after(0, show_dialog)
        done.wait()
        return result["decision"]

    def send_message(self):
        text = self.msg_entry.get().strip()
        if not text:
            return
        self.msg_entry.delete(0, tk.END)
        self.append_chat("You", text)
        self.memory.log_message("user", text)
        self.log(f"User Task: {text}")
        self.bus.emit("USER_INPUT", "UI", f"User goal: '{text}'")

        self.set_status("Status: Phase 1 — Understanding user intent...")
        threading.Thread(target=self.process_agent_task, args=(text,), daemon=True).start()

    def process_agent_task(self, goal):
        try:
            def agent_event_callback(event_type, message):
                self.bus.emit(event_type, "AUTONOMOUS_AGENT", message)
                self.log(f"[{event_type}] {message}")
                phase_labels = {
                    "PHASE_1_UNDERSTAND": "Status: Phase 1 — Understanding intent...",
                    "PHASE_2_COLLECT_TOOLS": "Status: Phase 2 — Tools collected & plan ready",
                    "PHASE_3_PERMISSION": "Status: Phase 3 — Waiting for user permission...",
                    "PHASE_4_EXECUTE": "Status: Phase 4 — Executing task...",
                    "PHASE_5_VERIFY": "Status: Phase 5 — Verifying outcome...",
                }
                if event_type in phase_labels:
                    self.set_status(phase_labels[event_type])

            reply = self.autonomous_agent.execute_task(
                goal,
                event_callback=agent_event_callback,
                permission_callback=self.request_permission_on_ui,
                clarification_callback=self.request_clarification_on_ui,
            )

            self.append_chat("Arora", reply)
            self.memory.log_message("assistant", reply)
            self.refresh_memory_tab()
            self.set_status("Status: Ready")
            self.log("Task executed. Triggering validation check...")

            def prompt_validation():
                incomplete = any(
                    reply.startswith(prefix)
                    for prefix in (
                        "Task reached maximum reasoning steps",
                        "Task cancelled",
                        "[Model Engine Error]",
                        "Error:",
                    )
                )
                if incomplete:
                    wants_feedback = messagebox.askyesno(
                        "Task Did Not Complete",
                        f"Arora did not finish cleanly for goal:\n'{goal}'\n\n"
                        "Would you like to provide correction feedback so Arora can learn and retry?",
                    )
                    is_complete = False
                    if not wants_feedback:
                        return
                else:
                    is_complete = messagebox.askyesno(
                        "Autonomous Task Validation",
                        f"Arora completed goal:\n'{goal}'\n\nIs the work fully complete and satisfactory?",
                    )
                if is_complete:
                    base_goal = goal.split(" (Correction instruction")[0].strip()
                    self.autonomous_agent.improver.mark_correction_verified(base_goal, reply)
                    self.refresh_memory_tab()
                    self.append_chat("Arora", "Thank you! I have recorded and verified this in my permanent memory.")
                    self.log("User validated task as SUCCESSFUL. Memory updated & verified.")
                else:
                    feedback = simpledialog.askstring(
                        "Recursive Self-Correction & Feedback",
                        "The work was not fully satisfactory. Please provide correction instructions:",
                    )
                    if feedback:
                        base_goal = goal.split(" (Correction instruction")[0].strip()
                        learned_rule = self.autonomous_agent.improver.learn_from_user_feedback(
                            original_goal=base_goal,
                            previous_reply=reply,
                            feedback=feedback,
                        )
                        self.refresh_memory_tab()
                        self.log(f"Received user feedback: {feedback} | Saved rule: {learned_rule}")
                        self.append_chat(
                            "Arora",
                            f"Learned permanent rule: '{learned_rule}'. Retrying with your correction...",
                        )

                        corrected_goal = f"{base_goal} (Correction instruction from user: {feedback})"
                        self.msg_entry.delete(0, tk.END)
                        self.msg_entry.insert(0, corrected_goal)
                        self.send_message()

            self.root.after(0, prompt_validation)

        except Exception as e:
            err_msg = f"Error: {str(e)}"
            self.bus.emit("AGENT_ERROR", "AUTONOMOUS_AGENT", err_msg)
            self.append_chat("Arora", err_msg)
            self.log(err_msg)
            self.set_status("Status: Error")

    def action_capture_screen(self):
        self.log("Capturing desktop screen...")
        res = self.screen.capture_screen()
        if res.get("success"):
            self.log(f"Screenshot saved to: {res['path']}")
            messagebox.showinfo("Vision", f"Screenshot saved successfully at:\n{res['path']}")
        else:
            messagebox.showerror("Vision Error", res.get("error", "Unknown error"))

    def action_run_tests(self):
        self.log("Running unit tests...")
        res = self.healer.run_tests_and_diagnose(
            test_command=(
                f"{sys.executable} -m unittest "
                "test_memory.py test_tools.py test_agent.py test_complex_engine.py test_learning.py test_autonomous_workflow.py"
            )
        )
        if res["success"]:
            self.log("All tests passed successfully!")
            messagebox.showinfo("Tests Passed", "All unit tests passed successfully!")
        else:
            self.log(f"Tests failed:\n{res['output']}")
            messagebox.showwarning("Test Failures", "Tests failed. Check live activity log.")

    def action_web_research(self):
        query = self.msg_entry.get().strip()
        if not query:
            messagebox.showwarning("Input Required", "Please type a query in the chat box first.")
            return
        self.log(f"Web research: {query}")
        threading.Thread(target=lambda: self.process_agent_task(f"search and learn about {query}"), daemon=True).start()

    def action_peer_collab(self):
        """Two-way Peer AI bridge dialog: draft a prompt for Antigravity or ingest Antigravity's reply."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Arora <-> Peer AI Collaboration (Antigravity)")
        dlg.geometry("660x500")
        dlg.transient(self.root)

        ttk.Label(
            dlg,
            text="Topic / Goal to ask Peer AI (or leave default for self-growth check-in):",
            font=("Arial", 10, "bold"),
        ).pack(anchor=tk.W, padx=12, pady=(10, 4))

        goal_entry = ttk.Entry(dlg, font=("Consolas", 10))
        goal_entry.pack(fill=tk.X, padx=12, pady=(0, 8))
        goal_entry.insert(
            0,
            "Review my environment/capabilities and suggest a sustainable improvement or RULE:/NEXT_ACTION:",
        )

        ttk.Label(dlg, text="Generated Prompt (saved to peer_prompt.md) OR Paste Peer Reply below:", font=("Arial", 10)).pack(
            anchor=tk.W, padx=12, pady=(2, 4)
        )
        text_box = scrolledtext.ScrolledText(dlg, height=16, wrap=tk.WORD, font=("Consolas", 9))
        text_box.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        status_lbl = ttk.Label(dlg, text="Tip: Use 'Draft Prompt for Peer' -> paste into Antigravity -> paste reply back & click 'Ingest Reply'.", wraplength=620)
        status_lbl.pack(anchor=tk.W, padx=12, pady=(2, 6))

        def on_draft():
            topic = goal_entry.get().strip() or "Self-improvement check-in"
            res = self.autonomous_agent.peer.compose_peer_prompt(
                goal=topic,
                peer_name="Antigravity",
                copy_to_clipboard=True,
            )
            if res.get("success"):
                text_box.delete("1.0", tk.END)
                text_box.insert(tk.END, res["prompt"])
                self.append_chat("Arora (to Peer AI)", res["prompt"])
                self.log(f"Saved peer prompt to {res['prompt_file']} ({res['clipboard_status']})")
                status_lbl.config(text=f"Saved to {res['prompt_file']} | {res['clipboard_status']}")
            else:
                messagebox.showerror("Peer Prompt Error", res.get("error", "Unknown error"))

        def on_ingest(run_actions=False):
            reply_txt = text_box.get("1.0", tk.END).strip()
            if not reply_txt:
                messagebox.showwarning("Reply Required", "Paste the peer AI's reply in the text box first.")
                return
            res = self.autonomous_agent.peer.ingest_peer_reply(reply_txt, peer_name="Antigravity", learn_rules=True)
            if not res.get("success"):
                messagebox.showerror("Ingest Error", res.get("error", "Unknown error"))
                return
            self.refresh_memory_tab()
            learned = res.get("learned_rules", [])
            actions = res.get("suggested_actions", [])
            summary = f"Recorded peer reply! Learned {len(learned)} rule(s), {len(actions)} next action(s)."
            self.append_chat("Arora", summary)
            self.log(summary)
            status_lbl.config(text=summary)
            if run_actions and actions:
                dlg.destroy()
                action_goal = (
                    "Apply these improvements suggested by Antigravity (with permission) and verify them:\n"
                    + "\n".join(f"- {a}" for a in actions)
                )
                self.append_chat("You", action_goal)
                threading.Thread(target=self.process_agent_task, args=(action_goal,), daemon=True).start()

        btn_row = ttk.Frame(dlg)
        btn_row.pack(fill=tk.X, padx=12, pady=10)
        ttk.Button(btn_row, text="Draft Prompt for Peer", command=on_draft).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_row, text="Ingest Peer Reply", command=lambda: on_ingest(False)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_row, text="Ingest & Execute Actions", command=lambda: on_ingest(True)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn_row, text="Close", command=dlg.destroy).pack(side=tk.RIGHT, padx=4)

    def action_view_tasks(self):
        tasks = self.memory.get_pending_tasks()
        messagebox.showinfo("Task History", f"Pending tasks count: {len(tasks)}")


if __name__ == "__main__":
    root = tk.Tk()
    app = AroraGUI(root)
    root.mainloop()
