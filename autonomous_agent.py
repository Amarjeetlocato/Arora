import importlib.util
import inspect
import json
import pathlib
import re
import shutil
import subprocess
import sys

from advanced_planner import AdvancedPlanner
from autonomous_learner import AutonomousLearner
from code_inspector import CodeInspector
from knowledge_ingestor import KnowledgeIngestor
from peer_bridge import PeerBridge
from screen_tool import ScreenTool
from self_healer import SelfHealer
from self_improver import SelfImprover
from skill_manager import SkillManager
from tool_system import ToolSystem
from web_tool import WebTool


class AutonomousAgent:
    READ_ONLY_TOOLS = {
        "list_files",
        "read_file",
        "search_files",
        "grep_text",
        "get_git_status",
        "get_git_diff",
        "analyze_project",
        "inspect_python",
        "web_search",
        "fetch_url",
        "capture_screen",
        "read_peer_dialogue",
    }

    MUTATING_TOOLS = {
        "create_file",
        "patch_file",
        "edit_file",
        "delete_file",
        "launch_app",
        "run_command",
        "run_tests",
        "ingest_url",
        "synthesize_tool",
        "compose_peer_prompt",
        "ingest_peer_reply",
    }

    TOOL_DESCRIPTIONS = {
        "list_files": "list_files(subpath: string = '', max_depth: int = 2) -> List workspace files/folders (ignores build/cache dirs).",
        "read_file": "read_file(filepath: string, start_line: int = 1, end_line: int = None) -> Read file lines inside workspace (REQUIRED before editing).",
        "search_files": "search_files(query: string) -> Search files by filename.",
        "grep_text": "grep_text(pattern: string, subpath: string = '', file_ext: string = '', max_matches: int = 30) -> Search text/regex inside workspace files.",
        "analyze_project": "analyze_project() -> Detect languages, frameworks, and config files.",
        "inspect_python": "inspect_python(filepath: string) -> Inspect classes, functions, and imports in a Python file.",
        "get_git_status": "get_git_status() -> Show git working tree status.",
        "get_git_diff": "get_git_diff() -> Show git diff.",
        "run_tests": "run_tests(test_command: string = 'auto') -> [PERMISSION REQUIRED] Auto-detect or run unit tests and return diagnostics.",
        "web_search": "web_search(query: string) -> Search the web via DuckDuckGo.",
        "fetch_url": "fetch_url(url: string) -> Fetch and extract text from a web page.",
        "ingest_url": "ingest_url(url: string, category: string = 'web_documentation') -> [PERMISSION REQUIRED] Save web page summary to memory.",
        "capture_screen": "capture_screen(filename: string = 'desktop.png') -> Capture desktop screenshot.",
        "create_file": "create_file(filepath: string, content: string) -> [PERMISSION REQUIRED] Create a new file and write exact content.",
        "patch_file": "patch_file(filepath: string, old_text: string, new_text: string) -> [PERMISSION REQUIRED] Surgically replace exact text in a file (requires read_file first).",
        "edit_file": "edit_file(filepath: string, content: string) -> [PERMISSION REQUIRED] Replace full file content (requires read_file first; auto-backed up).",
        "delete_file": "delete_file(filepath: string) -> [PERMISSION REQUIRED] Delete a file.",
        "launch_app": "launch_app(app_name: string, target: string = '') -> [PERMISSION REQUIRED] Launch any installed desktop app (e.g. 'chrome', 'msedge', 'notepad', 'code') optionally with an existing workspace file path or 'https://...' URL. Accepts ONLY app_name and target (never pass target_type or Python code).",
        "run_command": "run_command(command: string) -> [PERMISSION REQUIRED] Run a shell command in workspace.",
        "synthesize_tool": "synthesize_tool(tool_filename: string, python_code: string) -> [PERMISSION REQUIRED] Write, compile, and hot-load a new Python tool into tools/.",
        "compose_peer_prompt": "compose_peer_prompt(goal: string, context: string = '', blockers: string = '', ask: string = '', peer_name: string = 'Antigravity', copy_to_clipboard: bool = false) -> [PERMISSION REQUIRED] Compose & save a structured prompt for a peer AI (e.g. Antigravity) into peer_prompt.md and peer_dialogue.jsonl.",
        "ingest_peer_reply": "ingest_peer_reply(reply_text: string, peer_name: string = 'Antigravity', learn_rules: bool = true) -> [PERMISSION REQUIRED] Record a peer AI reply into peer_dialogue.jsonl and save any RULE:/NEXT_ACTION: guidance to memory.",
        "read_peer_dialogue": "read_peer_dialogue(limit: int = 20) -> Read recent two-way collaboration history with peer AIs from peer_dialogue.jsonl.",
    }

    def __init__(self, model_engine, memory_manager, workspace_path):
        self.engine = model_engine
        self.memory = memory_manager
        self.workspace_path = str(pathlib.Path(workspace_path).resolve())

        self.READ_ONLY_TOOLS = set(self.__class__.READ_ONLY_TOOLS)
        self.MUTATING_TOOLS = set(self.__class__.MUTATING_TOOLS)
        self.TOOL_DESCRIPTIONS = dict(self.__class__.TOOL_DESCRIPTIONS)
        self._dynamic_tools = set()

        self.tools = ToolSystem(workspace_path=self.workspace_path)
        self.learner = AutonomousLearner(workspace_path=self.workspace_path)
        self.skills = SkillManager()
        self.inspector = CodeInspector(workspace_path=self.workspace_path)
        self.healer = SelfHealer(workspace_path=self.workspace_path)
        self.improver = SelfImprover(self.memory, model_engine=self.engine)
        self.web = WebTool()
        self.ingestor = KnowledgeIngestor(self.memory)
        self.screen = ScreenTool(output_dir=str(pathlib.Path(self.workspace_path) / "screenshots"))
        self.planner = AdvancedPlanner(state_file=str(pathlib.Path(self.workspace_path) / "task_state.json"))
        self.peer = PeerBridge(
            workspace_path=self.workspace_path,
            memory_manager=self.memory,
            model_engine=self.engine,
            tool_system=self.tools,
        )

        self.registry = {
            "list_files": self.tools.list_files,
            "read_file": self.tools.read_file,
            "create_file": self.tools.create_file,
            "patch_file": self._safe_patch_file,
            "edit_file": self._safe_edit_file,
            "delete_file": self.tools.delete_file,
            "launch_app": self.tools.launch_app,
            "run_command": self.tools.run_command,
            "search_files": self.tools.search_files,
            "grep_text": self.tools.grep_text,
            "get_git_status": self.tools.get_git_status,
            "get_git_diff": self.tools.get_git_diff,
            "analyze_project": self.tools.analyze_project,
            "inspect_python": self.inspector.inspect_python_file,
            "run_tests": self.healer.run_tests_and_diagnose,
            "web_search": self.learner.search_web_for_solution,
            "fetch_url": self.web.fetch_web_page,
            "ingest_url": self.ingestor.ingest_url,
            "capture_screen": self.screen.capture_screen,
            "synthesize_tool": self.learner.synthesize_new_tool,
            "compose_peer_prompt": self.peer.compose_peer_prompt,
            "ingest_peer_reply": self.peer.ingest_peer_reply,
            "read_peer_dialogue": self.peer.read_peer_dialogue,
        }
        self._load_saved_tools()

    def _wrap_dynamic_tool(self, fn):
        """Resolves path-like parameters safely inside workspace_path for synthesized tools."""
        sig = inspect.signature(fn)
        path_params = {
            "filepath", "file_path", "path", "target", "filename",
            "folder", "folder_path", "directory", "dir_path", "output_path", "output_file",
        }

        def _wrapped(*args, **kwargs):
            bound = sig.bind_partial(*args, **kwargs)
            for pname, val in list(bound.arguments.items()):
                if pname.lower() in path_params and isinstance(val, str) and val.strip():
                    resolved, err = self.tools._resolve_safe_path(val)
                    if err:
                        return {"error": err}
                    bound.arguments[pname] = str(resolved)
            return fn(*bound.args, **bound.kwargs)

        return _wrapped

    def _register_tools_from_file(self, filepath, event_callback=None):
        """Dynamically imports public functions from a synthesized Python tool file into self.registry."""
        target, err = self.tools._resolve_safe_path(filepath)
        if err or not target or not target.exists() or target.suffix != ".py":
            return []

        mod_name = f"arora_dyn_{target.stem}_{abs(hash(str(target)))}"
        spec = importlib.util.spec_from_file_location(mod_name, str(target))
        if not spec or not spec.loader:
            return []
        self._last_hot_load_error = None
        try:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:
            self._last_hot_load_error = f"{type(exc).__name__}: {exc}"
            self._emit(event_callback, "TOOL_LOAD_ERROR", f"Failed to hot-load {filepath}: {self._last_hot_load_error}")
            return []

        registered = []
        for name, obj in inspect.getmembers(module, inspect.isfunction):
            if name.startswith("_") or obj.__module__ != module.__name__:
                continue
            if name in self.__class__.TOOL_DESCRIPTIONS:
                continue
            sig = str(inspect.signature(obj))
            doc = (inspect.getdoc(obj) or "Custom synthesized tool.").splitlines()[0].strip()
            is_read_only = bool(getattr(obj, "_read_only", False))
            self.registry[name] = self._wrap_dynamic_tool(obj)
            self._dynamic_tools.add(name)
            if is_read_only:
                self.READ_ONLY_TOOLS.add(name)
                self.MUTATING_TOOLS.discard(name)
                self.TOOL_DESCRIPTIONS[name] = f"{name}{sig} -> {doc}"
            else:
                self.MUTATING_TOOLS.add(name)
                self.TOOL_DESCRIPTIONS[name] = f"{name}{sig} -> [PERMISSION REQUIRED] {doc}"
            registered.append(name)

        if registered:
            self._emit(event_callback, "TOOL_REGISTERED", f"Hot-loaded dynamic tool(s): {', '.join(registered)}")
        return registered

    def _load_saved_tools(self):
        """Loads previously synthesized tools from workspace/tools/*.py on startup."""
        tools_dir = pathlib.Path(self.workspace_path) / "tools"
        if not tools_dir.exists() or not tools_dir.is_dir():
            return
        for py_file in sorted(tools_dir.glob("*.py")):
            if not py_file.name.startswith("_"):
                self._register_tools_from_file(str(py_file.relative_to(self.workspace_path)))

    def _load_persona(self):
        persona_path = pathlib.Path(self.workspace_path) / "persona.md"
        if persona_path.exists():
            try:
                return persona_path.read_text(encoding="utf-8", errors="ignore").strip()
            except Exception:
                pass
        return "You are Arora, a helpful local AI assistant and coding partner."

    def _build_memory_context(self):
        """Loads user rules, profile preferences, verified fixes, and recent facts from SQLite memory."""
        rules = [r["content"] for r in self.memory.get_user_rules(limit=10)]
        profile = self.memory.get_all_profile()
        verified_fixes = self.memory.get_recent_verified_fixes(limit=4)
        facts = [
            f["content"]
            for f in self.memory.get_facts(min_importance=2)
            if f["category"] != "user_rule"
        ][:4]
        recent_chat = self.memory.get_recent_conversations(limit=4)
        return {
            "user_rules": rules,
            "user_profile": profile,
            "verified_fixes": verified_fixes,
            "facts": facts,
            "recent_conversations": recent_chat,
        }

    def _verify_python_or_rollback(self, filepath, result):
        """Compiles modified .py files and rolls back from .bak on syntax failure."""
        if not result.get("success"):
            return result
        target, err = self.tools._resolve_safe_path(filepath)
        if not err and target and target.suffix == ".py":
            res = subprocess.run(
                [sys.executable, "-m", "py_compile", str(target)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                backup = result.get("backup")
                if backup:
                    backup_path = pathlib.Path(backup)
                    if backup_path.exists():
                        target.write_text(backup_path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
                return {
                    "success": False,
                    "error": f"Python compilation failed; rolled back changes. Details: {res.stderr.strip()}",
                }
        return result

    def _safe_edit_file(self, filepath, content):
        """Edits a file via ToolSystem and verifies Python syntax with rollback on failure."""
        result = self.tools.edit_file(filepath, content)
        return self._verify_python_or_rollback(filepath, result)

    def _safe_patch_file(self, filepath, old_text, new_text):
        """Surgically patches a file via ToolSystem and verifies Python syntax with rollback on failure."""
        result = self.tools.patch_file(filepath, old_text, new_text)
        return self._verify_python_or_rollback(filepath, result)

    def _normalize_rel_path(self, filepath):
        target, err = self.tools._resolve_safe_path(filepath)
        if err or not target:
            return str(filepath).strip()
        try:
            return str(target.relative_to(self.tools.workspace_path))
        except ValueError:
            return str(target)

    @staticmethod
    def _repair_json_text(raw):
        """Normalizes common small-LLM JSON errors (JS backticks, Python triple quotes, trailing commas)."""
        # Replace JS template literals `...` used as JSON string values
        def replace_backticks(match):
            return json.dumps(match.group(1))

        repaired = re.sub(r"`([^`]*)`", replace_backticks, raw, flags=re.DOTALL)
        # Replace Python triple-quoted strings """...""" used as JSON string values
        repaired = re.sub(r'"""(.*?)"""', lambda m: json.dumps(m.group(1)), repaired, flags=re.DOTALL)
        # Normalize Python None/True/False literals used as JSON values
        repaired = re.sub(r"(?<=[:\[,])\s*\bNone\b", " null", repaired)
        repaired = re.sub(r"(?<=[:\[,])\s*\bTrue\b", " true", repaired)
        repaired = re.sub(r"(?<=[:\[,])\s*\bFalse\b", " false", repaired)
        # Remove trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
        return repaired

    @classmethod
    def _extract_json_object(cls, text):
        """Extracts and repairs the first valid JSON object from raw LLM output or markdown blocks."""
        if not text:
            return None

        candidates = []
        fenced_matches = re.findall(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL | re.IGNORECASE)
        candidates.extend(fenced_matches)
        candidates.append(text)

        # Pass 1: Try parsing full candidate (raw and repaired) before substring scanning
        variants = []
        for candidate in candidates:
            variants.append(candidate)
            repaired = cls._repair_json_text(candidate)
            if repaired != candidate:
                variants.append(repaired)

        for variant in variants:
            try:
                obj = json.loads(variant, strict=False)
                if isinstance(obj, dict) and obj:
                    return obj
            except json.JSONDecodeError:
                pass

        # Pass 2: Substring scan with raw_decode on repaired variants first, ignoring empty {} from code snippets
        ordered = []
        for candidate in candidates:
            repaired = cls._repair_json_text(candidate)
            if repaired != candidate:
                ordered.append(repaired)
            ordered.append(candidate)

        decoder = json.JSONDecoder(strict=False)
        for variant in ordered:
            for idx, ch in enumerate(variant):
                if ch == "{":
                    try:
                        obj, _ = decoder.raw_decode(variant[idx:])
                        if isinstance(obj, dict) and obj:
                            return obj
                    except json.JSONDecodeError:
                        continue
        return None

    def get_tool_definitions(self, selected_tools=None):
        """Formats tool documentation for the collected subset (or all tools)."""
        names = selected_tools if selected_tools else list(self.registry.keys())
        lines = ["Available Tools:"]
        for idx, name in enumerate(names, start=1):
            if name in self.TOOL_DESCRIPTIONS:
                lines.append(f"{idx}. {self.TOOL_DESCRIPTIONS[name]}")
        lines.append(
            "\nTo call a tool, respond ONLY with valid JSON using standard double quotes (NEVER backticks):\n"
            '{\n  "thought": "Why I need this tool",\n  "tool": "tool_name",\n  "args": { "arg1": "val1" }\n}'
        )
        return "\n".join(lines)

    def _emit(self, event_callback, event_type, message):
        if event_callback:
            event_callback(event_type, message)

    def _understand_intent(self, user_prompt, event_callback=None, clarification_callback=None):
        """Phase 1: Classify mode (discussion vs action), load memory/rules, recon workspace, and clarify if needed."""
        self._emit(event_callback, "PHASE_1_UNDERSTAND", f"Analyzing user intent for: '{user_prompt}'")

        project_info = self.tools.analyze_project()
        workspace_files = self.tools.list_files(max_depth=2).get("files", [])[:20]
        relevant_skills = self.skills.find_relevant_skills(user_prompt)
        mem_ctx = self._build_memory_context()

        context_summary = {
            "project": project_info,
            "workspace_files_preview": workspace_files,
            "relevant_skills_count": len(relevant_skills),
            "user_rules": mem_ctx["user_rules"][:8],
            "user_profile": mem_ctx["user_profile"],
            "known_facts": mem_ctx["facts"][:4],
            "available_tools": list(self.registry.keys()),
        }

        analysis_prompt = (
            "You are Phase 1 (Intent & Planning) of Arora, a disciplined autonomous agent.\n"
            "First understand what the user actually wants before taking any action.\n"
            "Decide mode:\n"
            "- 'discussion': greetings ('hi', 'hello'), questions, project summaries, explanations, code reviews, bug finding WITHOUT modifying files, or brainstorming (read-only; no file changes, no launching apps, no commands).\n"
            "- 'action': user wants files created/edited/patched/updated/fixed/refactored/deleted, ANY application launched/opened, commands run, tests executed, or tasks performed.\n"
            "IMPORTANT: If user asks to create/write/edit/update a file or launch/open ANY app, set mode='action' and include the needed tools (e.g. ['create_file', 'patch_file', 'launch_app', 'run_command']).\n"
            "Respond ONLY with a valid JSON object:\n"
            "{\n"
            '  "mode": "action",\n'
            '  "intent": "Clear 1-sentence summary of the user goal",\n'
            '  "needs_clarification": false,\n'
            '  "clarification_question": "",\n'
            '  "required_tools": ["list_files", "read_file"],\n'
            '  "plan_steps": ["Step 1...", "Step 2..."],\n'
            '  "requires_permission": false,\n'
            '  "permission_summary": ""\n'
            "}\n"
            "Set needs_clarification=true ONLY if the request is genuinely unclear or missing critical details."
        )

        messages = [
            {"role": "system", "content": analysis_prompt},
            {
                "role": "user",
                "content": f"User request: {user_prompt}\n\nWorkspace & Memory Context:\n{json.dumps(context_summary, indent=2)}",
            },
        ]

        raw_analysis = self.engine.generate_chat_response(messages)
        parsed = self._extract_json_object(raw_analysis) or {}

        mode = str(parsed.get("mode", "action")).lower().strip()
        if mode not in ("discussion", "action"):
            mode = "action"

        intent = parsed.get("intent") or user_prompt
        needs_clarification = bool(parsed.get("needs_clarification", False))
        clarification_question = parsed.get("clarification_question", "").strip()
        raw_req_tools = parsed.get("required_tools")
        if isinstance(raw_req_tools, list):
            required_tools = raw_req_tools
        else:
            required_tools = ["list_files", "read_file", "grep_text", "analyze_project"]
        plan_steps = parsed.get("plan_steps") or [f"Inspect context for: {intent}", "Execute required actions", "Verify outcome"]
        requires_permission = bool(parsed.get("requires_permission", False))
        permission_summary = parsed.get("permission_summary", "").strip()

        # Respect explicit read-only / pure summary prompts without triggering mutation gates
        low_prompt = user_prompt.lower()
        explicit_read_only = bool(
            re.search(
                r"\b(without modifying|without editing|do not modify|don't modify|don't edit|do not change|read[- ]only|no file changes)\b",
                low_prompt,
            )
        )
        pure_summary_only = bool(
            re.search(r"\b(summarize|summary|explain|overview|describe|what does)\b", low_prompt)
            and not re.search(
                r"\b(create|write|edit|update|patch|modify|delete|remove|launch|open|run command|execute)\b",
                low_prompt,
            )
        )
        if explicit_read_only or pure_summary_only:
            mode = "discussion"
            required_tools = [t for t in required_tools if t not in self.MUTATING_TOOLS]
            requires_permission = False

        refined_prompt = user_prompt
        if needs_clarification and clarification_question:
            self._emit(event_callback, "CLARIFICATION_NEEDED", clarification_question)
            if clarification_callback:
                user_answer = clarification_callback(clarification_question)
                if user_answer and str(user_answer).strip():
                    refined_prompt = f"{user_prompt}\nUser clarification: {str(user_answer).strip()}"
                    intent = f"{intent} (Clarified: {str(user_answer).strip()})"
                    self._emit(event_callback, "CLARIFICATION_RECEIVED", str(user_answer).strip())

        return {
            "mode": mode,
            "refined_prompt": refined_prompt,
            "intent": intent,
            "required_tools": required_tools,
            "plan_steps": plan_steps,
            "requires_permission": requires_permission,
            "permission_summary": permission_summary,
            "skill_context": "\n".join(relevant_skills)[:1000],
            "project_info": project_info,
            "workspace_files": workspace_files,
            "memory_context": mem_ctx,
        }

    def _collect_tools(self, intent_data, event_callback=None):
        """Phase 2: Collect and validate all tools needed for the operation."""
        requested = intent_data.get("required_tools", [])
        mode = intent_data.get("mode", "action")
        collected = []

        for tool_name in requested:
            if tool_name not in self.registry:
                continue
            if mode == "discussion" and tool_name in self.MUTATING_TOOLS:
                continue
            if tool_name not in collected:
                collected.append(tool_name)

        if mode == "action":
            goal_low = f"{intent_data.get('refined_prompt', '')} {intent_data.get('intent', '')}".lower()
            if re.search(r"\b(edit|edited|update|updated|modify|modified|fix|fixed|patch|patched|refactor|change|improve|replace)\b", goal_low):
                for t in ("patch_file", "edit_file"):
                    if t in self.registry and t not in collected:
                        collected.append(t)
            if re.search(r"\b(create|created|write|new file|generate)\b", goal_low):
                if "create_file" in self.registry and "create_file" not in collected:
                    collected.append("create_file")
            if re.search(r"\b(delete|remove)\b", goal_low):
                if "delete_file" in self.registry and "delete_file" not in collected:
                    collected.append("delete_file")
            if re.search(r"\b(open|launch|start)\b", goal_low):
                if "launch_app" in self.registry and "launch_app" not in collected:
                    collected.append("launch_app")
            if re.search(r"\b(run command|execute command|shell|terminal)\b", goal_low):
                if "run_command" in self.registry and "run_command" not in collected:
                    collected.append("run_command")
            if re.search(r"\b(test|tests|pytest|unittest|verify)\b", goal_low):
                if "run_tests" in self.registry and "run_tests" not in collected:
                    collected.append("run_tests")
            if re.search(
                r"\b(synthesize|new tool|custom tool|plugin|improve yourself|upgrade yourself|your own code|add (?:this |a |the )?(?:capability|feature|tool)|do not (?:currently )?have)\b",
                goal_low,
            ):
                for t in ("synthesize_tool", "patch_file", "edit_file", "run_tests"):
                    if t in self.registry and t not in collected:
                        collected.append(t)
            if re.search(
                r"\b(antigravity|peer|collaborat|talk to|prompt for|dialogue|another ai|sustainable|grow together)\b",
                goal_low,
            ):
                for t in ("compose_peer_prompt", "ingest_peer_reply", "read_peer_dialogue"):
                    if t in self.registry and t not in collected:
                        collected.append(t)

        if "edit_file" in collected and "patch_file" not in collected and mode == "action":
            collected.append("patch_file")

        goal_low_any = f"{intent_data.get('refined_prompt', '')} {intent_data.get('intent', '')}".lower()
        needs_base_tools = mode == "action" or bool(collected) or bool(
            re.search(
                r"\b(inspect|review|check|audit|find bugs?|bugs?|debug|read|analyze|file|project|folder|code|summarize|summary|explain|overview|search)\b|[\w/-]+\.\w{1,5}\b",
                goal_low_any,
            )
        )
        if needs_base_tools:
            for base_tool in ("list_files", "read_file", "search_files", "grep_text", "analyze_project"):
                if base_tool in self.registry and base_tool not in collected:
                    collected.append(base_tool)

        self._emit(
            event_callback,
            "PHASE_2_COLLECT_TOOLS",
            f"Mode={mode.upper()} | Collected {len(collected)} tools: {', '.join(collected)} | Plan: {' -> '.join(intent_data['plan_steps'])}",
        )

        plan = self.planner.create_plan(intent_data["intent"])
        plan["steps"] = [
            {"step_id": idx + 1, "action": step, "status": "pending"}
            for idx, step in enumerate(intent_data["plan_steps"])
        ]
        self.planner.save_state(plan)

        return collected

    def _request_batch_plan_approval(self, intent_data, collected_tools, permission_callback, event_callback=None):
        """Upfront plan approval when mutating tools are planned in action mode."""
        planned_mutating = [t for t in collected_tools if t in self.MUTATING_TOOLS]
        if intent_data.get("mode") != "action" or not planned_mutating or not permission_callback:
            return True, set()

        self._emit(
            event_callback,
            "PHASE_3_PERMISSION",
            f"Requesting plan approval for tools: {', '.join(planned_mutating)}",
        )

        decision = permission_callback(
            {
                "type": "plan",
                "tool": "plan_approval",
                "intent": intent_data["intent"],
                "plan_steps": intent_data["plan_steps"],
                "args": {
                    "intent": intent_data["intent"],
                    "plan_steps": intent_data["plan_steps"],
                    "mutating_tools": planned_mutating,
                },
                "reason": intent_data.get("permission_summary") or "Approve execution plan and planned tools",
            }
        )

        if decision in ("yes_always", "always"):
            batch_approved = {t for t in planned_mutating if t not in ("delete_file", "run_command")}
            return True, batch_approved
        if decision in (True, "yes", "yes_once"):
            return True, set()
        return False, set()

    def _check_permission(self, tool_name, args, reason, permission_callback, approved_tools, event_callback=None):
        """Phase 3: Enforce explicit user permission before mutating or shell operations."""
        if tool_name in self.READ_ONLY_TOOLS:
            return True, None

        if tool_name in approved_tools:
            return True, None

        detail_str = json.dumps(args, ensure_ascii=False)
        self._emit(
            event_callback,
            "PHASE_3_PERMISSION",
            f"Requesting user permission for '{tool_name}' with args {detail_str}",
        )

        if not permission_callback:
            return False, (
                f"PERMISSION_DENIED: Tool '{tool_name}' requires explicit user permission, "
                "and no permission handler is available."
            )

        decision = permission_callback(
            {
                "type": "tool",
                "tool": tool_name,
                "args": args,
                "reason": reason or f"Execute {tool_name}",
            }
        )

        if decision in (True, "yes", "yes_once"):
            return True, None
        if decision in ("yes_always", "always"):
            approved_tools.add(tool_name)
            if tool_name == "run_command":
                cmd = str(args.get("command", "")).strip()
                prefix = cmd.split()[0] if cmd else ""
                if prefix:
                    self.tools.add_allowed_prefix(prefix)
            return True, None

        return False, f"USER_DENIED_PERMISSION: User declined to allow '{tool_name}'."

    def _verify_mutated_files(self, mutated_files, event_callback=None, permission_callback=None, approved_tools=None):
        """Phase 5: Ecosystem-aware verification (built-in .py/.json + permitted external linters)."""
        if not mutated_files:
            return True, "No files modified."

        errors = []
        checked = []
        dart_files = []
        js_files = []
        go_changed = False
        rs_changed = False

        for rel_path in dict.fromkeys(mutated_files):
            target, err = self.tools._resolve_safe_path(rel_path)
            if err or not target or not target.exists():
                continue
            ext = target.suffix.lower()
            if ext == ".py":
                res = subprocess.run(
                    [sys.executable, "-m", "py_compile", str(target)],
                    capture_output=True,
                    text=True,
                )
                checked.append(f"py_compile:{rel_path}")
                if res.returncode != 0:
                    errors.append(f"{rel_path}: {res.stderr.strip()}")
            elif ext == ".json":
                checked.append(f"json:{rel_path}")
                try:
                    json.loads(target.read_text(encoding="utf-8", errors="ignore"))
                except Exception as je:
                    errors.append(f"{rel_path}: invalid JSON ({je})")
            elif ext == ".dart":
                dart_files.append(rel_path)
            elif ext in (".js", ".mjs"):
                js_files.append(rel_path)
            elif ext == ".go":
                go_changed = True
            elif ext == ".rs":
                rs_changed = True

        # Optional external ecosystem checks (gated behind run_tests permission)
        ext_checks = []
        if dart_files and shutil.which("dart"):
            ext_checks.append(("dart analyze", ["dart", "analyze"] + dart_files))
        if js_files and shutil.which("node"):
            for jf in js_files:
                ext_checks.append((f"node --check {jf}", ["node", "--check", jf]))
        if go_changed and shutil.which("go"):
            ext_checks.append(("go vet ./...", ["go", "vet", "./..."]))
        if rs_changed and shutil.which("cargo"):
            ext_checks.append(("cargo check", ["cargo", "check"]))

        approved = approved_tools if approved_tools is not None else set()
        for label, cmd_list in ext_checks:
            allowed, _ = self._check_permission(
                tool_name="run_tests",
                args={"command": label},
                reason=f"Verify modified files with {label}",
                permission_callback=permission_callback,
                approved_tools=approved,
                event_callback=event_callback,
            )
            if allowed:
                checked.append(label)
                try:
                    res = subprocess.run(
                        cmd_list,
                        cwd=self.workspace_path,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )
                    if res.returncode != 0:
                        out = (res.stderr or res.stdout).strip()[-800:]
                        errors.append(f"{label} failed: {out}")
                except Exception as ex:
                    errors.append(f"{label} error: {ex}")

        if errors:
            msg = "Verification failed: " + " | ".join(errors)
            self._emit(event_callback, "PHASE_5_VERIFY_FAILED", msg)
            return False, msg

        summary = f"Verified {len(mutated_files)} modified file(s)" + (f" ({', '.join(checked)})" if checked else "")
        self._emit(event_callback, "PHASE_5_VERIFY", summary)
        return True, summary

    def execute_task(
        self,
        user_prompt,
        event_callback=None,
        permission_callback=None,
        clarification_callback=None,
        max_steps=10,
        batch_plan_approval=True,
    ):
        """Runs the disciplined autonomous workflow with memory rules, action enforcement, and verification."""
        task_id = self.memory.add_task(user_prompt)

        try:
            # PHASE 1: Understand Intent, Persona, Rules & Recon
            intent_data = self._understand_intent(
                user_prompt,
                event_callback=event_callback,
                clarification_callback=clarification_callback,
            )

            # PHASE 2: Collect Tools & Plan
            collected_tools = self._collect_tools(intent_data, event_callback=event_callback)
            planned_mutating = [t for t in collected_tools if t in self.MUTATING_TOOLS]

            # PHASE 3: Optional Upfront Plan Gate
            approved_tools = set()
            if batch_plan_approval:
                plan_ok, approved_tools = self._request_batch_plan_approval(
                    intent_data,
                    collected_tools,
                    permission_callback,
                    event_callback=event_callback,
                )
                if not plan_ok:
                    msg = "Task cancelled: User declined the proposed execution plan."
                    self._emit(event_callback, "PERMISSION_DENIED", msg)
                    self.memory.complete_task(task_id)
                    return msg

            # Build rich memory-aware system prompt
            mem_ctx = intent_data["memory_context"]
            persona_text = self._load_persona()

            rules_block = ""
            if mem_ctx["user_rules"]:
                rules_block = "\nMANDATORY USER RULES (HIGHEST PRIORITY — ALWAYS OBEY):\n" + "\n".join(
                    f"- {r}" for r in mem_ctx["user_rules"]
                )
            if mem_ctx["user_profile"]:
                rules_block += f"\nUser Profile Preferences: {json.dumps(mem_ctx['user_profile'])}"
            if mem_ctx["verified_fixes"]:
                rules_block += "\nPast Verified Corrections:\n" + "\n".join(
                    f"- For '{vf['error_signature']}': {vf['solution']}" for vf in mem_ctx["verified_fixes"]
                )

            system_prompt = (
                f"{persona_text}\n"
                f"{rules_block}\n\n"
                "Execution Rules:\n"
                "1. Follow your plan step by step and obey all MANDATORY USER RULES above.\n"
                "2. ALWAYS call `read_file` on an existing file BEFORE calling `patch_file` or `edit_file` on it.\n"
                "3. Prefer `patch_file` for targeted edits instead of rewriting an entire file with `edit_file`.\n"
                "4. In 'action' mode, DO NOT print manual how-to steps or pretend a file was created — actually invoke tools using valid JSON (double quotes, NO backticks).\n"
                "5. Never claim you ran tests or created files unless the tool actually succeeded.\n"
                "6. Use relative paths inside the workspace (e.g. 'tool_system.py', 'lib/main.dart'), not full system paths.\n"
                "7. When ready to give the final answer, reply in PLAIN TEXT ONLY (NO JSON, and never invent tools like 'finalize' or 'done').\n"
                f"Mode: {intent_data['mode']}\n"
                f"Understood User Intent: {intent_data['intent']}\n"
                f"Execution Plan: {json.dumps(intent_data['plan_steps'])}\n"
                f"Project Overview: {json.dumps(intent_data['project_info'])}\n"
                f"Workspace Files Preview: {json.dumps(intent_data['workspace_files'])}\n"
            )
            if intent_data["skill_context"]:
                system_prompt += f"\nRelevant Skills:\n{intent_data['skill_context']}\n"
            goal_low = intent_data["refined_prompt"].lower()
            needs_inspection = bool(
                re.search(r"\b(inspect|review|check|audit|find bugs?|bugs?|debug|read|analyze)\b", goal_low)
                or re.search(r"[\w/-]+\.\w{1,5}\b", intent_data["refined_prompt"])
            )

            if intent_data["mode"] == "discussion":
                if needs_inspection:
                    system_prompt += (
                        "\nDiscussion / Inspection Mode: FIRST inspect the workspace files using read-only JSON tool calls "
                        "(e.g. `read_file`, `grep_text`, `list_files`, `analyze_project`). "
                        "NEVER ask the user to share or paste file contents — read them yourself with `read_file`! "
                        "When checking for bugs/issues, check: (1) unpinned 'any' dependencies or misconfigs, "
                        "(2) swallowed errors/empty catch blocks, (3) async/lifecycle ordering bugs, "
                        "(4) null/bounds/path safety, (5) logic/edge-case bugs — and cite exact file & line/symbol. "
                        "Only after reading the needed files, reply in plain text (NO JSON).\n"
                        f"{self.get_tool_definitions(collected_tools)}\n"
                    )
                else:
                    tool_block = (
                        f"Only output a tool JSON block if you actually need a read-only inspection tool first:\n"
                        f"{self.get_tool_definitions(collected_tools)}\n"
                        if collected_tools
                        else ""
                    )
                    system_prompt += (
                        "\nDiscussion Mode: Answer the user naturally in plain text (NO JSON wrapper) obeying all MANDATORY USER RULES. "
                        f"{tool_block}"
                    )
            else:
                if needs_inspection:
                    system_prompt += (
                        "\nBug/Fix Guidance: Inspect the code thoroughly before editing (check unpinned 'any' versions, "
                        "swallowed errors, async/lifecycle order, null/bounds/path safety, and edge cases). "
                        "After patching, run tests if available to verify your fix.\n"
                    )
                if "launch_app" in collected_tools:
                    system_prompt += (
                        "\nFor launch_app: pass ONLY app_name (e.g. 'chrome', 'msedge', 'notepad', 'code') and optional target "
                        "(an existing workspace file or a complete 'https://...' URL, e.g. 'https://www.youtube.com'). "
                        "Never invent extra kwargs like target_type, pass Python code as target, or put '...' placeholders in URLs.\n"
                    )
                if "synthesize_tool" in collected_tools:
                    system_prompt += (
                        "\nSelf-Upgrade Guidance: If you lack a tool or capability needed for the task:\n"
                        "- Use `synthesize_tool(tool_filename='custom_tools.py', python_code=...)` to write ONE complete, "
                        "self-contained Python function that does the ENTIRE computation end-to-end (e.g. walking the directory, "
                        "computing/grouping results, and writing or returning the final data dict) instead of a tiny 1-item helper. "
                        "Use ONLY Python standard library inside synthesized modules (NEVER call analyze_project() or list_files() inside Python code, "
                        "and never run functions at module top-level — keep them inside `def ...`). "
                        "It is compiled and HOT-LOADED immediately so you can call it directly on the next step.\n"
                        "- Or if modifying core files (like `tool_system.py`), call `read_file` first and patch them with `patch_file`.\n"
                        "- NEVER write empty '{}' or '[]' placeholder files; compute real results via your Python tool first, and after upgrading run `run_tests` if requested.\n"
                    )
                if "compose_peer_prompt" in collected_tools:
                    system_prompt += (
                        "\nPeer AI Collaboration Guidance: Use `compose_peer_prompt(goal=..., context=..., blockers=..., ask=..., peer_name='Antigravity')` "
                        "to draft & save a structured prompt to `peer_prompt.md` and `peer_dialogue.jsonl`. "
                        "Use `ingest_peer_reply(reply_text=...)` to record a peer AI's reply and learn any `RULE:` / `NEXT_ACTION:` items.\n"
                    )
                system_prompt += f"\n{self.get_tool_definitions(collected_tools)}\n"

            messages = [{"role": "system", "content": system_prompt}]
            # Include short recent conversation history for continuity (e.g. follow-ups)
            for msg in mem_ctx["recent_conversations"][-2:]:
                if msg["content"] != user_prompt:
                    messages.append({"role": msg["role"], "content": str(msg["content"])[:250]})
            messages.append({"role": "user", "content": intent_data["refined_prompt"]})

            read_files = set()
            read_ranges = {}
            mutated_files = []
            denied_tools = set()
            mutating_attempted = False
            read_only_calls = 0
            seen_calls = {}
            inspection_nudged = False

            for step in range(max_steps):
                self._emit(event_callback, "PHASE_4_EXECUTE", f"Step {step + 1}/{max_steps}: Reasoning...")
                response_text = self.engine.generate_chat_response(messages)

                tool_call = self._extract_json_object(response_text)
                if tool_call and str(tool_call.get("tool", "")).strip() in self.registry:
                    tool_name = str(tool_call["tool"]).strip()
                    args = tool_call.get("args") or {}
                    thought = tool_call.get("thought", "")

                    if not isinstance(args, dict):
                        args = {}

                    if tool_name in self.MUTATING_TOOLS:
                        mutating_attempted = True

                    if intent_data["mode"] == "discussion" and tool_name in self.MUTATING_TOOLS:
                        tool_result = {
                            "error": f"DISCUSSION_MODE: '{tool_name}' is blocked in discussion mode. Answer using read-only tools."
                        }
                    else:
                        norm_args = dict(args)
                        if tool_name in ("read_file", "edit_file", "patch_file", "delete_file") and isinstance(norm_args.get("filepath"), str):
                            norm_args["filepath"] = self._normalize_rel_path(norm_args["filepath"]).replace("\\", "/")
                        call_sig = (tool_name, json.dumps(norm_args, sort_keys=True, ensure_ascii=False))
                        is_repeat = call_sig in seen_calls

                        if is_repeat:
                            self._emit(event_callback, "LOOP_GUARD", f"Blocked repeated identical call to '{tool_name}'")
                            hint = ""
                            if tool_name == "read_file":
                                rel_fp = self._normalize_rel_path(args.get("filepath", ""))
                                r_info = read_ranges.get(rel_fp)
                                if r_info and r_info.get("next_start_line"):
                                    hint = (
                                        f" You already read lines {r_info['start_line']}-{r_info['end_line']} of '{rel_fp}'. "
                                        f"Call read_file(filepath='{rel_fp}', start_line={r_info['next_start_line']}) or use the line number from grep_text!"
                                    )
                            cached_prev = seen_calls.get(call_sig, "")
                            cached_note = f" Already obtained earlier: {cached_prev}" if cached_prev else ""
                            tool_result = {
                                "error": (
                                    f"LOOP_GUARD: Repeated identical call to '{tool_name}'.{hint}{cached_note} "
                                    f"Do NOT repeat '{tool_name}' with these args — move to the NEXT file/step using another tool/args from {collected_tools} or provide your final response."
                                )
                            }
                        elif tool_name in ("edit_file", "patch_file"):
                            target_fp = self._normalize_rel_path(args.get("filepath", ""))
                            resolved_target, _ = self.tools._resolve_safe_path(args.get("filepath", ""))
                            if resolved_target is not None and not resolved_target.exists():
                                tool_result = {
                                    "error": (
                                        f"FILE_NOT_FOUND: '{args.get('filepath', '')}' does not exist yet. "
                                        f"Call create_file(filepath='{args.get('filepath', '')}', content=...) to create it instead of {tool_name}."
                                    )
                                }
                            elif target_fp not in read_files:
                                self._emit(event_callback, "READ_BEFORE_EDIT_REQUIRED", f"Blocked {tool_name} on unread file '{target_fp}'")
                                tool_result = {
                                    "error": f"READ_BEFORE_EDIT_REQUIRED: You must call read_file on '{args.get('filepath', '')}' before modifying it."
                                }
                            else:
                                tool_result = None
                        else:
                            tool_result = None

                        if tool_result is None:
                            allowed, deny_msg = self._check_permission(
                                tool_name=tool_name,
                                args=args,
                                reason=thought,
                                permission_callback=permission_callback,
                                approved_tools=approved_tools,
                                event_callback=event_callback,
                            )

                            if not allowed:
                                denied_tools.add(tool_name)
                                self._emit(event_callback, "PERMISSION_DENIED", deny_msg)
                                tool_result = {"error": deny_msg}
                            else:
                                seen_calls[call_sig] = ""
                                if tool_name in self.READ_ONLY_TOOLS:
                                    read_only_calls += 1
                                self._emit(event_callback, "TOOL_CALL", f"Running {tool_name}({args})")
                                try:
                                    tool_result = self.registry[tool_name](**args)
                                except TypeError as te:
                                    sig = self.TOOL_DESCRIPTIONS.get(tool_name, "")
                                    tool_result = {"error": f"Invalid tool arguments for {tool_name}: {te}. Signature: {sig}"}
                                except Exception as ex:
                                    tool_result = {"error": f"Tool execution error: {ex}"}

                                if isinstance(tool_result, dict) and tool_result.get("error") == "PERMISSION_REQUIRED":
                                    prefix = tool_result.get("prefix", "")
                                    cmd = tool_result.get("command", "")
                                    if permission_callback:
                                        cmd_decision = permission_callback(
                                            {
                                                "type": "command",
                                                "tool": "run_command",
                                                "args": {"command": cmd},
                                                "prefix": prefix,
                                                "reason": thought or f"Allow shell command prefix '{prefix}'",
                                            }
                                        )
                                        if cmd_decision in ("yes_always", "always") and prefix:
                                            self.tools.add_allowed_prefix(prefix)
                                            tool_result = self.registry[tool_name](**args)
                                        elif cmd_decision in (True, "yes", "yes_once"):
                                            prefixes = self.tools.ops_config.setdefault("allowed_commands_prefix", [])
                                            added_temp = prefix and prefix not in prefixes
                                            if added_temp:
                                                prefixes.append(prefix)
                                            try:
                                                tool_result = self.registry[tool_name](**args)
                                            finally:
                                                if added_temp and prefix in prefixes:
                                                    prefixes.remove(prefix)
                                        else:
                                            tool_result = {"error": f"USER_DENIED_COMMAND: Permission denied for '{cmd}'."}
                                    else:
                                        tool_result = {
                                            "error": f"PERMISSION_REQUIRED: Command prefix '{prefix}' is not allowed without user approval."
                                        }

                                if not (isinstance(tool_result, dict) and tool_result.get("error")):
                                    try:
                                        seen_calls[call_sig] = json.dumps(tool_result, ensure_ascii=False)[:600]
                                    except Exception:
                                        seen_calls[call_sig] = str(tool_result)[:600]

                                if isinstance(tool_result, dict):
                                    if tool_name == "read_file" and "content" in tool_result:
                                        rel = self._normalize_rel_path(args.get("filepath", ""))
                                        read_files.add(rel)
                                        read_ranges[rel] = {
                                            "start_line": tool_result.get("start_line"),
                                            "end_line": tool_result.get("end_line"),
                                            "total_lines": tool_result.get("total_lines"),
                                            "next_start_line": tool_result.get("next_start_line"),
                                        }
                                    elif tool_name in ("create_file", "edit_file", "patch_file", "delete_file", "synthesize_tool", "compose_peer_prompt") and tool_result.get("success"):
                                        # Workspace changed: allow re-running tests/commands/status and re-reading modified files
                                        seen_calls = {
                                            k: v for k, v in seen_calls.items()
                                            if k[0] not in ("run_tests", "run_command", "get_git_status", "get_git_diff", "analyze_project")
                                        }
                                        if tool_name == "create_file":
                                            rel = self._normalize_rel_path(args.get("filepath", ""))
                                            read_files.add(rel)
                                            mutated_files.append(rel)
                                        elif tool_name == "compose_peer_prompt":
                                            pf = tool_result.get("prompt_file", "peer_prompt.md")
                                            mutated_files.append(pf)
                                            read_files.add(pf)
                                        elif tool_name == "synthesize_tool":
                                            synth_fp = tool_result.get("filepath", "")
                                            if synth_fp:
                                                read_files.add(self._normalize_rel_path(synth_fp))
                                                mutated_files.append(synth_fp)
                                                new_tools = self._register_tools_from_file(synth_fp, event_callback=event_callback)
                                                for nt in new_tools:
                                                    if nt not in collected_tools:
                                                        collected_tools.append(nt)
                                                    if nt in self.MUTATING_TOOLS and nt not in planned_mutating:
                                                        planned_mutating.append(nt)
                                                if new_tools:
                                                    tool_result["hot_loaded_tools"] = new_tools
                                                    tool_result["hot_loaded_signatures"] = [
                                                        self.TOOL_DESCRIPTIONS[t] for t in new_tools
                                                    ]
                                                elif getattr(self, "_last_hot_load_error", None):
                                                    tool_result["hot_load_error"] = self._last_hot_load_error
                                                    tool_result["hint"] = (
                                                        "File compiled, but failed at import time. Use only Python stdlib inside `def ...`, "
                                                        "never call analyze_project()/list_files() in Python code, and never execute calls at module top-level."
                                                    )
                                        elif tool_name in ("edit_file", "patch_file"):
                                            rel = self._normalize_rel_path(args.get("filepath", ""))
                                            mutated_files.append(rel)
                                            seen_calls = {k: v for k, v in seen_calls.items() if k[0] != "read_file"}
                                    elif tool_name in ("edit_file", "patch_file"):
                                        rel = self._normalize_rel_path(args.get("filepath", ""))
                                        if "Target snippet not found" in str(tool_result.get("error", "")) and rel in read_ranges:
                                            r_info = read_ranges[rel]
                                            tool_result["hint"] = (
                                                f"You have only seen lines {r_info['start_line']}-{r_info['end_line']} of {r_info['total_lines']}. "
                                                f"First call grep_text on '{rel}' or read_file(filepath='{rel}', start_line={r_info.get('next_start_line') or 1}) "
                                                "to copy the exact lines for old_text."
                                            )

                    self.planner.advance_step()
                    messages.append({"role": "assistant", "content": response_text})
                    if tool_name == "read_file" and isinstance(tool_result, dict) and "content" in tool_result:
                        meta = (
                            f"File '{args.get('filepath', '')}' lines {tool_result.get('start_line')}-"
                            f"{tool_result.get('end_line')} of {tool_result.get('total_lines')}"
                        )
                        if tool_result.get("next_start_line"):
                            meta += f" (more lines exist; call read_file with start_line={tool_result['next_start_line']} to read further)"
                        formatted_result = f"{meta}:\n```\n{tool_result['content']}\n```"
                    else:
                        formatted_result = json.dumps(tool_result, ensure_ascii=False)
                        if len(formatted_result) > 4500:
                            formatted_result = formatted_result[:4500] + '... [Truncated; narrow query or use start_line/end_line]"}'
                        if tool_name == "grep_text" and isinstance(tool_result, dict) and tool_result.get("matches"):
                            formatted_result += "\nTip: Call read_file(filepath=..., start_line=<line>) to inspect the code at those lines."
                        if tool_name == "synthesize_tool" and isinstance(tool_result, dict) and tool_result.get("hot_loaded_signatures"):
                            sigs = "\n".join(tool_result["hot_loaded_signatures"])
                            formatted_result += f"\nHot-loaded tool(s) now callable directly as JSON tools:\n{sigs}"
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Tool '{tool_name}' result:\n{formatted_result}\n\n"
                                "Continue with the next tool call if needed, or provide the final clear answer in plain text (NO JSON)."
                            ),
                        }
                    )
                    continue

                # Reject unknown/hallucinated tool names instead of returning raw JSON to the user
                raw_tool = str(tool_call.get("tool", "")).strip() if isinstance(tool_call, dict) else ""
                if raw_tool and raw_tool not in self.registry and raw_tool.lower() not in ("none", "null", "", "final"):
                    if intent_data["mode"] == "action" and "synthesize_tool" in self.registry:
                        if "synthesize_tool" not in collected_tools:
                            collected_tools.append("synthesize_tool")
                        if "synthesize_tool" not in planned_mutating:
                            planned_mutating.append("synthesize_tool")
                    self._emit(
                        event_callback,
                        "INVALID_TOOL",
                        f"Model attempted unknown tool '{raw_tool}'; requesting valid tool from {collected_tools}",
                    )
                    messages.append({"role": "assistant", "content": response_text})
                    synth_hint = ""
                    if intent_data["mode"] == "action" and "synthesize_tool" in collected_tools:
                        synth_hint = (
                            f" If you need '{raw_tool}', create & hot-load it now using "
                            f"synthesize_tool(tool_filename='custom_tools.py', python_code='def {raw_tool}(...):\\n    ...')."
                        )
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"INVALID_TOOL: '{raw_tool}' is NOT a valid tool.{synth_hint} "
                                f"Use ONLY tools from {collected_tools} (e.g., 'read_file', 'grep_text', 'patch_file'; "
                                "'create_file' automatically creates parent folders), or respond in plain natural language without JSON."
                            ),
                        }
                    )
                    continue

                # Inspection Guardrail: in discussion/inspection mode, don't ask user to paste files before reading them!
                if (
                    intent_data["mode"] == "discussion"
                    and needs_inspection
                    and read_only_calls == 0
                    and not inspection_nudged
                    and step < max_steps - 1
                ):
                    inspection_nudged = True
                    self._emit(
                        event_callback,
                        "INSPECTION_REQUIRED",
                        "Model answered without reading workspace files first; requesting read_file/grep_text...",
                    )
                    messages.append({"role": "assistant", "content": response_text})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "INSPECTION_REQUIRED: You have NOT read the workspace files yet! "
                                "Do NOT ask the user to share or paste file contents. "
                                "Call `read_file` (e.g. {\"thought\": \"Read target file\", \"tool\": \"read_file\", \"args\": {\"filepath\": \"...\"}}) right now."
                            ),
                        }
                    )
                    continue

                # Action Enforcement Guardrail: ensure planned file creation/mutation & self-upgrades actually run unless denied
                pending_file_tools = [
                    t for t in ("create_file", "patch_file", "edit_file")
                    if t in planned_mutating and t not in denied_tools
                ]
                upgraded_python = any(str(f).lower().endswith(".py") for f in mutated_files)
                needs_self_upgrade = (
                    "synthesize_tool" in planned_mutating
                    and "synthesize_tool" not in denied_tools
                    and not upgraded_python
                )
                needs_file_mutation = bool(pending_file_tools) and not mutated_files
                if (
                    intent_data["mode"] == "action"
                    and planned_mutating
                    and (not mutating_attempted or needs_file_mutation or needs_self_upgrade)
                    and step < max_steps - 1
                ):
                    self._emit(
                        event_callback,
                        "ACTION_ENFORCED",
                        "Model has not executed required file/action tools yet; requesting valid JSON tool call...",
                    )
                    messages.append({"role": "assistant", "content": response_text})
                    if needs_self_upgrade:
                        nudge = (
                            "ACTION_REQUIRED: You have NOT added the new Python capability yet! "
                            "Call `synthesize_tool(tool_filename='custom_tools.py', python_code=...)` to create and hot-load "
                            "the missing Python tool (or `read_file` + `patch_file` on a `.py` file) before concluding."
                        )
                    elif "create_file" in pending_file_tools and not mutated_files:
                        nudge = (
                            "ACTION_REQUIRED: You have NOT created the file yet! Call `create_file` first "
                            "with valid JSON (double quotes, NO backticks) before running or finishing."
                        )
                    elif pending_file_tools and not mutated_files:
                        nudge = (
                            f"ACTION_REQUIRED: You have NOT modified the target file yet! "
                            f"First locate/read the relevant lines with `grep_text` or `read_file(..., start_line=...)`, "
                            f"then call `patch_file` or `edit_file` using valid JSON (double quotes, NO backticks)."
                        )
                    else:
                        nudge = (
                            "ACTION_REQUIRED: You have NOT executed any action tool yet. "
                            "Do NOT print manual instructions or claim a file was created. "
                            f"Output ONLY a valid JSON tool call (using double quotes, NO backticks) from {planned_mutating} to perform the action."
                        )
                    messages.append({"role": "user", "content": nudge})
                    continue

                # Clean up sentinel JSON like {"tool": "None", "thought": "..."} if model emitted JSON instead of prose
                if tool_call and str(tool_call.get("tool", "")).strip().lower() in ("none", "null", "", "final"):
                    direct = tool_call.get("answer") or tool_call.get("response") or tool_call.get("message")
                    if direct:
                        response_text = str(direct)
                    elif intent_data["mode"] == "discussion" and step < max_steps - 1:
                        plain_msgs = [
                            {
                                "role": "system",
                                "content": (
                                    f"{persona_text}\n{rules_block}\n"
                                    "Reply directly to the user in plain natural language (NO JSON), obeying all MANDATORY USER RULES."
                                ),
                            },
                            {"role": "user", "content": intent_data["refined_prompt"]},
                        ]
                        response_text = self.engine.generate_chat_response(plain_msgs)
                    elif tool_call.get("thought"):
                        response_text = str(tool_call["thought"])

                # PHASE 5: Final Verification before returning answer
                ok, verify_msg = self._verify_mutated_files(
                    mutated_files,
                    event_callback=event_callback,
                    permission_callback=permission_callback,
                    approved_tools=approved_tools,
                )
                if not ok and step < max_steps - 1:
                    messages.append({"role": "assistant", "content": response_text})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Post-edit verification failed:\n{verify_msg}\nFix the issue before concluding.",
                        }
                    )
                    continue

                self.memory.complete_task(task_id)
                self.improver.record_outcome(user_prompt, success=ok, error_message=None if ok else verify_msg)
                return response_text

            self._verify_mutated_files(
                mutated_files,
                event_callback=event_callback,
                permission_callback=permission_callback,
                approved_tools=approved_tools,
            )
            self.memory.complete_task(task_id)
            self.improver.record_outcome(user_prompt, success=False, error_message="Task reached maximum reasoning steps.")
            return "Task reached maximum reasoning steps. Please check the activity logs for details."

        except Exception as e:
            self.improver.record_outcome(user_prompt, success=False, error_message=str(e))
            raise
