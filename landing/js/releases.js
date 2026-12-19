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

function applyReleaseLinks(url) {
  document.querySelectorAll("[data-jh-release-link]").forEach((el) => {
    el.setAttribute("href", url);
  });
}

function pickLatest(releases) {
  const published = releases.filter((r) => !r.draft && !r.prerelease);
  const list = published.length ? published : releases.filter((r) => !r.draft);
  return list[0] || null;
}

async function wireReleaseLinks() {
  applyReleaseLinks(RELEASES_LATEST_PAGE);

  try {
    const res = await fetch(RELEASES_API, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) throw new Error(`GitHub API ${res.status}`);
    const data = await res.json();
    if (!Array.isArray(data)) throw new Error("unexpected response");
    applyReleaseLinks(latestReleasePageUrl(pickLatest(data)));
    return;
  } catch {
    /* fall through to snapshot */
  }

  try {
    const snap = await fetch(SNAPSHOT_URL);
    if (!snap.ok) throw new Error("snapshot missing");
    const data = await snap.json();
    if (!Array.isArray(data)) throw new Error("invalid snapshot");
    applyReleaseLinks(latestReleasePageUrl(pickLatest(data)));
  } catch {
    applyReleaseLinks(RELEASES_LATEST_PAGE);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  wireReleaseLinks();
});