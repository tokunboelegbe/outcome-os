# Outcome OS documentation site

This static guide runs without analytics, remote assets or account credentials. The interactive intake example holds two built-in cases in page memory and resets when reloaded. Run the [Lovable backend tests](../templates/lovable/README.md) separately for durable receipts.

## Read locally

From the repository root, start a loopback-only server and visit [the guide](http://127.0.0.1:4173/). Stop the server with Ctrl+C when finished.

```sh
python3 -m http.server --bind 127.0.0.1 --directory website 4173
```

For an optional browser check use a development environment with the Playwright Python package and Chromium available. Run `python3 website/test_guide.py`. The test starts a temporary local server, checks phone, tablet and desktop widths, switches instructions and exercises recording, replay, conflict, blocked status and reset. It requires no external services.

## Add to an authorized Lovable sandbox

On a dedicated test branch, copy only `index.html`, `style.css`, `guide.js` and `mark.svg` into a new, unused static directory such as `public/outcome-os-guide/` if the current app serves files from `public/`. Review routing and any service worker rules first. Link to `/outcome-os-guide/index.html` using a normal anchor. Do not replace the app's root page, weaken its security policy or place confidential configuration under public assets.

In a sandbox build, confirm the exact guide URL loads the static document, all four assets are served locally and the interactive checks pass. A single-page app fallback can return the main app shell instead of the guide. If routing fails, remove the link and review static hosting support. Reverting the branch removes these static files without changing any database.

No hosted project is required to read this guide. Deployment and nontechnical installation acceptance remain separate checks.
