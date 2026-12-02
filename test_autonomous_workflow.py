import json
import pathlib
import tempfile
import unittest
from unittest import mock

from autonomous_agent import AutonomousAgent
from memory_manager import MemoryManager
from tool_system import ToolSystem


class FakeEngine:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate_chat_response(self, messages, image_paths=None):
        self.calls.append(messages)
        if self.responses:
            return self.responses.pop(0)
        return "Done."


class TestAutonomousWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.workspace = pathlib.Path(self.tmp_dir.name)
        (self.workspace / "sample.py").write_text(
            "def hello():\n    return 'hi'\n",
            encoding="utf-8",
        )
        (self.workspace / "allowed_operations.json").write_text(
            json.dumps(
                {
                    "allow_file_operations": True,
                    "allow_shell_execution": True,
                    "allowed_commands_prefix": ["python"],
                    "max_subprocess_timeout": 10,
                }
            ),
            encoding="utf-8",
        )
        self.mem = MemoryManager(db_path=str(self.workspace / "test_wf.db"))

    def tearDown(self):
        self.mem.close()
        self.tmp_dir.cleanup()

    def test_path_traversal_blocked(self):
        ts = ToolSystem(workspace_path=self.workspace)
        res = ts.read_file("../outside.txt")
        self.assertIn("error", res)
        self.assertIn("ACCESS_DENIED", res["error"])

    def test_discussion_mode_blocks_mutations_and_skips_permission_prompts(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Explain what sample.py does",
                        "needs_clarification": False,
                        "required_tools": ["read_file", "edit_file"],
                        "plan_steps": ["Read sample.py", "Explain it"],
                    }
                ),
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                "sample.py defines hello() returning 'hi'.",
            ]
        )

        permissions = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Explain sample.py",
            permission_callback=lambda req: permissions.append(req) or "yes_once",
        )

        self.assertEqual(len(permissions), 0)
        self.assertIn("hello()", reply)

    def test_4_phase_clarification_and_permission_denied(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Create a helper file",
                        "needs_clarification": True,
                        "clarification_question": "What should the file name be?",
                        "required_tools": ["list_files", "create_file"],
                        "plan_steps": ["List files", "Create helper file"],
                        "requires_permission": True,
                        "permission_summary": "Create a new file",
                    }
                ),
                json.dumps({"thought": "Check workspace", "tool": "list_files", "args": {"max_depth": 1}}),
                json.dumps(
                    {
                        "thought": "Create requested file",
                        "tool": "create_file",
                        "args": {"filepath": "helper.py", "content": "x = 1\n"},
                    }
                ),
                "I could not create helper.py because permission was denied.",
            ]
        )

        events = []
        clarifications = []
        permissions = []

        def on_permission(req):
            permissions.append(req)
            if req.get("type") == "plan":
                return "yes_once"
            return "no"

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Make a helper file",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=on_permission,
            clarification_callback=lambda q: clarifications.append(q) or "helper.py",
        )

        self.assertIn("PHASE_1_UNDERSTAND", events)
        self.assertIn("PHASE_2_COLLECT_TOOLS", events)
        self.assertIn("PHASE_3_PERMISSION", events)
        self.assertIn("PERMISSION_DENIED", events)
        self.assertEqual(len(clarifications), 1)
        self.assertEqual(len(permissions), 2)
        self.assertEqual(permissions[0]["type"], "plan")
        self.assertEqual(permissions[1]["tool"], "create_file")
        self.assertFalse((self.workspace / "helper.py").exists())
        self.assertIn("denied", reply.lower())

    def test_plan_declined_cancels_immediately(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Delete sample.py",
                        "needs_clarification": False,
                        "required_tools": ["delete_file"],
                        "plan_steps": ["Delete sample.py"],
                    }
                ),
            ]
        )

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task("Delete sample.py", permission_callback=lambda req: "no")

        self.assertIn("cancelled", reply.lower())
        self.assertTrue((self.workspace / "sample.py").exists())

    def test_read_before_edit_and_surgical_patch_with_rollback_and_verify(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Patch sample.py",
                        "needs_clarification": False,
                        "required_tools": ["edit_file"],
                        "plan_steps": ["Read sample.py", "Patch sample.py"],
                    }
                ),
                # Attempt patch_file BEFORE read_file -> must be blocked!
                json.dumps(
                    {
                        "thought": "Patch without reading",
                        "tool": "patch_file",
                        "args": {
                            "filepath": "sample.py",
                            "old_text": "return 'hi'",
                            "new_text": "return 'patched'",
                        },
                    }
                ),
                # Now read_file first
                json.dumps({"thought": "Read first", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                # Attempt broken python patch -> must roll back
                json.dumps(
                    {
                        "thought": "Broken syntax patch",
                        "tool": "patch_file",
                        "args": {
                            "filepath": "sample.py",
                            "old_text": "return 'hi'",
                            "new_text": "return 'broken(",
                        },
                    }
                ),
                # Valid surgical patch
                json.dumps(
                    {
                        "thought": "Valid surgical patch",
                        "tool": "patch_file",
                        "args": {
                            "filepath": "sample.py",
                            "old_text": "return 'hi'",
                            "new_text": "return 'patched'",
                        },
                    }
                ),
                "Patched sample.py cleanly.",
            ]
        )

        events = []
        permissions = []

        def on_perm(req):
            permissions.append(req)
            # Approve planned edits upfront on the plan dialog
            return "yes_always"

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Update sample.py greeting",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=on_perm,
        )

        self.assertIn("READ_BEFORE_EDIT_REQUIRED", events)
        self.assertIn("PHASE_5_VERIFY", events)
        self.assertEqual(len(permissions), 1)  # Batch plan approval covered patch_file!
        self.assertEqual(reply, "Patched sample.py cleanly.")
        self.assertIn("patched", (self.workspace / "sample.py").read_text(encoding="utf-8"))

    def test_loop_guard_catches_repeated_call(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Check missing file",
                        "needs_clarification": False,
                        "required_tools": ["read_file"],
                        "plan_steps": ["Read missing.py"],
                    }
                ),
                json.dumps({"thought": "Try read", "tool": "read_file", "args": {"filepath": "missing.py"}}),
                json.dumps({"thought": "Retry exact same read", "tool": "read_file", "args": {"filepath": "missing.py"}}),
                "File missing.py does not exist.",
            ]
        )

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task("Check missing.py")
        self.assertIn("does not exist", reply)
        # Verify LOOP_GUARD message was sent back to model
        last_user_msg = engine.calls[-1][-1]["content"]
        self.assertIn("LOOP_GUARD", last_user_msg)

    def test_no_silent_command_auto_approval(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Run echo command",
                        "needs_clarification": False,
                        "required_tools": ["run_command"],
                        "plan_steps": ["Run command"],
                    }
                ),
                json.dumps({"thought": "Run unapproved command", "tool": "run_command", "args": {"command": "echo hi"}}),
                "Command was not allowed.",
            ]
        )

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        agent.execute_task("Say hi via shell", permission_callback=None)

        ops = json.loads((self.workspace / "allowed_operations.json").read_text(encoding="utf-8"))
        self.assertNotIn("echo", ops["allowed_commands_prefix"])

    def test_backtick_json_repair_and_action_enforcement(self):
        # Simulates 3B model first printing a tutorial, then emitting JSON with JS backticks
        backtick_tool_call = (
            '```json\n{\n'
            '  "thought": "Create Java file",\n'
            '  "tool": "create_file",\n'
            '  "args": {\n'
            '    "filepath": "AddNumbers.java",\n'
            '    "content": `\npublic class AddNumbers {\n    public static void main(String[] args) {}\n}\n`\n'
            '  }\n}\n```'
        )
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Create AddNumbers.java",
                        "needs_clarification": False,
                        "required_tools": ["create_file"],
                        "plan_steps": ["Create AddNumbers.java"],
                    }
                ),
                # Step 1: Model tries to print a manual tutorial instead of calling create_file
                "1. Open Notepad\n2. Write Java code\n3. Save as AddNumbers.java",
                # Step 2: After ACTION_REQUIRED nudge, model emits backtick JSON
                backtick_tool_call,
                "Created AddNumbers.java successfully.",
            ]
        )

        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Create a notepad file and write Java code to add two numbers",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=lambda req: "yes_always",
        )

        self.assertIn("ACTION_ENFORCED", events)
        self.assertTrue((self.workspace / "AddNumbers.java").exists())
        self.assertIn("AddNumbers", (self.workspace / "AddNumbers.java").read_text(encoding="utf-8"))
        self.assertIn("Created AddNumbers.java", reply)

    def test_self_improver_persists_rules_and_injects_into_next_run(self):
        agent = AutonomousAgent(FakeEngine([]), self.mem, workspace_path=self.workspace)
        rule = agent.improver.learn_from_user_feedback(
            original_goal="hi",
            previous_reply="Hello! How can I assist you?",
            feedback="you have to say hi jan ! waht can i do for you",
        )
        agent.improver.mark_correction_verified("hi", "Hi jan! What can I do for you?")

        rules = self.mem.get_user_rules()
        self.assertTrue(len(rules) >= 1)
        self.assertIn("hi jan", rule.lower())
        self.assertIsNotNone(self.mem.get_profile("greeting_style"))

        # Next run should inject MANDATORY USER RULES into the model's system prompt
        next_engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Greet user",
                        "needs_clarification": False,
                        "required_tools": [],
                        "plan_steps": ["Greet user according to saved rule"],
                    }
                ),
                "Hi jan! What can I do for you?",
            ]
        )
        agent2 = AutonomousAgent(next_engine, self.mem, workspace_path=self.workspace)
        reply = agent2.execute_task("hi")

        self.assertEqual(reply, "Hi jan! What can I do for you?")
        phase4_system_prompt = next_engine.calls[-1][0]["content"]
        self.assertIn("MANDATORY USER RULES", phase4_system_prompt)
        self.assertIn("hi jan", phase4_system_prompt.lower())

    def test_launch_app_requires_permission_and_blocks_traversal(self):
        ts = ToolSystem(workspace_path=self.workspace)
        blocked = ts.launch_app("notepad.exe", "../outside.txt")
        self.assertFalse(blocked["success"])
        self.assertIn("ACCESS_DENIED", blocked["error"])

        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Launch app on sample.py",
                        "needs_clarification": False,
                        "required_tools": ["launch_app"],
                        "plan_steps": ["Launch app"],
                    }
                ),
                json.dumps(
                    {
                        "thought": "Open sample.py in viewer",
                        "tool": "launch_app",
                        "args": {"app_name": "notepad.exe", "target": "sample.py"},
                    }
                ),
                "App launch denied.",
            ]
        )

        permissions = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Open sample.py in app",
            permission_callback=lambda req: permissions.append(req) or ("yes_once" if req.get("type") == "plan" else "no"),
        )
        self.assertEqual(len(permissions), 2)
        self.assertEqual(permissions[1]["tool"], "launch_app")
        self.assertIn("denied", reply.lower())

    def test_tool_none_sentinel_cleaned_and_create_file_enforced_after_premature_run(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Create greet.py and run it",
                        "needs_clarification": False,
                        "required_tools": ["create_file", "run_command"],
                        "plan_steps": ["Create greet.py", "Run greet.py"],
                    }
                ),
                # Premature run_command before create_file
                json.dumps({"thought": "Run greet.py", "tool": "run_command", "args": {"command": "python greet.py"}}),
                # Model tries to quit without creating greet.py
                "Could not find greet.py.",
                # After ACTION_REQUIRED nudge, model creates greet.py
                json.dumps(
                    {
                        "thought": "Create greet.py first",
                        "tool": "create_file",
                        "args": {"filepath": "greet.py", "content": "print('hi')\n"},
                    }
                ),
                # Model emits sentinel {"tool": "None", "thought": "..."}
                json.dumps({"thought": "Created greet.py successfully.", "tool": "None", "args": {}}),
            ]
        )

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task("Create greet.py and run it", permission_callback=lambda req: "yes_always")

        self.assertTrue((self.workspace / "greet.py").exists())
        self.assertEqual(reply, "Created greet.py successfully.")

    def test_grep_text_chunked_read_pruning_and_multi_ecosystem_analyze(self):
        # Create ignored build/cache dirs that must be skipped
        (self.workspace / "build").mkdir()
        (self.workspace / "build" / "generated.dart").write_text("SECRET_TOKEN = 1\n", encoding="utf-8")
        (self.workspace / "node_modules").mkdir()
        (self.workspace / "node_modules" / "pkg.js").write_text("SECRET_TOKEN = 2\n", encoding="utf-8")

        # Create multi-ecosystem files (Android/Kotlin/Gradle + Flutter/Dart)
        (self.workspace / "app").mkdir()
        (self.workspace / "app" / "build.gradle.kts").write_text("plugins { id(\"com.android.application\") }\n", encoding="utf-8")
        (self.workspace / "pubspec.yaml").write_text("name: demo_app\n", encoding="utf-8")
        (self.workspace / "notes.txt").write_text("line1\nline2\nMATCH_HERE\nline4\n", encoding="utf-8")

        ts = ToolSystem(workspace_path=self.workspace)
        listed = ts.list_files(max_depth=2)["files"]
        self.assertNotIn("build/", listed)
        self.assertNotIn("node_modules/", listed)

        grep_res = ts.grep_text("MATCH_HERE")
        self.assertEqual(len(grep_res["matches"]), 1)
        self.assertEqual(grep_res["matches"][0]["file"], "notes.txt")
        self.assertEqual(grep_res["matches"][0]["line"], 3)

        # Single-file subpath + literal parens fallback in grep_text
        single_grep = ts.grep_text("def hello():", subpath="sample.py")
        self.assertEqual(len(single_grep["matches"]), 1)
        self.assertEqual(single_grep["matches"][0]["file"], "sample.py")

        # Ignored dirs should not be searched by grep_text
        ignored_grep = ts.grep_text("SECRET_TOKEN")
        self.assertEqual(ignored_grep["matches"], [])

        chunk = ts.read_file("notes.txt", start_line=2, end_line=3)
        self.assertEqual(chunk["content"], "line2\nMATCH_HERE")
        self.assertEqual(chunk["total_lines"], 4)

        analysis = ts.analyze_project()
        self.assertIn("Flutter / Dart", analysis["frameworks"])
        self.assertIn("Gradle Kotlin DSL / Android", analysis["frameworks"])
        self.assertIn("Kotlin", analysis["languages"])

    def test_unknown_tool_rejected_and_recovers(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Analyze sample.py",
                        "needs_clarification": False,
                        "required_tools": ["read_file"],
                        "plan_steps": ["Read sample.py", "Explain it"],
                    }
                ),
                # Model hallucinates non-existent 'analyze_file' tool
                json.dumps({"thought": "Analyze file", "tool": "analyze_file", "args": {"filepath": "sample.py"}}),
                # After INVALID_TOOL nudge, model uses valid 'read_file'
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                "sample.py returns 'hi' from hello().",
            ]
        )

        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Analyze sample.py",
            event_callback=lambda et, msg: events.append(et),
        )

        self.assertIn("INVALID_TOOL", events)
        self.assertIn("hello()", reply)
        self.assertNotIn("analyze_file", reply)

    def test_collect_tools_retains_patch_and_edit_for_update_intent(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Update sample.py greeting",
                        "needs_clarification": False,
                        # Phase 1 accidentally omitted patch_file/edit_file
                        "required_tools": ["read_file"],
                        "plan_steps": ["Read sample.py", "Update greeting"],
                    }
                ),
            ]
        )
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        intent_data = agent._understand_intent("Update sample.py to return bye")
        collected = agent._collect_tools(intent_data)

        self.assertIn("patch_file", collected)
        self.assertIn("edit_file", collected)
        self.assertIn("grep_text", collected)

    def test_explicit_read_only_and_summary_stay_in_discussion_mode(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Inspect sample.py and explain how to fix bugs without modifying files",
                        "needs_clarification": False,
                        "required_tools": ["read_file", "patch_file"],
                        "plan_steps": ["Read sample.py", "Explain fixes"],
                    }
                ),
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                "No edits made; here is how to fix sample.py.",
            ]
        )
        permissions = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Inspect sample.py, check for bugs, and explain how to fix them without modifying files.",
            permission_callback=lambda req: permissions.append(req) or "no",
        )
        self.assertEqual(permissions, [])
        self.assertIn("fix sample.py", reply)

    def test_inspection_required_nudges_before_asking_user_for_file(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Inspect sample.py for bugs",
                        "needs_clarification": False,
                        "required_tools": ["read_file"],
                        "plan_steps": ["Read sample.py", "Report bugs"],
                    }
                ),
                # Model tries to ask user to paste file contents instead of calling read_file
                "Please share the contents of sample.py so I can review it.",
                # After INSPECTION_REQUIRED nudge, model calls read_file
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                "Inspected sample.py: hello() looks clean.",
            ]
        )
        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Inspect sample.py and find bugs",
            event_callback=lambda et, msg: events.append(et),
        )
        self.assertIn("INSPECTION_REQUIRED", events)
        self.assertIn("hello()", reply)

    def test_non_consecutive_repeated_read_triggers_loop_guard(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Check sample.py",
                        "needs_clarification": False,
                        "required_tools": ["read_file", "grep_text"],
                        "plan_steps": ["Read sample.py"],
                    }
                ),
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                json.dumps({"thought": "Search hello", "tool": "grep_text", "args": {"pattern": "hello"}}),
                # Non-consecutive repeat of exact same read_file call
                json.dumps({"thought": "Read sample.py again", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                "Done checking sample.py.",
            ]
        )
        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Inspect sample.py",
            event_callback=lambda et, msg: events.append(et),
        )
        self.assertIn("LOOP_GUARD", events)
        self.assertIn("Done checking sample.py", reply)

    def test_run_tests_requires_permission_and_hot_loads_synthesized_tool(self):
        # 1) run_tests must be blocked when no permission handler is available
        engine_blocked = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Run project tests",
                        "needs_clarification": False,
                        "required_tools": ["run_tests"],
                        "plan_steps": ["Run tests"],
                    }
                ),
                json.dumps({"thought": "Run tests", "tool": "run_tests", "args": {"test_command": "auto"}}),
                "Tests blocked without permission.",
            ]
        )
        events = []
        agent = AutonomousAgent(engine_blocked, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Run unit tests",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=None,
        )
        self.assertIn("PERMISSION_DENIED", events)
        self.assertIn("blocked", reply.lower())

        # 2) synthesize_tool saves inside tools/, blocks traversal, hot-loads mid-task, and persists on restart
        blocked_synth = agent.learner.synthesize_new_tool("../escape.py", "def bad(): pass\n")
        self.assertFalse(blocked_synth["success"])
        self.assertIn("ACCESS_DENIED", blocked_synth["error"])

        tool_code = (
            "def reverse_text(text: str):\n"
            "    \"\"\"Reverses a string.\"\"\"\n"
            "    return {'reversed': text[::-1]}\n"
        )
        engine_synth = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Synthesize and invoke reverse_text tool",
                        "needs_clarification": False,
                        "required_tools": ["synthesize_tool"],
                        "plan_steps": ["Synthesize reverse_text", "Call reverse_text"],
                    }
                ),
                json.dumps(
                    {
                        "thought": "Create reverse_text tool",
                        "tool": "synthesize_tool",
                        "args": {"tool_filename": "str_tools.py", "python_code": tool_code},
                    }
                ),
                json.dumps(
                    {
                        "thought": "Call newly hot-loaded reverse_text tool",
                        "tool": "reverse_text",
                        "args": {"text": "arora"},
                    }
                ),
                "Reversed result is arora -> arora[::-1] = arora.",
            ]
        )
        events2 = []
        agent2 = AutonomousAgent(engine_synth, self.mem, workspace_path=self.workspace)
        reply2 = agent2.execute_task(
            "Synthesize a string reverser plugin and test it on 'arora'",
            event_callback=lambda et, msg: events2.append(et),
            permission_callback=lambda req: "yes_always",
        )
        self.assertIn("TOOL_REGISTERED", events2)
        self.assertIn("reverse_text", agent2.registry)
        self.assertTrue((self.workspace / "tools" / "str_tools.py").exists())
        self.assertEqual(agent2.registry["reverse_text"]("hello")["reversed"], "olleh")

        # Adding a second tool to the same file preserves reverse_text via AST merge
        second_res = agent2.learner.synthesize_new_tool(
            "str_tools.py",
            "def shout_text(text: str):\n    return reverse_text(text)['reversed'].upper()\n",
        )
        self.assertTrue(second_res["success"])

        # Persists on fresh AutonomousAgent startup with BOTH functions working together
        agent3 = AutonomousAgent(FakeEngine([]), self.mem, workspace_path=self.workspace)
        self.assertIn("reverse_text", agent3.registry)
        self.assertIn("shout_text", agent3.registry)
        self.assertEqual(agent3.registry["shout_text"]("abc"), "CBA")
        self.assertIn("Reversed", reply2)

    def test_phase5_verifies_json_syntax_and_catches_invalid_json(self):
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Create data.json",
                        "needs_clarification": False,
                        "required_tools": ["create_file"],
                        "plan_steps": ["Create data.json"],
                    }
                ),
                json.dumps(
                    {
                        "thought": "Write malformed JSON first",
                        "tool": "create_file",
                        "args": {"filepath": "data.json", "content": "{bad json"},
                    }
                ),
                "Created data.json.",
                json.dumps(
                    {
                        "thought": "Fix data.json",
                        "tool": "create_file",
                        "args": {"filepath": "data.json", "content": "{\"ok\": true}\n"},
                    }
                ),
                "Fixed data.json.",
            ]
        )
        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "Create data.json",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=lambda req: "yes_always",
        )
        self.assertIn("PHASE_5_VERIFY_FAILED", events)
        self.assertIn("PHASE_5_VERIFY", events)
        self.assertEqual(json.loads((self.workspace / "data.json").read_text(encoding="utf-8"))["ok"], True)
        self.assertIn("Fixed data.json", reply)

    def test_rerun_tests_allowed_after_patch_and_dynamic_tool_workspace_paths(self):
        # 1) Dynamic tool path resolution works inside workspace and blocks traversal
        (self.workspace / "tools").mkdir(exist_ok=True)
        (self.workspace / "tools" / "reader.py").write_text(
            "def count_chars(filepath: str):\n"
            "    with open(filepath, 'r', encoding='utf-8') as f:\n"
            "        return {'chars': len(f.read())}\n",
            encoding="utf-8",
        )
        (self.workspace / "hello.txt").write_text("abcde", encoding="utf-8")
        agent = AutonomousAgent(FakeEngine([]), self.mem, workspace_path=self.workspace)
        self.assertEqual(agent.registry["count_chars"](filepath="hello.txt")["chars"], 5)
        blocked = agent.registry["count_chars"](filepath="../escape.txt")
        self.assertIn("ACCESS_DENIED", blocked["error"])

        # 2) run_tests can be re-run after patch_file without LOOP_GUARD blocking
        (self.workspace / "test_sample.py").write_text(
            "import unittest\nfrom sample import hello\n\n"
            "class T(unittest.TestCase):\n"
            "    def test_h(self):\n"
            "        self.assertEqual(hello(), 'fixed')\n",
            encoding="utf-8",
        )
        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Fix sample.py and re-run tests",
                        "needs_clarification": False,
                        "required_tools": ["run_tests", "read_file", "patch_file"],
                        "plan_steps": ["Run tests", "Read sample.py", "Patch sample.py", "Re-run tests"],
                    }
                ),
                json.dumps({"thought": "Run tests", "tool": "run_tests", "args": {}}),
                json.dumps({"thought": "Read sample.py", "tool": "read_file", "args": {"filepath": "sample.py"}}),
                json.dumps(
                    {
                        "thought": "Patch sample.py",
                        "tool": "patch_file",
                        "args": {"filepath": "sample.py", "old_text": "return 'hi'", "new_text": "return 'fixed'"},
                    }
                ),
                # Re-running exact same run_tests({}) AFTER patch_file must NOT be blocked by LOOP_GUARD!
                json.dumps({"thought": "Re-run tests", "tool": "run_tests", "args": {}}),
                "Fixed sample.py and all tests pass.",
            ]
        )
        events = []
        agent2 = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent2.execute_task(
            "Fix failing tests in sample.py",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=lambda req: "yes_always",
        )
        self.assertNotIn("LOOP_GUARD", events)
        self.assertIn("all tests pass", reply)
        self.assertEqual(agent2.healer.run_tests_and_diagnose("auto")["success"], True)

    def test_launch_app_resolves_non_path_app_and_urls_and_handles_missing_apps(self):
        ts = ToolSystem(workspace_path=self.workspace)

        # Create a fake executable outside workspace (inside a temp program dir) to verify resolution & Popen
        fake_exe = self.workspace / "FakeChrome" / "chrome.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_text("MZ", encoding="utf-8")

        with mock.patch("tool_system.shutil.which", return_value=None), \
             mock.patch.object(ts, "_resolve_app_executable", return_value=str(fake_exe)), \
             mock.patch("tool_system.subprocess.Popen") as mock_popen:
            res = ts.launch_app("chrome", "https://www.youtube.com/results?search_query=music")
            self.assertTrue(res["success"])
            mock_popen.assert_called_once()
            called_cmd = mock_popen.call_args[0][0]
            self.assertEqual(called_cmd, [str(fake_exe), "https://www.youtube.com/results?search_query=music"])

        # Default browser fallback for URLs
        with mock.patch("tool_system.webbrowser.open") as mock_wb:
            res_wb = ts.launch_app("browser", "https://example.com")
            self.assertTrue(res_wb["success"])
            mock_wb.assert_called_once_with("https://example.com")

        # Rejects Python code passed as target cleanly
        bad_target = ts.launch_app("python", "webbrowser.open('https://example.com')")
        self.assertFalse(bad_target["success"])
        self.assertIn("Target file not found", bad_target["error"])

        # Missing app returns clean actionable error without crashing
        with mock.patch.object(ts, "_resolve_app_executable", return_value=None):
            missing = ts.launch_app("definitely_nonexistent_app_xyz")
            self.assertFalse(missing["success"])
            self.assertIn("could not be located", missing["error"])

    def test_max_steps_records_failure_not_success_and_discussion_greeting_has_no_file_tools(self):
        # Simple greeting in discussion mode should not clutter collected_tools with file inspection tools
        greet_engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "discussion",
                        "intent": "Greet user",
                        "needs_clarification": False,
                        "required_tools": [],
                        "plan_steps": ["Greet user"],
                    }
                ),
                "Hello! How can I help?",
            ]
        )
        events = []
        agent = AutonomousAgent(greet_engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task("hi", event_callback=lambda et, msg: events.append(et))
        self.assertEqual(reply, "Hello! How can I help?")
        self.assertNotIn("Available Tools:", greet_engine.calls[-1][0]["content"])

        # Exhausting max_steps must record failure (not success)
        loop_engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Do something",
                        "needs_clarification": False,
                        "required_tools": ["list_files"],
                        "plan_steps": ["List files"],
                    }
                ),
                json.dumps({"thought": "invalid", "tool": "nonexistent_tool_1", "args": {}}),
            ]
        )
        agent2 = AutonomousAgent(loop_engine, self.mem, workspace_path=self.workspace)
        max_reply = agent2.execute_task("Do something", max_steps=1)
        self.assertIn("maximum reasoning steps", max_reply)
        facts = [f["content"] for f in self.mem.get_facts(min_importance=1) if f["category"] == "self_improvement"]
        self.assertFalse(any("Successful task execution: Do something" in f for f in facts))

    def test_natural_self_upgrade_phrase_collects_synthesize_tool_and_caches_loop_guard(self):
        (self.workspace / "sub").mkdir(exist_ok=True)
        (self.workspace / "sub" / "a.txt").write_text("hi", encoding="utf-8")

        engine = FakeEngine(
            [
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Upgrade self to hash files",
                        "needs_clarification": False,
                        # Phase 1 omitted synthesize_tool
                        "required_tools": ["list_files"],
                        "plan_steps": ["Upgrade self"],
                    }
                ),
                json.dumps({"thought": "Read with backslash", "tool": "read_file", "args": {"filepath": "sub\\a.txt"}}),
                # Same file with forward slash must trigger LOOP_GUARD with cached preview
                json.dumps({"thought": "Read with forward slash", "tool": "read_file", "args": {"filepath": "sub/a.txt"}}),
                json.dumps(
                    {
                        "thought": "Synthesize sha tool",
                        "tool": "synthesize_tool",
                        "args": {
                            "tool_filename": "hash_tools.py",
                            "python_code": "import hashlib\ndef sha_txt(text: str):\n    return hashlib.sha256(text.encode()).hexdigest()\n",
                        },
                    }
                ),
                "Added sha_txt tool.",
            ]
        )
        events = []
        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)
        reply = agent.execute_task(
            "You do not currently have hashing — improve yourself to add this capability.",
            event_callback=lambda et, msg: events.append(et),
            permission_callback=lambda req: "yes_always",
        )
        self.assertIn("LOOP_GUARD", events)
        self.assertIn("TOOL_REGISTERED", events)
        self.assertIn("sha_txt", agent.registry)
        self.assertIn("Added sha_txt", reply)
        # Verify LOOP_GUARD included cached result from first read
        self.assertTrue(any("Already obtained earlier" in m["content"] for m in engine.calls[-1]))

        # Verify Python None/True/False literals inside tool JSON are repaired cleanly
        parsed_py_json = AutonomousAgent._extract_json_object(
            '{"tool": "read_file", "args": {"filepath": "sub/a.txt", "start_line": 1, "end_line": None, "flag": True}}'
        )
        self.assertIsNotNone(parsed_py_json)
        self.assertIsNone(parsed_py_json["args"]["end_line"])
        self.assertTrue(parsed_py_json["args"]["flag"])

        # Verify raw multiline string literals (strict=False JSON) parse cleanly
        multiline_json = '{\n  "tool": "synthesize_tool",\n  "args": {\n    "tool_filename": "m.py",\n    "python_code": "def f():\n    return 1"\n  }\n}'
        parsed_ml = AutonomousAgent._extract_json_object(multiline_json)
        self.assertIsNotNone(parsed_ml)
        self.assertEqual(parsed_ml["tool"], "synthesize_tool")
        self.assertIn("def f():", parsed_ml["args"]["python_code"])

    def test_peer_bridge_two_way_dialogue_rule_learning_and_self_upgrade(self):
        engine = FakeEngine(
            [
                # Round 1: Arora composes prompt for Antigravity
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Compose collaboration prompt for Antigravity",
                        "needs_clarification": False,
                        "required_tools": ["compose_peer_prompt"],
                        "plan_steps": ["Compose peer prompt"],
                    }
                ),
                json.dumps(
                    {
                        "thought": "Draft prompt for Antigravity",
                        "tool": "compose_peer_prompt",
                        "args": {
                            "goal": "Improve cross-environment resilience",
                            "blockers": "Need a health check tool",
                        },
                    }
                ),
                "Saved prompt for Antigravity in peer_prompt.md.",
                # Round 1 Follow-up: Arora implements Antigravity's NEXT_ACTION
                json.dumps(
                    {
                        "mode": "action",
                        "intent": "Build env_check tool requested by Antigravity",
                        "needs_clarification": False,
                        "required_tools": ["synthesize_tool"],
                        "plan_steps": ["Synthesize env_check tool"],
                    }
                ),
                json.dumps(
                    {
                        "thought": "Create env_check tool",
                        "tool": "synthesize_tool",
                        "args": {
                            "tool_filename": "env_tools.py",
                            "python_code": "import sys\ndef env_check():\n    return {'python': sys.version.split()[0]}\n",
                        },
                    }
                ),
                "Created and verified env_check tool.",
            ]
        )

        agent = AutonomousAgent(engine, self.mem, workspace_path=self.workspace)

        def fake_antigravity(prompt_text):
            self.assertIn("Peer AI Collaboration Prompt from Arora -> Antigravity", prompt_text)
            return (
                "Great environment summary!\n"
                "RULE: Always run compile or health verification before concluding.\n"
                "NEXT_ACTION: Synthesize an env_check() tool in tools/env_tools.py returning Python version.\n"
            )

        session = agent.peer.run_peer_dialogue(
            agent=agent,
            initial_goal="Cross-environment resilience",
            peer_responder=fake_antigravity,
            peer_name="Antigravity",
            max_rounds=1,
            permission_callback=lambda req: "yes_always",
        )

        self.assertEqual(session["rounds"], 1)
        self.assertTrue((self.workspace / "peer_prompt.md").exists())
        self.assertTrue((self.workspace / "peer_dialogue.jsonl").exists())
        self.assertIn("env_check", agent.registry)
        self.assertIn("python", agent.registry["env_check"]())

        rules = [r["content"] for r in self.mem.get_user_rules(limit=20)]
        self.assertTrue(any("Always run compile or health verification" in r for r in rules))
        history = agent.peer.read_peer_dialogue(limit=10)
        self.assertEqual(history["total"], 2)


if __name__ == "__main__":
    unittest.main()
