# HishabAI frontend

This React and TypeScript workspace uses the Vite development server. From `frontend/`, run `npm ci` and `npm run dev` with the backend running at `http://127.0.0.1:8001`. Open `http://127.0.0.1:5173` to sign up or log in. Vite forwards `/api/v1` and `/health` to the local backend during development.

For local signup testing, start the backend with Mailpit using the root README. Use a synthetic email, open the verification link in the local Mailpit inbox, confirm in the backend page, then return to the frontend and log in. On first login, enter the shop name and create the shop. Returning owners see the saved name, currency and time zone. If the create response is interrupted, retry the same name in the current session. Sessions are held in memory for this first auth screen, so reloading requires login again.

Run `npm run lint` for linting and `npm run build` for type checking and the production bundle. On Windows PowerShell, use `npm.cmd` if the npm PowerShell script is blocked.

After shop setup, the customer workspace supports name search, active and archived customer lists, customer creation with an optional opening due, and paginated balances and entry history. The browser accepts Bengali or ASCII digits for phone and opening due. After an interrupted customer creation, retry the same values in the current session to reuse the original idempotency key.

Open an active customer ledger to post a manual credit sale or a collection. Amounts accept Bengali or ASCII digits, and the form shows the Dhaka business date. The backend supplies the refreshed balance, rejects collections above the due, and blocks manual credit sales once itemized sales are active. If the posting response is lost, retry in the same browser tab with the same amount and note. The tab keeps a scoped idempotency key and fingerprint through reload and sign-in. It does not store the note or bearer token.

Open Details beside a customer transaction to view the original and effective amounts, source, applicable allocations and revision history. Start a correction, choose an amendment or permitted void, and review the backend preview before confirming. A correction plan can also include other transactions already loaded in that customer ledger. If confirmation loses its response, return to the customer in the same browser tab and retry the original confirmation. If the backend reports a stale plan, reload the ledger and create a new preview.

Open Reports from the shop workspace to review a Dhaka day's sales, collections, expenses and recording status, or to see the paginated outstanding balances and the shop-wide total. Select a customer row to open their ledger. The CSV tab downloads the original entries export for a range of up to 31 calendar days inclusive.
