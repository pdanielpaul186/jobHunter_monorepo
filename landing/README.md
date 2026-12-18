# Job Hunter — static landing page

Marketing site derived from the Job Hunter product overview. Copy uses generic **job platforms** wording (no third-party board names).

## Contents

| Path | Purpose |
|------|---------|
| `index.html` | Page structure and content |
| `css/site.css` | Layout and theme (aligned with the app’s `--jh-*` tokens) |
| `js/chart.js` | Illustrative match-score bar chart |
| `js/releases.js` | Loads [GitHub Releases](https://github.com/pdanielpaul186/jobHunter_monorepo/releases) via the public API, with `data/releases.snapshot.json` as fallback. Source ZIP links use `github.com/.../archive/refs/tags/<tag>.zip` (browser-friendly). |
| `data/releases.snapshot.json` | Bundled release metadata when the API is unavailable |

## Preview locally

From the repo root:

```bash
cd landing
python3 -m http.server 8765
```

Open [http://localhost:8765](http://localhost:8765). The releases section needs either network access to `api.github.com` or the bundled snapshot (served over HTTP, not `file://`).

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