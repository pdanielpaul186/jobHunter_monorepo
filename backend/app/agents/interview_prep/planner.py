from app import constants as C


from typing import Dict, Any, List


def build_study_plan(
    gap_skills: List[str],
    resources: List[Dict[str, Any]],
    hours_per_week: int = C.DEFAULT_HOURS_PER_WEEK,
) -> List[Dict[str, Any]]:
    from app.utils.skills import normalize_skills

    skills = normalize_skills(gap_skills)
    if not skills:
        return []
    weeks: List[Dict[str, Any]] = []
    week_no = 1
    idx = 0
    while idx < len(skills):
        focus = skills[idx : idx + C.SKILLS_PER_WEEK]
        batch_resources = [r for r in resources if r.get("skill") in focus][:4]
        est = (
            sum(r.get("estimated_hours", 5) for r in batch_resources) or hours_per_week
        )
        est = min(est, hours_per_week * 2)
        weeks.append(
            {
                "week": week_no,
                "focus_skills": focus,
                "resources": batch_resources,
                "milestones": [f"Complete {s} fundamentals" for s in focus],
                "estimated_hours": est,
            }
        )
        idx += C.SKILLS_PER_WEEK
        week_no += 1
        if week_no > C.MAX_PLAN_WEEKS:
            break
    return weeks
