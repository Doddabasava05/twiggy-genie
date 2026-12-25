# Frontend dependency security audit

Audit date: 2026-12-21 (npm registry advisory database).

## Before updates

`npm audit --json` reported **8 vulnerable package records**: 4 moderate, 1 high, and 3 critical. The raw complete report is preserved in [`audit-before.json`](./audit-before.json). `npm audit --omit=dev --json` reported 2 package records affecting the production graph: `react-router` (high) and `react-router-dom` (moderate).

| Affected package and path | Scope | Root cause / advisory |
| --- | --- | --- |
| `react-router-dom` → `react-router` | Production | Four advisories: three open redirect / constructor-injection advisories and a high-severity polynomial-time ReDoS in route matching. Installed React Router 6.x was below the patched 7.18.3 line. [GHSA-wrjc-x8rr-h8h6](https://github.com/advisories/GHSA-wrjc-x8rr-h8h6), [GHSA-337j-9hxr-rhxg](https://github.com/advisories/GHSA-337j-9hxr-rhxg), [GHSA-7m2v-44vx-v55w](https://github.com/advisories/GHSA-7m2v-44vx-v55w), [GHSA-x8j4-g9rr-8j87](https://github.com/advisories/GHSA-x8j4-g9rr-8j87). |
| `vitest` → `@vitest/mocker` | Development | Redirect-mock path traversal/arbitrary file read and unauthenticated manual mock code injection; installed mocker was below patched 4.1.12. [GHSA-82fw-gwwq-j7x9](https://github.com/advisories/GHSA-82fw-gwwq-j7x9), [GHSA-qxg6-89mg-rqv8](https://github.com/advisories/GHSA-qxg6-89mg-rqv8). |
| `vitest` → `vite-node` / `vitest` → `vite` | Development | Nested Vite versions at or below 6.4.5 included dev-server RCE and file/path/editor handling advisories. The direct Vite node was 6.4.6; the vulnerable nodes were nested test-runner copies. Patched Vite line is 6.4.6+. [GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7), [GHSA-4w7w-66w2-5vf9](https://github.com/advisories/GHSA-4w7w-66w2-5vf9), [GHSA-v6wh-96g9-6wx3](https://github.com/advisories/GHSA-v6wh-96g9-6wx3), [GHSA-698v-4r3x-3vcv](https://github.com/advisories/GHSA-698v-4r3x-3vcv), [GHSA-r825-w8mm-5pxw](https://github.com/advisories/GHSA-r825-w8mm-5pxw), [GHSA-587h-7wmj-h5pm](https://github.com/advisories/GHSA-587h-7wmj-h5pm), [GHSA-9jrq-w75r-8gcw](https://github.com/advisories/GHSA-9jrq-w75r-8gcw), [GHSA-rq7h-c2jc-7f22](https://github.com/advisories/GHSA-rq7h-c2jc-7f22), [GHSA-fx2h-pf6j-xcff](https://github.com/advisories/GHSA-fx2h-pf6j-xcff). |
| `vitest` → `tinypool` | Development | Prototype-pollution gadgets in worker/run options could lead to remote code execution; patched Tinypool is 2.1.2+. [GHSA-5gmw-xhrv-c9v3](https://github.com/advisories/GHSA-5gmw-xhrv-c9v3), [GHSA-85c8-ppgw-ccpr](https://github.com/advisories/GHSA-85c8-ppgw-ccpr). |
| `vitest` | Development | Vitest UI server arbitrary file read/execute plus the mocker, Tinypool and nested Vite findings above. The installed Vitest 2.x line was below the patched major. [GHSA-5xrq-8626-4rwp](https://github.com/advisories/GHSA-5xrq-8626-4rwp). |
| `vite-node`, `esbuild` | Development | Indirect records in the Vitest tree: old Vite and esbuild versions allowed development-server cross-origin reads and related file access. [GHSA-67mh-4wv8-2f99](https://github.com/advisories/GHSA-67mh-4wv8-2f99). |

The manifest had Vite under `dependencies` even though it is only used for development/build. The direct Vite release was patched, but the dependency was misclassified; it has been moved to `devDependencies`.

## Changes

- Updated `react-router-dom` from the 6.x range to `^7.18.8`. React Router 7.18.8 supports React 18; the existing router APIs used by this SPA remain supported. Removed obsolete v6 future props after TypeScript identified that they are not part of the v7 router props.
- Updated Vitest from the 2.x range to `^5.1.2`, which requires Node 22.12+ or 24+. This project uses Node 24.16.0. Vitest 5.1.2 depends on patched `@vitest/mocker` 5.1.2 and Vite 6.4.6.
- Moved Vite to `devDependencies` and pinned the compatible range to `^6.4.6`.
- Refreshed `package-lock.json` with normal `npm install` commands. No `npm audit fix --force` was used.

## After updates

- `npm audit --audit-level=moderate`: **0 vulnerabilities**.
- `npm audit --omit=dev --audit-level=moderate`: **0 vulnerabilities**.
- The complete post-update JSON report is preserved in [`audit-after.json`](./audit-after.json); the production-only report is in [`audit-production-after.json`](./audit-production-after.json).
- Resolved versions: React Router DOM/react-router 7.18.8; Vitest/@vitest/mocker 5.1.2; Vite 6.4.6; esbuild 0.25.12. The previous vulnerable Tinypool and nested Vite/esbuild copies no longer appear in the installed tree.

## Verification

- `npm run lint`: passed.
- `npm test -- --reporter=dot`: 6 passed.
- `npm run build`: passed.
