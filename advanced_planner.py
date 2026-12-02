import json
import pathlib
import datetime

class AdvancedPlanner:
    def __init__(self, state_file="task_state.json"):
        self.state_file = pathlib.Path(state_file)

    def create_plan(self, goal):
        """Decomposes a high-level goal into structured sequential steps."""
        # Heuristic planning decomposition for coding tasks
        steps = [
            {"step_id": 1, "action": "Analyze project structure and relevant files", "status": "pending"},
            {"step_id": 2, "action": "Inspect code symbols and dependencies", "status": "pending"},
            {"step_id": 3, "action": "Formulate implementation or bug fix strategy", "status": "pending"},
            {"step_id": 4, "action": "Execute code changes and verify tests", "status": "pending"}
        ]
        plan = {
            "goal": goal,
            "created_at": datetime.datetime.now().isoformat(),
            "steps": steps,
            "current_step": 1
        }
        self.save_state(plan)
        return plan

    def save_state(self, plan):
        self.state_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')

    def load_state(self):
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding='utf-8'))
            except Exception:
                return None
        return None

    def advance_step(self):
        plan = self.load_state()
        if not plan:
            return None
        curr = plan["current_step"]
        for step in plan["steps"]:
            if step["step_id"] == curr:
                step["status"] = "completed"
        if curr < len(plan["steps"]):
            plan["current_step"] = curr + 1
        self.save_state(plan)
        return plan
