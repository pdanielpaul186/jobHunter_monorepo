from typing import Dict, Any, List, Optional
from dataclasses import dataclass

from app.services.model_client import get_model_client
from app.config import get_settings
from app import constants as C

settings = get_settings()


@dataclass
class LearningResource:
    skill: str
    resource_type: str  # "course", "article", "video", "book", "practice"
    url: str
    title: str
    difficulty: str  # "beginner", "intermediate", "advanced"
    estimated_hours: float
    provider: Optional[str] = None


@dataclass
class StudyPlanWeek:
    week: int
    focus_skills: List[str]
    resources: List[LearningResource]
    milestones: List[str]
    estimated_hours: float


class InterviewPrepAnalyzer:
    """Analyze skill gaps and generate interview preparation materials."""

    CURATED_RESOURCES = {
        "python": [
            LearningResource(
                "Python",
                "course",
                "https://www.coursera.org/learn/python",
                "Python for Everybody",
                "beginner",
                40,
                "Coursera",
            ),
            LearningResource(
                "Python",
                "course",
                "https://www.udemy.com/course/complete-python-bootcamp/",
                "Complete Python Bootcamp",
                "beginner",
                30,
                "Udemy",
            ),
            LearningResource(
                "Python",
                "practice",
                "https://leetcode.com/tag/python/",
                "LeetCode Python Problems",
                "intermediate",
                20,
                "LeetCode",
            ),
        ],
        "javascript": [
            LearningResource(
                "JavaScript",
                "course",
                "https://javascript.info/",
                "Modern JavaScript Tutorial",
                "beginner",
                25,
                "javascript.info",
            ),
            LearningResource(
                "JavaScript",
                "course",
                "https://www.udemy.com/course/the-complete-javascript-course/",
                "Complete JavaScript Course",
                "beginner",
                35,
                "Udemy",
            ),
        ],
        "react": [
            LearningResource(
                "React",
                "course",
                "https://react.dev/learn",
                "Official React Tutorial",
                "beginner",
                15,
                "React.dev",
            ),
            LearningResource(
                "React",
                "course",
                "https://www.udemy.com/course/react-the-complete-guide-incl-redux/",
                "React Complete Guide",
                "intermediate",
                40,
                "Udemy",
            ),
        ],
        "node.js": [
            LearningResource(
                "Node.js",
                "course",
                "https://www.udemy.com/course/nodejs-the-complete-guide/",
                "Node.js Complete Guide",
                "intermediate",
                30,
                "Udemy",
            ),
        ],
        "sql": [
            LearningResource(
                "SQL",
                "course",
                "https://www.codecademy.com/learn/learn-sql",
                "Learn SQL",
                "beginner",
                15,
                "Codecademy",
            ),
            LearningResource(
                "SQL",
                "practice",
                "https://leetcode.com/tag/database/",
                "LeetCode Database",
                "intermediate",
                20,
                "LeetCode",
            ),
        ],
        "aws": [
            LearningResource(
                "AWS",
                "course",
                "https://www.coursera.org/professional-certificates/aws-cloud-technology-consultant",
                "AWS Cloud Technology Consultant",
                "intermediate",
                60,
                "Coursera",
            ),
            LearningResource(
                "AWS",
                "practice",
                "https://aws.amazon.com/training/digital/",
                "AWS Digital Training",
                "intermediate",
                40,
                "AWS",
            ),
        ],
        "docker": [
            LearningResource(
                "Docker",
                "course",
                "https://www.udemy.com/course/docker-and-kubernetes-the-complete-guide/",
                "Docker & Kubernetes",
                "intermediate",
                25,
                "Udemy",
            ),
        ],
        "kubernetes": [
            LearningResource(
                "Kubernetes",
                "course",
                "https://www.udemy.com/course/certified-kubernetes-administrator-with-practice-tests/",
                "CKA Course",
                "advanced",
                35,
                "Udemy",
            ),
        ],
        "machine learning": [
            LearningResource(
                "Machine Learning",
                "course",
                "https://www.coursera.org/learn/machine-learning",
                "Andrew Ng ML Course",
                "beginner",
                50,
                "Coursera",
            ),
            LearningResource(
                "Machine Learning",
                "course",
                "https://www.fast.ai/",
                "Practical Deep Learning",
                "intermediate",
                40,
                "fast.ai",
            ),
        ],
        "data science": [
            LearningResource(
                "Data Science",
                "course",
                "https://www.coursera.org/professional-certificates/ibm-data-science",
                "IBM Data Science",
                "beginner",
                80,
                "Coursera",
            ),
        ],
        "system design": [
            LearningResource(
                "System Design",
                "course",
                "https://www.educative.io/courses/grokking-the-system-design-interview",
                "Grokking System Design",
                "intermediate",
                30,
                "Educative",
            ),
            LearningResource(
                "System Design",
                "article",
                "https://github.com/donnemartin/system-design-primer",
                "System Design Primer",
                "intermediate",
                20,
                "GitHub",
            ),
        ],
        "algorithms": [
            LearningResource(
                "Algorithms",
                "course",
                "https://www.coursera.org/learn/algorithms-part1",
                "Algorithms Part 1",
                "intermediate",
                40,
                "Coursera",
            ),
            LearningResource(
                "Algorithms",
                "practice",
                "https://leetcode.com/",
                "LeetCode Practice",
                "intermediate",
                50,
                "LeetCode",
            ),
        ],
    }

    def __init__(self):
        self.model_client = get_model_client()

    async def analyze_gaps(
        self,
        user_skills: List[str],
        job_skills: List[str],
        matched_skills: List[str],
    ) -> List[str]:
        """Missing = required skills the user doesn't have (name match)."""
        from app.utils.skills import normalize_skills

        user_set = {s.lower() for s in normalize_skills(user_skills)}
        return [s for s in normalize_skills(job_skills) if s.lower() not in user_set]

    def _skills_match(self, skill1: str, skill2: str) -> bool:
        """Fuzzy match skills."""
        s1 = skill1.lower().strip()
        s2 = skill2.lower().strip()
        if s1 == s2:
            return True
        # Check common aliases
        aliases = {
            "js": "javascript",
            "ts": "typescript",
            "k8s": "kubernetes",
            "ml": "machine learning",
            "dl": "deep learning",
            "ci/cd": "cicd",
            "ci cd": "cicd",
        }
        return aliases.get(s1, s1) == aliases.get(s2, s2)

    def get_curated_resources(self, gap_skills: List[str]) -> List[LearningResource]:
        """Get curated learning resources for gap skills."""
        resources = []
        for skill in gap_skills:
            skill_lower = skill.lower()
            for key, res_list in self.CURATED_RESOURCES.items():
                if key in skill_lower or skill_lower in key:
                    resources.extend(res_list)
                    break
            else:
                # Generic fallback
                resources.append(
                    LearningResource(
                        skill=skill,
                        resource_type="course",
                        url=f"https://www.google.com/search?q={skill}+course",
                        title=f"{skill} Course",
                        difficulty="intermediate",
                        estimated_hours=C.FALLBACK_RESOURCE_HOURS,
                        provider="Search",
                    )
                )
        return resources

    async def generate_interview_prep(
        self, matched_skills: List[str], gap_skills: List[str], job: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Generate complete interview prep with resources and study plan."""
        # Get curated resources
        resources = self.get_curated_resources(gap_skills)

        # Use LLM to create structured study plan
        llm_plan = await self.model_client.generate_interview_prep(
            matched_skills, gap_skills, job
        )

        # Parse LLM response
        learning_resources = [
            LearningResource(**r) for r in llm_plan.get("learning_resources", [])
        ]
        # Merge with curated
        all_resources = resources + learning_resources

        study_plan = [StudyPlanWeek(**w) for w in llm_plan.get("study_plan", [])]

        return {
            "matched_skills": matched_skills,
            "gap_skills": gap_skills,
            "learning_resources": [r.__dict__ for r in all_resources],
            "study_plan": [w.__dict__ for w in study_plan],
        }


async def analyze_skill_gaps(
    user_skills: List[str], job_skills: List[str], matched_skills: List[str]
) -> List[str]:
    analyzer = InterviewPrepAnalyzer()
    return await analyzer.analyze_gaps(user_skills, job_skills, matched_skills)


async def generate_prep_plan(
    matched_skills: List[str], gap_skills: List[str], job: Dict[str, Any]
) -> Dict[str, Any]:
    analyzer = InterviewPrepAnalyzer()
    return await analyzer.generate_interview_prep(matched_skills, gap_skills, job)
