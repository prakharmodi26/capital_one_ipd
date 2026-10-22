# Frontend (Alignly)

React 19 + Vite + React Router. Node 22 or newer.

## Run it

Start the backend first (see `backend/README.md`), then:

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

Vite proxies `/api` to `http://localhost:8000`, so the browser sees one origin
and Django's session and CSRF cookies work without CORS. Point the proxy
elsewhere with `VITE_API_PROXY_TARGET=http://host:port npm run dev`.

Sign-in uses real accounts. Create the first admin with the backend
`bootstrap_admin` command (see `backend/README.md`). There are no built-in
demo accounts. Admins can create users or approve access requests.

## Check it

```bash
npm run check        # lint + tests + production build
npm run test:watch   # tests in watch mode
```

## How auth works here

- On load, `AuthProvider` calls `GET /api/v1/auth/session`. 200 means signed
  in; 401 means signed out (that call also sets the `csrftoken` cookie).
- The user lives only in React state. Nothing goes in `localStorage` or
  `sessionStorage`; the session itself is Django's HttpOnly cookie.
- `src/api/client.js` sends `credentials: "include"` on every call and the
  `X-CSRFToken` header on every non-GET call. Any 401 from a normal API call
  signs the UI out.
- `RequireAuth` sends signed-out visitors to `/login` and back to the page they
  asked for after sign-in. `RequireRole` shows a 403 view for the wrong role.
- These guards are UX only. The API enforces every permission.

## Layout

```text
src/
  api/          fetch wrapper (envelopes, CSRF, errors) and auth calls
  auth/         AuthProvider, useAuth, route guards
  layout/       App shell (sidebar, top bar), icons, logo
  pages/        Views; placeholders until their backlog items land
  navigation.js The views, their nav labels, and which roles may see them
  App.jsx       Routes built from navigation.js
```

To add a view: add an entry to `NAV_SECTIONS` in `src/navigation.js` (set
`roles: ["admin"]` for admin-only) and map its path to a component in
`PAGES` in `src/App.jsx`.

## Pages that work so far

- **Sign in** (`/login`): tells you when your password is wrong or when you
  tried too many times. Has a link to ask for an account.
- **Request access** (`/request-access`): anyone can ask an admin for an
  account.
- **Brand guidelines** (`/guidelines`): everyone can read the current
  guideline and older versions. Admins can edit it, save it as the new
  version, load a `.md` file into the editor, and download any version as a
  `.md` file. If someone else saved first, your edits stay so you don't lose
  them.
- **Access requests** (`/admin/access-requests`): admins only. Approve or
  reject requests.
