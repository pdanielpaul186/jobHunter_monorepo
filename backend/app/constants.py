"""Central tunable constants.

Edit values here to change behaviour without touching logic.
Env-overridable infrastructure settings (DB, ports, API keys) live in
app/config.py — this file holds code-level magic numbers, URLs, limits,
weights, timeouts and thresholds.
"""

# Scoring
DEFAULT_SCORE_THRESHOLD = 70
MIN_SCORE_THRESHOLD = 0
MAX_SCORE_THRESHOLD = 100
SEMANTIC_WEIGHT = 0.6
LLM_WEIGHT = 0.4
SCORE_SCALE_MAX = 100
EMBEDDING_DIM = 768

ROLE_THRESHOLD_ADJUSTMENTS = {
    "senior": -5,
    "lead": -10,
    "principal": -15,
    "junior": +10,
    "entry": +15,
}

# Pagination / batching
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
SCORING_BATCH_LIMIT = 100
FETCH_KEYWORDS_LIMIT = 5
FETCH_SECONDARIES_PER_QUERY = 2
FETCH_LOCATIONS_LIMIT = 2
# Auto-set preferences.primary_skills from resume upload (scrape anchors).
AUTO_PRIMARY_SKILLS_MIN = 3
AUTO_PRIMARY_SKILLS_CAP = 5
RESULTS_PER_PAGE_NAUKRI = 20

# Overload retry (502 / temporarily overloaded → wait 10 min, retry)
OVERLOAD_MAX_RETRIES = 3
OVERLOAD_WAIT_SECONDS = 600

# Circuit breaker / freeze
CB_FAILURE_THRESHOLD = 5
CB_RECOVERY_SECONDS = 3600
CB_HALF_OPEN_SUCCESSES = 3

# Scraping
LINKEDIN_GUEST_URL = (
    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
)
NAUKRI_SEARCH_URL = "https://www.naukri.com/jobapi/v3/search"
JOB_CARD_SELECTOR = ".base-card"
JOB_CARD_WAIT_MS = 10000
RATE_WINDOW_SECONDS = 3600
FETCH_SLEEP_SECONDS = 2
LINKEDIN_DISTANCE = "25"
LINKEDIN_TPR = "r259200"  # past 3 days only — skip stale unclosed listings
LINKEDIN_SORT = "DD"

# LLM input truncation (chars)
JOB_TEXT_CHARS = 6000
RESUME_TEXT_CHARS = 8000
RESUME_PREVIEW_CHARS = 2000
# In-memory resume upload task retention (single-worker local setup).
UPLOAD_TASK_TERMINAL_TTL_SECS = 3600
UPLOAD_TASK_MAX_TTL_SECS = 86400
# Appended to resume_text when the user edits skills (manual adds/removes).
RESUME_PROFILE_SKILLS_HEADER = "--- jobhunter-managed-profile-skills v1 ---"
# Legacy marker (still stripped if present in old resume_text rows).
RESUME_PROFILE_SKILLS_HEADER_LEGACY = "--- Job Hunter profile skills ---"
JD_SNIPPET_CHARS = 3000

# Stored job description cap (chars) — full text for tagging + detail view
JOB_DESC_MAX_CHARS = 8000

# Below this the stored text is a snippet/fragment, not a real JD — triggers
# the fallback that opens the actual listing page and reads the description
JD_MIN_FULL_CHARS = 300

# LinkedIn detail pages per run (each is an HTTP request; caps run length so the
# hourly rate limiter never parks the run for an hour and rotation covers the rest)
LINKEDIN_DETAIL_CAP = 15

# Naukri full-JD pages per run (shares the hourly budget with ~9 search pages)
NAUKRI_DETAIL_CAP = 6
# jobapi/v3/search `days` param — only listings posted within this window
NAUKRI_POSTING_DAYS = 3
# Passed as jobapi `experience=min,max` from preferences.experience_years (resume)
NAUKRI_EXP_SEARCH_BELOW = 2
NAUKRI_EXP_SEARCH_ABOVE = 5
# Camoufox page opens per Naukri run (search + detail); stay under hourly cap
NAUKRI_MAX_PAGE_REQUESTS_PER_RUN = 12

# Hard ceiling per source scrape — never hang forever; next run continues via rotation
SCRAPE_RUN_TIMEOUT_SECONDS = 2700

# Rate limiter: waits above this are treated as a freeze (fast-fail + auto-retry
# after the freeze window) instead of sleeping the entire run into a timeout.
RATE_LIMIT_FREEZE_WAIT = 300

# Deadline scheduler: rolling estimate inputs + safety buffer
SCHEDULE_HISTORY_RUNS = 5
SCHEDULE_DEFAULT_ESTIMATE_SECS = 1200
SCHEDULE_MIN_BUFFER_SECS = 600
SCHEDULE_BUFFER_RATIO = 0.25

# LLM output caps (tokens) — bounds worst-case time on slow CPU inference
# Extract covers merged skills+title+experience in one call
MAX_OUTPUT_TOKENS_EXTRACT = 1000
MAX_OUTPUT_TOKENS_RESUME = 700
MAX_OUTPUT_TOKENS_PREP = 1500

# Resume extraction: single-call timeout, then keyword/heuristic fallback
RESUME_LLM_TIMEOUT_SECONDS = 300

# Resume
MIN_SKILLS_SUGGESTION_COUNT = 10
RESUME_OUTPUT_DIR = "output/resumes"
RESUME_PDF_PAGE_MARGIN = "2cm"

# Interview prep
DEFAULT_HOURS_PER_WEEK = 10
MAX_PLAN_WEEKS = 8
SKILLS_PER_WEEK = 2
FALLBACK_RESOURCE_HOURS = 20
GENERIC_SEARCH_HOURS = 15

# Notifications
EMAIL_DIGEST_LIMIT = 20
WHATSAPP_DIGEST_LIMIT = 10
NOTIFICATION_HTTP_TIMEOUT = 10.0

# Scoring: soft skills never enter the percentage; a shared language auto-passes
SOFT_SKILLS = {
    "communication",
    "leadership",
    "teamwork",
    "problem solving",
    "critical thinking",
    "adaptability",
    "time management",
    "project management",
    "agile",
    "scrum",
}

LANGUAGES = {
    "python",
    "java",
    "javascript",
    "typescript",
    "go",
    "rust",
    "c++",
    "c#",
    "ruby",
    "php",
    "lua",
    "scala",
    "kotlin",
    "swift",
    "r",
    "matlab",
    "sql",
    "html",
    "css",
    "nodejs",
    "node js",
}

# Title phrases that pin the job's primary stack to a language above.
# Used to veto stack mismatches ("Java Developer" vs a Node/JS profile)
# before the framework word itself would be ambiguous in prose.
FRAMEWORK_LANGS = {
    "spring boot": "java",
    "spring": "java",
    "kotlin": "kotlin",
    "django": "python",
    "flask": "python",
    "fastapi": "python",
    "rails": "ruby",
    "ruby on rails": "ruby",
    "laravel": "php",
    "asp.net": "c#",
    ".net": "c#",
    "express.js": "node js",
    "express": "node js",
    "next.js": "node js",
    "nest.js": "node js",
    "golang": "go",
}

# Discovery floor: below this score a job stays in Review, never Discovered
MIN_DISCOVERY_SCORE = 35.0

# Email rate-limit retries (Mailjet 429 / SMTP 4xx throttling)
EMAIL_MAX_RETRIES = 3
EMAIL_RETRY_WAIT_SECONDS = 60

# Small pause between per-user digest sends so we never burst the limit
EMAIL_SEND_GAP_SECONDS = 2

# Misc
USER_LIST_DEFAULT_LIMIT = 20
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
