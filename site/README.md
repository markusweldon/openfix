# openfix.dev

The OpenFix marketing site: one static page, Vite and plain TypeScript, no framework and no tracking.

```bash
cd site
npm ci
npm run dev       # http://localhost:5173
npm run build     # dist/
```

- `index.html` holds all the content, so the page reads fine without JavaScript.
- `src/main.ts` drives the animations. Each one pauses off screen and shows its end state under
  `prefers-reduced-motion`.
- Colours and type follow [`docs/brand/README.md`](../docs/brand/README.md). `public/fonts/` and
  `public/favicon.svg` are copies of the brand fonts and `docs/assets/mark.svg`; `public/og.png` is
  `docs/assets/social-preview.png`. Re-copy them if the brand changes.
- The CVErdict numbers are fetched live from its public feed and the section hides them if the fetch fails.

## Deploying

Vercel project `openfix`, Root Directory `site`. `vercel.json` sets the build, security headers and an
ignore step, so commits that don't touch `site/` don't rebuild it.
