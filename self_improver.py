import datetime
import json
import re


class SelfImprover:
    def __init__(self, memory_manager, model_engine=None):
        self.memory = memory_manager
        self.engine = model_engine

    def record_outcome(self, task_description, success, error_message=None):
        """Records task execution outcome to learn from successes and failures."""
        if success:
            self.memory.add_fact("self_improvement", f"Successful task execution: {task_description}", importance=3)
        else:
            self.memory.add_bug_fix(
                error_signature=error_message or "Unknown Task Error",
                cause=f"Failed during task: {task_description}",
                solution="Requires instruction or tool refinement.",
                verified=False,
            )

    def _distill_rule(self, original_goal, previous_reply, feedback):
        """Converts user rejection feedback into a crisp, reusable permanent rule."""
        fb_clean = feedback.strip()
        goal_clean = original_goal.strip()

        # Heuristic extraction for common patterns (greetings, notepad/file tasks, permissions)
        fb_lower = fb_clean.lower()
        if any(kw in fb_lower for kw in ("say ", "greet", "hello", "hi ")):
            # Extract quoted or direct phrase after "say"
            m = re.search(r"(?:say|reply)\s+['\"]?(.+?)['\"]?$", fb_clean, re.IGNORECASE)
            if m:
                phrase = m.group(1).strip()
                self.memory.set_profile("greeting_style", phrase)
                return f"When user says '{goal_clean}', always reply: '{phrase}'"

        if any(kw in fb_lower for kw in ("notepad", "write in that file", "create this file", "create the file", "open ", "launch ", "run ")):
            return (
                "When user asks to create/write a file, launch any app, or run a tool, ALWAYS execute the real tools "
                "(`create_file`, `patch_file`, `launch_app`, `run_command`) after getting user permission — "
                "NEVER only print manual instructions."
            )

        if self.engine:
            try:
                prompt = (
                    "Convert this user correction into ONE concise, permanent rule for an AI assistant.\n"
                    'Respond ONLY with JSON: {"rule": "...", "profile_key": "", "profile_value": ""}\n'
                )
                messages = [
                    {"role": "system", "content": prompt},
                    {
                        "role": "user",
                        "content": f"Goal: {goal_clean}\nPrevious Reply: {previous_reply[:300]}\nUser Correction: {fb_clean}",
                    },
                ]
                raw = self.engine.generate_chat_response(messages)
                match = re.search(r"\{.*\}", raw, re.DOTALL)
                if match:
                    data = json.loads(match.group(0))
                    if data.get("profile_key") and data.get("profile_value"):
                        self.memory.set_profile(str(data["profile_key"]), str(data["profile_value"]))
                    if data.get("rule"):
                        return str(data["rule"]).strip()
            except Exception:
                pass

        return f"For '{goal_clean}': {fb_clean}"

    def learn_from_user_feedback(self, original_goal, previous_reply, feedback):
        """Immediately updates permanent memory (user_rule + bugs_and_fixes) when user rejects an output."""
        rule_text = self._distill_rule(original_goal, previous_reply, feedback)
        self.memory.add_or_update_rule(rule_text, importance=5)
        self.memory.add_bug_fix(
            error_signature=original_goal,
            cause=f"User rejected previous output. Feedback: {feedback}",
            solution=rule_text,
            verified=False,
        )
        return rule_text

    def mark_correction_verified(self, original_goal, approved_reply):
        """Marks a prior correction as verified in memory once the user approves the retry."""
        self.memory.verify_bug_fix(original_goal, solution=approved_reply[:500])
        self.memory.add_fact(
            "successful_task",
            f"Goal: {original_goal} | Verified Outcome: {approved_reply[:300]}",
            importance=4,
        )

    def suggest_improvement(self, error_context):
        """Analyzes failures and suggests instruction or skill upgrades."""
        return f"Suggested improvement based on error context '{error_context}': Add a new verification step or specialized tool."
