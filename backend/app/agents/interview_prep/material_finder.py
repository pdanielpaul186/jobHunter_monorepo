from app import constants as C


from typing import Dict, Any, List


CURATED_BY_SKILL: Dict[str, List[Dict[str, Any]]] = {
    "python": [
        {
            "skill": "Python",
            "type": "course",
            "url": "https://www.coursera.org/learn/python",
            "title": "Python for Everybody",
            "difficulty": "beginner",
            "estimated_hours": 40,
            "provider": "Coursera",
        },
        {
            "skill": "Python",
            "type": "practice",
            "url": "https://leetcode.com/tag/array/",
            "title": "LeetCode Practice",
            "difficulty": "intermediate",
            "estimated_hours": 20,
            "provider": "LeetCode",
        },
    ],
    "system design": [
        {
            "skill": "System Design",
            "type": "course",
            "url": "https://www.educative.io/courses/grokking-the-system-design-interview",
            "title": "Grokking System Design",
            "difficulty": "intermediate",
            "estimated_hours": 30,
            "provider": "Educative",
        },
        {
            "skill": "System Design",
            "type": "article",
            "url": "https://github.com/donnemartin/system-design-primer",
            "title": "System Design Primer",
            "difficulty": "intermediate",
            "estimated_hours": 20,
            "provider": "GitHub",
        },
    ],
}


def find_resources(gap_skills: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for skill in gap_skills:
        key = str(skill).lower()
        matched = False
        for k, lst in CURATED_BY_SKILL.items():
            if k in key or key in k:
                out.extend(lst)
                matched = True
                break
        if not matched:
            out.append(
                {
                    "skill": skill,
                    "type": "course",
                    "url": f"https://www.google.com/search?q={skill.replace(' ', '+')}+tutorial",
                    "title": f"{skill} Tutorial",
                    "difficulty": "intermediate",
                    "estimated_hours": 15,
                    "provider": "Search",
                }
            )
    return out
