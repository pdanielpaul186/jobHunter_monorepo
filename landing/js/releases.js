const GITHUB_OWNER = "pdanielpaul186";
const GITHUB_REPO = "jobHunter_monorepo";
const RELEASES_API = `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}/releases?per_page=20`;
const RELEASES_PAGE = `https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/releases`;
const SNAPSHOT_URL = "data/releases.snapshot.json";

function sourceArchiveUrl(tag) {
  return `https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/archive/refs/tags/${encodeURIComponent(tag)}.zip`;
}

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderRelease(release) {
  const assets = (release.assets || []).map(
    (a) => `
      <a class="btn" href="${escapeHtml(a.browser_download_url)}" rel="noopener">
        Download ${escapeHtml(a.name)} (${formatBytes(a.size)})
      </a>`,
  );

  const tag = release.tag_name || "";
  const sourceZip = tag
    ? `<a class="btn btn--secondary" href="${escapeHtml(sourceArchiveUrl(tag))}" rel="noopener noreferrer">Source (ZIP)</a>`
    : "";

  const body = release.body
    ? `<div class="release-body">${escapeHtml(release.body.trim())}</div>`
    : "";

  return `
    <article class="release-card">
      <div class="release-card__top">
        <h3>
          <a href="${escapeHtml(release.html_url)}">${escapeHtml(release.name || release.tag_name)}</a>
        </h3>
        <span class="release-meta">${escapeHtml(release.tag_name)} · ${formatDate(release.published_at)}</span>
      </div>
      ${body}
      <div class="release-actions">
        ${assets.join("")}
        ${sourceZip}
        <a class="btn btn--secondary" href="${escapeHtml(release.html_url)}">Release notes</a>
      </div>
    </article>`;
}

function renderReleases(list, sourceNote) {
  const root = document.getElementById("releases-list");
  const note = document.getElementById("releases-source-note");
  if (!root) return;

  if (!list.length) {
    root.innerHTML = `<p class="release-error">No releases published yet. <a href="${RELEASES_PAGE}">View on GitHub</a>.</p>`;
    return;
  }

  root.innerHTML = list.map(renderRelease).join("");
  if (note && sourceNote) note.textContent = sourceNote;
}

async function loadReleases() {
  const root = document.getElementById("releases-list");
  if (!root) return;

  try {
    const res = await fetch(RELEASES_API, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) throw new Error(`GitHub API ${res.status}`);
    const data = await res.json();
    renderReleases(
      data.filter((r) => !r.draft),
      "Live from GitHub Releases API",
    );
  } catch {
    try {
      const snap = await fetch(SNAPSHOT_URL);
      if (!snap.ok) throw new Error("snapshot missing");
      const data = await snap.json();
      renderReleases(data, "Bundled snapshot (offline or API unavailable)");
    } catch {
      root.innerHTML = `<p class="release-error">Could not load releases. <a href="${RELEASES_PAGE}">Open GitHub Releases</a> to download the latest package.</p>`;
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadReleases();
});