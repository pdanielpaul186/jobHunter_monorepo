import json
from typing import Optional, List, Dict, Any
from functools import lru_cache

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel

from app.config import get_settings
from app.utils.retry import with_overload_retry
from app import constants as C

import structlog

logger = structlog.get_logger()
settings = get_settings()


def _is_groq() -> bool:
    if bool(settings.GROQ_API_KEY):
        return True
    return settings.LLM_BACKEND.lower() == "groq" and bool(settings.GROQ_API_KEY)


def _make_chat(model: str, temperature: float, num_predict: int):
    if _is_groq():
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=settings.GROQ_MODEL,
            api_key=settings.GROQ_API_KEY,
            temperature=temperature,
            max_tokens=num_predict,
        )
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=model,
        base_url=settings.OLLAMA_BASE_URL,
        temperature=temperature,
        num_ctx=settings.OLLAMA_NUM_CTX,
        num_predict=num_predict,
    )


class _HFEmbeddings:
    def __init__(self):
        self._url = (
            f"https://api-inference.huggingface.co/models/{settings.HF_EMBED_MODEL}"
        )
        self._fallback_url = f"https://router.huggingface.co/hf-inference/models/{settings.HF_EMBED_MODEL}"

    async def aembed_query(self, text: str) -> List[float]:
        import httpx

        headers = {}
        if settings.HF_API_TOKEN:
            headers["Authorization"] = f"Bearer {settings.HF_API_TOKEN}"
        last_err = None
        for url in (self._url, self._fallback_url):
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.post(
                        url, json={"inputs": text}, headers=headers
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        return data[0]
                    if isinstance(data, dict) and "error" in data:
                        raise RuntimeError(str(data.get("error")))
                    return data
            except httpx.ConnectError as e:
                last_err = e
                if "No address associated with hostname" in str(e):
                    logger.warning("hf_dns_retry", url=url, error=str(e)[:200])
                    continue
                raise
            except Exception as e:
                last_err = e
                logger.warning("hf_retry", url=url, error=str(e)[:300])
                continue
        raise RuntimeError(
            f"HF embedding failed after retries: {last_err}"
        ) from last_err

    async def aembed_documents(self, texts: List[str]) -> List[List[float]]:
        return [await self.aembed_query(t) for t in texts]


class _LocalFastEmbed:
    def __init__(self):
        from fastembed import TextEmbedding

        logger.info("local_fastembed_loading", model=settings.HF_EMBED_MODEL)
        self.model = TextEmbedding(model_name=settings.HF_EMBED_MODEL)
        logger.info("local_fastembed_ready")

    async def aembed_query(self, text: str) -> List[float]:
        import asyncio

        loop = asyncio.get_event_loop()
        vec = await loop.run_in_executor(
            None, lambda: self.model.embed([text]).__next__().tolist()
        )
        return vec

    async def aembed_documents(self, texts: List[str]) -> List[List[float]]:
        import asyncio

        loop = asyncio.get_event_loop()
        vecs = await loop.run_in_executor(None, lambda: list(self.model.embed(texts)))
        return [v.tolist() for v in vecs]


class ModelClient:
    def __init__(self):
        if _is_groq():
            if not settings.EMBEDDINGS_ENABLED:
                logger.warning("embeddings_disabled_in_cloud")
                self._embeddings_available = False
            else:
                if settings.HF_API_TOKEN:
                    try:
                        self.embed_model = _HFEmbeddings()
                        self._embeddings_available = True
                        logger.info("embeddings_backend", backend="hf_api")
                    except Exception as e:
                        logger.warning("hf_embeddings_init_failed", error=str(e))
                        self._embeddings_available = False
                else:
                    try:
                        self.embed_model = _LocalFastEmbed()
                        self._embeddings_available = True
                        logger.info(
                            "embeddings_backend", backend="local_fastembed_no_token"
                        )
                    except Exception as e:
                        logger.warning("local_fastembed_init_failed", error=str(e))
                        self._embeddings_available = False
        else:
            from langchain_ollama import OllamaEmbeddings

            self.embed_model = OllamaEmbeddings(
                model=settings.OLLAMA_EMBED_MODEL,
                base_url=settings.OLLAMA_BASE_URL,
            )
            self._embeddings_available = True

        self.extract_llm = _make_chat(
            settings.OLLAMA_EXTRACT_MODEL, 0.1, C.MAX_OUTPUT_TOKENS_EXTRACT
        )
        self.resume_llm = _make_chat(
            settings.OLLAMA_RESUME_MODEL, 0.2, C.MAX_OUTPUT_TOKENS_RESUME
        )
        self.prep_llm = _make_chat(
            settings.OLLAMA_PREP_MODEL, 0.3, C.MAX_OUTPUT_TOKENS_PREP
        )

    async def get_embedding(self, text: str) -> List[float]:
        if not self._embeddings_available:
            raise RuntimeError("embeddings disabled")
        try:
            return await self.embed_model.aembed_query(text)
        except Exception as e:
            msg = str(e).lower()
            if (
                "no address associated with hostname" in msg
                or "hf dns failed" in msg
                or "hf embedding failed" in msg
            ):
                logger.warning("embedding_hf_failed_trying_local", error=str(e)[:300])
                try:
                    self.embed_model = _LocalFastEmbed()
                    self._embeddings_available = True
                    logger.info("embedding_switched_to_local")
                    return await self.embed_model.aembed_query(text)
                except Exception as le:
                    logger.warning(
                        "embedding_local_fallback_failed", error=str(le)[:300]
                    )
                    self._embeddings_available = False
                    raise RuntimeError(
                        "embeddings failed, local fallback also failed"
                    ) from le
            raise

    async def get_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not self._embeddings_available:
            raise RuntimeError("embeddings disabled")
        try:
            return await self.embed_model.aembed_documents(texts)
        except Exception as e:
            msg = str(e).lower()
            if (
                "no address associated with hostname" in msg
                or "hf dns failed" in msg
                or "hf embedding failed" in msg
            ):
                logger.warning(
                    "embedding_hf_failed_trying_local_batch", error=str(e)[:300]
                )
                try:
                    self.embed_model = _LocalFastEmbed()
                    self._embeddings_available = True
                    logger.info("embedding_switched_to_local_batch")
                    return await self.embed_model.aembed_documents(texts)
                except Exception as le:
                    logger.warning(
                        "embedding_local_fallback_failed_batch", error=str(le)[:300]
                    )
                    self._embeddings_available = False
                    raise RuntimeError("embeddings failed") from le
            raise

    @with_overload_retry(operation="extract")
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

    @with_overload_retry(operation="score")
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

    @with_overload_retry(operation="tailor")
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

    @with_overload_retry(operation="prep")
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
