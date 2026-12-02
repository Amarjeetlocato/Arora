import pathlib

class SkillManager:
    def __init__(self, skills_dir="skills"):
        self.skills_dir = pathlib.Path(__file__).resolve().parent / skills_dir

    def list_skills(self):
        if not self.skills_dir.exists():
            return []
        return [f.stem for f in self.skills_dir.glob("*.md")]

    def get_skill_content(self, skill_name):
        target = self.skills_dir / f"{skill_name.lower()}.md"
        if target.exists() and target.is_file():
            return target.read_text(encoding='utf-8')
        return None

    def find_relevant_skills(self, query):
        q = query.lower()
        relevant = []
        for skill in self.list_skills():
            if skill in q or (skill == "flutter" and "dart" in q) or (skill == "spring_boot" and "java" in q) or (skill == "kubernetes" and "gitops" in q):
                content = self.get_skill_content(skill)
                if content:
                    relevant.append(content)
        return relevant
