# Job Hunter — static landing page

Marketing site derived from the Job Hunter product overview. Copy uses generic **job platforms** wording (no third-party board names).

## Contents

| Path | Purpose |
|------|---------|
| `index.html` | Marketing home page |
| `installation.html` | Step-by-step Docker installation guide |
| `docs.html` | Reference docs (architecture, API, GHCR updates) |
| `css/docs.css` | Documentation layout styles |
| `css/site.css` | Layout and theme (aligned with the app’s `--jh-*` tokens) |
| `js/theme.js` | Light/dark mode toggle (`localStorage` key `jh_lp_theme`) |
| `js/releases.js` | Release page URLs (`[data-jh-release-link]`) and repo doc links at latest tag (`[data-jh-doc-path]`) |
| `scripts/validate_landing.py` | CI: internal links, `data-jh-doc-path` targets, install keyword checks |
| `robots.txt` / `sitemap.xml` | Search engine crawl rules and page list |
| `assets/` | Favicon, Open Graph image, product preview screenshots |
| `js/docs.js` | Copy buttons on documentation code blocks |
| `js/preview-tabs.js` | Tabbed product screenshots on the home page |
| `data/releases.snapshot.json` | Bundled release metadata when the API is unavailable |

## Preview locally

From the repo root:

```bash
cd landing
python3 -m http.server 8765
```

Open [http://localhost:8765](http://localhost:8765). Download buttons need either network access to `api.github.com` or the bundled snapshot (served over HTTP, not `file://`).

## Updating the release snapshot

After a new GitHub release is published, refresh the snapshot (optional, for offline demos):

```bash
curl -sL "https://api.github.com/repos/pdanielpaul186/jobHunter_monorepo/releases?per_page=10" \
  | python3 -c "import json,sys; print(json.dumps([{'tag_name':r['tag_name'],'name':r['name'],'published_at':r['published_at'],'html_url':r['html_url'],'body':(r.get('body') or '')[:500],'assets':[{'name':a['name'],'size':a['size'],'browser_download_url':a['browser_download_url']} for a in r.get('assets',[])],'zipball_url':r['zipball_url']} for r in json.load(sys.stdin) if not r.get('draft')], indent=2))"
```

Paste the output into `data/releases.snapshot.json`.

## Deployment ideas

- Host the `landing/` folder on GitHub Pages (project site or custom domain).
- Serve it from nginx alongside the Angular app (e.g. `/welcome` static alias).
- Ship it in release zips as the public entry point for new users.