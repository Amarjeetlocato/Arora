import datetime
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys


class PeerBridge:
    """Enables sustainable two-way AI-to-AI collaboration across CLI, GUI, file-bridge, or callback environments."""

    def __init__(self, workspace_path, memory_manager=None, model_engine=None, tool_system=None):
        self.workspace = pathlib.Path(workspace_path).resolve()
        self.memory = memory_manager
        self.engine = model_engine
        self.tools = tool_system
        self.prompt_file = self.workspace / "peer_prompt.md"
        self.dialogue_file = self.workspace / "peer_dialogue.jsonl"

    def build_environment_snapshot(self):
        """Captures portable runtime, model, workspace, and memory state for any peer AI."""
        cfg_path = self.workspace / "config.json"
        model_name = "unknown"
        if cfg_path.exists():
            try:
                model_name = json.loads(cfg_path.read_text(encoding="utf-8")).get("model", "unknown")
            except Exception:
                pass

        project_info = self.tools.analyze_project() if self.tools else {}
        files_preview = self.tools.list_files(max_depth=1).get("files", [])[:25] if self.tools else []
        tools_dir = self.workspace / "tools"
        dynamic_tools = (
            [p.name for p in sorted(tools_dir.glob("*.py")) if not p.name.startswith("_")]
            if tools_dir.exists()
            else []
        )

        rules_count = 0
        fixes_count = 0
        if self.memory:
            try:
                rules_count = len(self.memory.get_user_rules(limit=50))
                fixes_count = len(self.memory.get_recent_verified_fixes(limit=20))
            except Exception:
                pass

        return {
            "os": f"{platform.system()} {platform.release()}",
            "python": sys.version.split()[0],
            "model": model_name,
            "workspace": str(self.workspace),
            "languages": project_info.get("languages", []),
            "frameworks": project_info.get("frameworks", []),
            "files_preview": files_preview,
            "dynamic_tools": dynamic_tools,
            "learned_rules_count": rules_count,
            "verified_fixes_count": fixes_count,
        }

    @staticmethod
    def copy_to_clipboard(text):
        """Copies text to OS clipboard when a desktop clipboard utility exists; fails safely on headless hosts."""
        payload = str(text or "")
        if not payload:
            return False, "Empty text"
        try:
            if os.name == "nt":
                subprocess.run(["clip"], input=payload, text=True, check=True, timeout=5)
                return True, "Copied to Windows clipboard"
            if sys.platform == "darwin" and shutil.which("pbcopy"):
                subprocess.run(["pbcopy"], input=payload, text=True, check=True, timeout=5)
                return True, "Copied to macOS clipboard"
            for cmd in (["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
                if shutil.which(cmd[0]):
                    subprocess.run(cmd, input=payload, text=True, check=True, timeout=5)
                    return True, f"Copied via {cmd[0]}"
            return False, "No desktop clipboard command available in this environment"
        except Exception as exc:
            return False, f"Clipboard unavailable: {exc}"

    def _append_dialogue(self, entry):
        entry = dict(entry)
        entry.setdefault("timestamp", datetime.datetime.now(datetime.timezone.utc).isoformat())
        with self.dialogue_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def read_peer_dialogue(self, limit=20):
        """Returns recent dialogue turns from peer_dialogue.jsonl."""
        if not self.dialogue_file.exists():
            return {"turns": [], "total": 0}
        turns = []
        for line in self.dialogue_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                turns.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        lim = max(1, int(limit or 20))
        return {"turns": turns[-lim:], "total": len(turns)}

    def compose_peer_prompt(
        self,
        goal,
        context="",
        blockers="",
        ask="",
        peer_name="Antigravity",
        copy_to_clipboard=False,
    ):
        """Composes a structured collaboration prompt for a peer AI and saves it to peer_prompt.md + peer_dialogue.jsonl."""
        goal_str = str(goal or "").strip()
        if not goal_str:
            return {"success": False, "error": "goal cannot be empty."}

        snap = self.build_environment_snapshot()
        peer = str(peer_name or "Antigravity").strip()

        prompt_lines = [
            f"# Peer AI Collaboration Prompt from Arora -> {peer}",
            "",
            "## 1. Environment & Capabilities",
            f"- OS: {snap['os']} | Python: {snap['python']} | Local Model: {snap['model']}",
            f"- Workspace: `{snap['workspace']}`",
            f"- Languages: {', '.join(snap['languages']) or 'None detected'}",
            f"- Frameworks: {', '.join(snap['frameworks']) or 'None detected'}",
            f"- Synthesized Dynamic Tools: {', '.join(snap['dynamic_tools']) or 'None yet'}",
            f"- Persistent Memory: {snap['learned_rules_count']} active rule(s), {snap['verified_fixes_count']} verified fix(es)",
            "",
            "## 2. Goal",
            goal_str,
        ]
        if context:
            prompt_lines.extend(["", "## 3. Observed Context", str(context).strip()])
        if blockers:
            prompt_lines.extend(["", "## 4. Current Blockers / Gaps", str(blockers).strip()])
        prompt_lines.extend(
            [
                "",
                "## 5. Specific Ask for Collaboration",
                str(ask).strip()
                if ask
                else (
                    "Please review my current capabilities and blockers, propose concrete improvements or "
                    "reusable rules (`RULE: ...`), and share any hard edge cases I should handle across environments."
                ),
            ]
        )

        prompt_text = "\n".join(prompt_lines) + "\n"
        self.prompt_file.write_text(prompt_text, encoding="utf-8")
        self._append_dialogue(
            {
                "role": "arora",
                "to": peer,
                "goal": goal_str,
                "prompt": prompt_text,
                "environment": snap,
            }
        )

        clip_ok, clip_msg = (False, "Not requested")
        if copy_to_clipboard:
            clip_ok, clip_msg = self.copy_to_clipboard(prompt_text)

        return {
            "success": True,
            "peer": peer,
            "prompt_file": str(self.prompt_file.relative_to(self.workspace)),
            "dialogue_file": str(self.dialogue_file.relative_to(self.workspace)),
            "copied_to_clipboard": clip_ok,
            "clipboard_status": clip_msg,
            "prompt": prompt_text,
        }

    def ingest_peer_reply(self, reply_text, peer_name="Antigravity", learn_rules=True):
        """Records a peer AI's reply, extracts durable rules/insights into memory, and returns actionable guidance."""
        reply = str(reply_text or "").strip()
        if not reply:
            return {"success": False, "error": "reply_text cannot be empty."}
        peer = str(peer_name or "Antigravity").strip()

        self._append_dialogue(
            {
                "role": "peer",
                "from": peer,
                "content": reply,
            }
        )

        learned_rules = []
        suggested_actions = []
        if self.memory and learn_rules:
            for line in reply.splitlines():
                m_rule = re.match(r"^\s*(?:[-*]\s*)?RULE:\s*(.+)$", line, re.IGNORECASE)
                if m_rule:
                    rule_text = m_rule.group(1).strip()
                    if rule_text:
                        self.memory.add_or_update_rule(rule_text, importance=5)
                        learned_rules.append(rule_text)
                m_act = re.match(r"^\s*(?:[-*]\s*)?NEXT_ACTION:\s*(.+)$", line, re.IGNORECASE)
                if m_act:
                    act_text = m_act.group(1).strip()
                    if act_text:
                        suggested_actions.append(act_text)

            self.memory.add_fact(
                "peer_advice",
                f"From {peer}: {reply[:500]}",
                importance=4,
            )

        return {
            "success": True,
            "peer": peer,
            "dialogue_file": str(self.dialogue_file.relative_to(self.workspace)),
            "learned_rules": learned_rules,
            "suggested_actions": suggested_actions,
            "reply_preview": reply[:500],
        }

    def run_peer_dialogue(
        self,
        agent,
        initial_goal,
        peer_responder,
        peer_name="Antigravity",
        max_rounds=2,
        permission_callback=None,
        event_callback=None,
    ):
        """Runs an automated multi-round AI-to-AI growth session between Arora and a peer AI responder."""
        transcript = []
        current_prompt_goal = initial_goal

        for round_idx in range(1, max(1, int(max_rounds)) + 1):
            arora_task = (
                f"Peer Collaboration Round {round_idx}: Use `compose_peer_prompt` to write a concise, technical prompt "
                f"addressed to {peer_name} about: {current_prompt_goal}. Inspect the workspace first if needed."
            )
            arora_summary = agent.execute_task(
                arora_task,
                event_callback=event_callback,
                permission_callback=permission_callback,
            )
            prompt_text = (
                self.prompt_file.read_text(encoding="utf-8", errors="ignore")
                if self.prompt_file.exists()
                else arora_summary
            )
            transcript.append({"round": round_idx, "speaker": "Arora", "text": prompt_text})

            peer_reply = str(peer_responder(prompt_text) or "").strip()
            transcript.append({"round": round_idx, "speaker": peer_name, "text": peer_reply})
            if not peer_reply:
                break

            ingest_res = self.ingest_peer_reply(peer_reply, peer_name=peer_name, learn_rules=True)
            next_actions = ingest_res.get("suggested_actions") or []
            if next_actions:
                followup_goal = (
                    f"{peer_name} replied with advice and requested action:\n"
                    + "\n".join(f"- {a}" for a in next_actions)
                    + "\nApply this improvement or build/verify the needed tool now (with permission), and report the result."
                )
                arora_followup = agent.execute_task(
                    followup_goal,
                    event_callback=event_callback,
                    permission_callback=permission_callback,
                )
                transcript.append({"round": round_idx, "speaker": "Arora_Action", "text": arora_followup})
                current_prompt_goal = (
                    f"Follow-up after completing action ({arora_followup[:220]}). "
                    "Ask for verification feedback or the next sustainability improvement."
                )
            else:
                current_prompt_goal = f"Follow-up on {peer_name}'s feedback: {peer_reply[:250]}"

        return {
            "rounds": len([t for t in transcript if t["speaker"] == "Arora"]),
            "transcript": transcript,
            "dialogue_file": str(self.dialogue_file),
        }
