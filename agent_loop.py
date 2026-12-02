import json
from tool_system import ToolSystem
from skill_manager import SkillManager
from memory_manager import MemoryManager
from model_engine import ModelEngine

class AgentLoop:
    def __init__(self, config, memory_manager, model_engine, tool_system):
        self.config = config
        self.memory = memory_manager
        self.engine = model_engine
        self.tools = tool_system
        self.skills = SkillManager()

    def run_task(self, user_goal):
        print(f"\n[Agent] Analyzing goal: '{user_goal}'...")

        # 1. Register task in memory
        task_id = self.memory.add_task(user_goal)

        # 2. Find relevant skills
        relevant_skills = self.skills.find_relevant_skills(user_goal)
        skill_context = "\n".join(relevant_skills)

        # 3. Gather project overview
        project_info = self.tools.analyze_project()

        # 4. Formulate agent prompt
        system_prompt = f"""You are Arora, an autonomous AI coding agent.
You have access to project tools and skills.
Project Overview: {json.dumps(project_info)}

Relevant Skills:
{skill_context}

Execute the user task step by step. If you need to inspect files, use tool outputs.
"""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Task: {user_goal}"}
        ]

        try:
            response = self.engine.generate_chat_response(messages)
            self.memory.complete_task(task_id)
            return response
        except Exception as e:
            return f"Agent execution failed: {e}"
