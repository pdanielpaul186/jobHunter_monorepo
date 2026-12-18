"""Normalize Naukri job posting URLs from API-relative paths."""


def absolute_naukri_url(raw: str | None) -> str | None:
    if not raw:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if s.startswith("http://") or s.startswith("https://"):
        if "www.naukri.comjob-" in s:
            s = s.replace("www.naukri.comjob-", "www.naukri.com/job-", 1)
        return s
    return f"https://www.naukri.com/{s.lstrip('/')}"


def normalize_job_row_for_storage(row: dict) -> dict:
    """Apply Naukri URL fixes on scraped rows before DB insert/update."""
    if row.get("source") == "naukri" and row.get("job_url"):
        fixed = absolute_naukri_url(row["job_url"])
        if fixed:
            row["job_url"] = fixed
    return row