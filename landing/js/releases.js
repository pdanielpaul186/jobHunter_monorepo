const GITHUB_OWNER = "pdanielpaul186";
const GITHUB_REPO = "jobHunter_monorepo";
const RELEASES_API = `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}/releases?per_page=5`;
const RELEASES_LATEST_PAGE = `https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/releases/latest`;
const SNAPSHOT_URL = "data/releases.snapshot.json";

/** Release page URL only — never direct asset / zip downloads. */
function latestReleasePageUrl(release) {
  if (release?.html_url) return release.html_url;
  return RELEASES_LATEST_PAGE;
}

function isSafeReleasePageUrl(url) {
  try {
    const u = new URL(url);
    return (
      u.protocol === "https:" &&
      u.hostname === "github.com" &&
      u.pathname.startsWith(`/${GITHUB_OWNER}/${GITHUB_REPO}/releases`)
    );
  } catch {
    return false;
  }
}

function applyReleaseLinks(url) {
  const safe = isSafeReleasePageUrl(url) ? url : RELEASES_LATEST_PAGE;
  document.querySelectorAll("[data-jh-release-link]").forEach((el) => {
    el.setAttribute("href", safe);
  });
}

const REPO_BLOB_BASE = `https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/blob`;
const DOC_REF_FALLBACK = "dev";

function isSafeReleaseTag(tag) {
  return typeof tag === "string" && /^v[0-9A-Za-z._-]+$/.test(tag);
}

function isSafeDocPath(path) {
  if (!path || path.includes("..") || path.startsWith("/")) return false;
  return true;
}

function applyDocLinks(tag) {
  const ref = isSafeReleaseTag(tag) ? tag : DOC_REF_FALLBACK;
  document.querySelectorAll("[data-jh-doc-path]").forEach((el) => {
    const path = (el.getAttribute("data-jh-doc-path") || "").trim();
    if (!isSafeDocPath(path)) return;
    el.setAttribute("href", `${REPO_BLOB_BASE}/${ref}/${path}`);
  });
}

function pickLatest(releases) {
  const published = releases.filter((r) => !r.draft && !r.prerelease);
  const list = published.length ? published : releases.filter((r) => !r.draft);
  return list[0] || null;
}

async function wireReleaseLinks() {
  applyReleaseLinks(RELEASES_LATEST_PAGE);
  applyDocLinks(null);

  try {
    const res = await fetch(RELEASES_API, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) throw new Error(`GitHub API ${res.status}`);
    const data = await res.json();
    if (!Array.isArray(data)) throw new Error("unexpected response");
    const latest = pickLatest(data);
    applyReleaseLinks(latestReleasePageUrl(latest));
    applyDocLinks(latest?.tag_name);
    return;
  } catch {
    /* fall through to snapshot */
  }

  try {
    const snap = await fetch(SNAPSHOT_URL);
    if (!snap.ok) throw new Error("snapshot missing");
    const data = await snap.json();
    if (!Array.isArray(data)) throw new Error("invalid snapshot");
    const latest = pickLatest(data);
    applyReleaseLinks(latestReleasePageUrl(latest));
    applyDocLinks(latest?.tag_name);
  } catch {
    applyReleaseLinks(RELEASES_LATEST_PAGE);
    applyDocLinks(null);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  wireReleaseLinks();
});