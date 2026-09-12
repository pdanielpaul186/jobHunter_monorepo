import json
from typing import Optional, List, Dict, Any
from functools import lru_cache
import httpx

from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel

from app.config import get_settings
from app.utils.retry import with_overload_retry
from app import constants as C

settings = get_settings()


class ModelClient:
    def __init__(self):
        self.embed_model = OllamaEmbeddings(
            model=settings.OLLAMA_EMBED_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
        )
        self.extract_llm = ChatOllama(
            model=settings.OLLAMA_EXTRACT_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.1,
            num_ctx=settings.OLLAMA_NUM_CTX,
            num_predict=C.MAX_OUTPUT_TOKENS_EXTRACT,
        )
        self.resume_llm = ChatOllama(
            model=settings.OLLAMA_RESUME_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.2,
            num_ctx=settings.OLLAMA_NUM_CTX,
            num_predict=C.MAX_OUTPUT_TOKENS_RESUME,
        )
        self.prep_llm = ChatOllama(
            model=settings.OLLAMA_PREP_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.3,
            num_ctx=settings.OLLAMA_NUM_CTX,
            num_predict=C.MAX_OUTPUT_TOKENS_PREP,
        )

    @with_overload_retry(operation="ollama_embedding")
    async def get_embedding(self, text: str) -> List[float]:
        return await self.embed_model.aembed_query(text)

    @with_overload_retry(operation="ollama_embeddings")
    async def get_embeddings(self, texts: List[str]) -> List[List[float]]:
        return await self.embed_model.aembed_documents(texts)

    @with_overload_retry(operation="ollama_extract")
    async def extract_skills(self, text: str, schema: type[BaseModel]) -> BaseModel:
        parser = PydanticOutputParser(pydantic_object=schema)
        prompt = f"""Extract skills from the following text. Return ONLY valid JSON matching the schema.

{parser.get_format_instructions()}

Text:
{text[: C.RESUME_TEXT_CHARS]}"""

        response = await self.extract_llm.ainvoke(
            [
                SystemMessage(
                    content="You are a skill extraction expert. Extract skills with proficiency levels and evidence."
                ),
                HumanMessage(content=prompt),
            ]
        )
        return parser.parse(response.content)

    @with_overload_retry(operation="ollama_score")
    async def score_job_match(
        self,
        user_skills: Dict[str, Any],
        job_skills: Dict[str, Any],
        job_description: str,
    ) -> Dict[str, Any]:
        prompt = f"""Score how well the user's skills match the job requirements.

User Skills (skill: {{proficiency, evidence}}):
{json.dumps(user_skills, indent=2)}

Job Required Skills:
{json.dumps(job_skills, indent=2)}

Job Description:
{job_description[: C.JD_SNIPPET_CHARS]}

Return JSON with:
- score: 0-100 overall match
- matched_skills: {{skill: {{required: 1-5, user: 1-5, gap: -4 to 4}}}}
- missing_skills: {{skill: required_level}}
- reasoning: brief explanation"""

        response = await self.extract_llm.ainvoke(
            [
                SystemMessage(
                    content="You are a hiring manager scoring candidate-job fit."
                ),
                HumanMessage(content=prompt),
            ]
        )
        return json.loads(response.content)

    @with_overload_retry(operation="ollama_tailor")
    async def tailor_resume(
        self, user_profile: Dict, job: Dict, template: str
    ) -> Dict[str, Any]:
        prompt = f"""Tailor the user's resume for this specific job. Return structured resume JSON.

User Profile:
{json.dumps(user_profile, indent=2)}

Job:
{json.dumps(job, indent=2)}

Template: {template}

Return JSON with sections: personal_info, summary, skills, experience, education, projects, certifications.
Highlight matching skills. Reorder experience by relevance. Quantify achievements."""

        response = await self.resume_llm.ainvoke(
            [
                SystemMessage(
                    content="You are an expert resume writer. Tailor resumes to job descriptions."
                ),
                HumanMessage(content=prompt),
            ]
        )
        return json.loads(response.content)

    @with_overload_retry(operation="ollama_prep")
    async def generate_interview_prep(
        self,
        matched_skills: Dict[str, Any],
        gap_skills: Dict[str, int],
        job: Dict,
    ) -> Dict[str, Any]:
        prompt = f"""Create interview preparation plan for skill gaps.

Matched Skills:
{json.dumps(matched_skills, indent=2)}

Gap Skills (skill: required_level):
{json.dumps(gap_skills, indent=2)}

Job:
{json.dumps(job, indent=2)}

Return JSON with:
- learning_resources: [{{skill, type, url, title, difficulty, estimated_hours, provider}}]
- study_plan: [{{week, focus_skills, resources, milestones, estimated_hours}}]"""

        response = await self.prep_llm.ainvoke(
            [
                SystemMessage(
                    content="You are a career coach creating interview prep plans."
                ),
                HumanMessage(content=prompt),
            ]
        )
        return json.loads(response.content)


@lru_cache
def get_model_client() -> ModelClient:
    return ModelClient()


async def get_embedding(text: str) -> List[float]:
    return await get_model_client().get_embedding(text)
