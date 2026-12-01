# LabLock web

Run the local API from the repository root with `python -m scripts.local`. It writes generated demo credentials into `.lablock/local-credentials.json`. Start the frontend:

```sh
cd apps/web
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. The web server and local API bind to loopback. The frontend forwards `/api/*` to `http://127.0.0.1:8788` by default.

## AWS frontend

Set the web build's `LABLOCK_API_ORIGIN` to the deployed HTTPS API origin, with no path. Set `NEXT_PUBLIC_COGNITO_DOMAIN` to the full HTTPS Cognito domain and `NEXT_PUBLIC_COGNITO_CLIENT_ID` to the public OAuth client ID. Configure the Cognito app client for authorization code with PKCE, scope `openid`, the exact frontend `/auth/callback` callback, and the exact frontend `/login` sign-out URL. Cognito users must have corresponding LabLock identities.

Use an HTTPS Next.js host or run `npm run build` and `npm run start` behind an HTTPS reverse proxy. The browser sends Cognito access tokens to the same-origin web proxy. The frontend keeps the token in memory for the active page session. A full-page reload requires signing in again.

## Checks

```sh
npm run lint
npm run typecheck
npm run build
```
