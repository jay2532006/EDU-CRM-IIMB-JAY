# Third-party notices

Everything below is installed or run unmodified, and each package ships its own licence text. The one exception is the copied source listed first.

## Copied source

`button.tsx`, `dialog.tsx`, `badge.tsx` and `textarea.tsx` in `web/sites/office/ui/` come from [shadcn/ui](https://github.com/shadcn-ui/ui), copied with its CLI 4.24.1 and restyled.

> MIT License
>
> Copyright (c) 2023 shadcn
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## Programs

| Program | Licence | Use |
|---|---|---|
| PostgreSQL 17 | PostgreSQL Licence | Database, installed by the user |
| Nginx 1.30.9 | BSD-2-Clause | Both listeners |
| cloudflared 2026.12.2 | Apache-2.0 | Tunnel to the public listener |
| Mailpit 1.35.1 | MIT | Local test mailbox |
| ffmpeg 8.1.2 | GPL-3.0 (this build) | Only to make the video. Installed by the user, not needed to run EduCRM |

## Services

| Service | Use |
|---|---|
| LiveKit Cloud | Call audio and video |
| Google Gemini API | Briefs and task suggestions from redacted text, when `AI_MODE=gemini` |
| Cloudflare quick tunnel | Public page address |

## Python packages

| Package | Version | Licence |
|---|---|---|
| aiohappyeyeballs | 2.7.1 | Python Software Foundation License |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| aiosignal | 1.4.0 | Apache Software License |
| alembic | 1.20.1 | MIT |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD License |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| fastapi | 0.168.5 | MIT |
| frozenlist | 1.8.0 | Apache-2.0 |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| livekit-api | 2.1.0 | Apache-2.0 |
| livekit-protocol | 2.1.0 | Apache-2.0 |
| Mako | 1.4.3 | MIT |
| MarkupSafe | 3.0.4 | BSD-3-Clause |
| multidict | 7.3.0 | Apache-2.0 |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pluggy | 1.7.0 | MIT License |
| propcache | 0.5.4 | Apache-2.0 |
| protobuf | 7.37.1 | BSD-3-Clause |
| psycopg | 3.3.11 | LGPL-3.0-only |
| psycopg-binary | 3.3.11 | LGPL-3.0-only |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| Pygments | 2.21.1 | BSD-2-Clause |
| PyJWT | 2.15.1 | MIT |
| pytest | 9.2.0 | MIT |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| python-multipart | 0.0.37 | Apache-2.0 |
| PyYAML | 6.0.5 | MIT License |
| segno | 1.6.6 | BSD License |
| SQLAlchemy | 2.1.10 | MIT |
| starlette | 1.11.2 | BSD-3-Clause |
| types-protobuf | 7.37.0.20261227 | Apache-2.0 |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| uvicorn | 0.58.0 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT License |
| websockets | 17.4 | BSD-3-Clause |
| yarl | 1.25.1 | Apache-2.0 |

## Web packages

| Package | Version | Licence |
|---|---|---|
| @bufbuild/protobuf | 1.10.1 | (Apache-2.0 AND BSD-3-Clause) |
| @emnapi/core | 1.11.3 | MIT |
| @emnapi/runtime | 1.11.3 | MIT |
| @emnapi/wasi-threads | 1.2.3 | MIT |
| @floating-ui/core | 1.8.1 | MIT |
| @floating-ui/dom | 1.8.0 | MIT |
| @floating-ui/dom | 1.8.1 | MIT |
| @floating-ui/react-dom | 2.1.10 | MIT |
| @floating-ui/utils | 0.2.13 | MIT |
| @fontsource-variable/bricolage-grotesque | 6.0.1 | OFL-1.1 |
| @fontsource-variable/source-sans-3 | 6.0.1 | OFL-1.1 |
| @jridgewell/gen-mapping | 0.3.13 | MIT |
| @jridgewell/remapping | 2.3.5 | MIT |
| @jridgewell/resolve-uri | 3.1.3 | MIT |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT |
| @jridgewell/trace-mapping | 0.3.31 | MIT |
| @livekit/components-core | 0.12.17 | Apache-2.0 |
| @livekit/components-react | 2.9.26 | Apache-2.0 |
| @livekit/components-styles | 1.2.0 | Apache-2.0 |
| @livekit/mutex | 1.1.1 | Apache-2.0 |
| @livekit/protocol | 1.56.0 | Apache-2.0 |
| @napi-rs/wasm-runtime | 1.2.2 | MIT |
| @oxc-project/types | 0.164.0 | MIT |
| @radix-ui/react-accessible-icon | 1.2.7 | MIT |
| @radix-ui/react-accordion | 1.3.8 | MIT |
| @radix-ui/react-alert-dialog | 1.2.8 | MIT |
| @radix-ui/react-arrow | 1.1.23 | MIT |
| @radix-ui/react-aspect-ratio | 1.2.6 | MIT |
| @radix-ui/react-avatar | 1.3.7 | MIT |
| @radix-ui/react-checkbox | 1.4.8 | MIT |
| @radix-ui/react-collapsible | 1.2.8 | MIT |
| @radix-ui/react-collection | 1.2.6 | MIT |
| @radix-ui/react-compose-refs | 1.1.7 | MIT |
| @radix-ui/react-context | 1.3.2 | MIT |
| @radix-ui/react-context-menu | 2.5.3 | MIT |
| @radix-ui/react-dialog | 1.3.8 | MIT |
| @radix-ui/react-direction | 1.2.2 | MIT |
| @radix-ui/react-dismissable-layer | 1.3.1 | MIT |
| @radix-ui/react-dropdown-menu | 2.3.3 | MIT |
| @radix-ui/react-focus-guards | 1.2.4 | MIT |
| @radix-ui/react-focus-scope | 1.4.1 | MIT |
| @radix-ui/react-form | 0.3.7 | MIT |
| @radix-ui/react-hover-card | 1.3.3 | MIT |
| @radix-ui/react-id | 1.1.9 | MIT |
| @radix-ui/react-label | 2.1.23 | MIT |
| @radix-ui/react-menu | 2.3.3 | MIT |
| @radix-ui/react-menubar | 1.3.3 | MIT |
| @radix-ui/react-navigation-menu | 1.4.8 | MIT |
| @radix-ui/react-one-time-password-field | 0.3.1 | MIT |
| @radix-ui/react-password-toggle-field | 0.2.8 | MIT |
| @radix-ui/react-popover | 1.5.1 | MIT |
| @radix-ui/react-popper | 1.5.3 | MIT |
| @radix-ui/react-portal | 1.3.3 | MIT |
| @radix-ui/react-presence | 1.1.17 | MIT |
| @radix-ui/react-primitive | 2.2.6 | MIT |
| @radix-ui/react-progress | 1.2.7 | MIT |
| @radix-ui/react-radio-group | 1.5.8 | MIT |
| @radix-ui/react-roving-focus | 1.3.1 | MIT |
| @radix-ui/react-scroll-area | 1.4.7 | MIT |
| @radix-ui/react-select | 2.5.3 | MIT |
| @radix-ui/react-separator | 1.2.6 | MIT |
| @radix-ui/react-slider | 1.7.3 | MIT |
| @radix-ui/react-slot | 1.5.6 | MIT |
| @radix-ui/react-switch | 1.4.8 | MIT |
| @radix-ui/react-tabs | 1.2.8 | MIT |
| @radix-ui/react-toast | 1.3.8 | MIT |
| @radix-ui/react-toggle | 1.2.7 | MIT |
| @radix-ui/react-toggle-group | 1.2.8 | MIT |
| @radix-ui/react-toolbar | 1.2.8 | MIT |
| @radix-ui/react-tooltip | 1.5.3 | MIT |
| @radix-ui/react-use-callback-ref | 1.1.9 | MIT |
| @radix-ui/react-use-controllable-state | 1.3.6 | MIT |
| @radix-ui/react-use-effect-event | 0.0.9 | MIT |
| @radix-ui/react-use-escape-keydown | 1.1.10 | MIT |
| @radix-ui/react-use-is-hydrated | 0.1.5 | MIT |
| @radix-ui/react-use-layout-effect | 1.1.8 | MIT |
| @radix-ui/react-use-previous | 1.1.6 | MIT |
| @radix-ui/react-use-size | 1.1.10 | MIT |
| @radix-ui/react-visually-hidden | 1.2.19 | MIT |
| @radix-ui/utils | 0.0.8 | MIT |
| @rolldown/binding-android-arm-eabi | 1.6.0 | MIT |
| @rolldown/binding-android-arm64 | 1.6.0 | MIT |
| @rolldown/binding-darwin-arm64 | 1.6.0 | MIT |
| @rolldown/binding-darwin-x64 | 1.6.0 | MIT |
| @rolldown/binding-freebsd-x64 | 1.6.0 | MIT |
| @rolldown/binding-linux-arm-gnueabihf | 1.6.0 | MIT |
| @rolldown/binding-linux-arm64-gnu | 1.6.0 | MIT |
| @rolldown/binding-linux-arm64-musl | 1.6.0 | MIT |
| @rolldown/binding-linux-ppc64-gnu | 1.6.0 | MIT |
| @rolldown/binding-linux-s390x-gnu | 1.6.0 | MIT |
| @rolldown/binding-linux-x64-gnu | 1.6.0 | MIT |
| @rolldown/binding-linux-x64-musl | 1.6.0 | MIT |
| @rolldown/binding-openharmony-arm64 | 1.6.0 | MIT |
| @rolldown/binding-wasm32-wasi | 1.6.0 | MIT |
| @rolldown/binding-win32-arm64-msvc | 1.6.0 | MIT |
| @rolldown/binding-win32-x64-msvc | 1.6.0 | MIT |
| @rolldown/pluginutils | 1.1.2 | MIT |
| @tailwindcss/node | 4.3.5 | MIT |
| @tailwindcss/oxide | 4.3.5 | MIT |
| @tailwindcss/oxide-android-arm64 | 4.3.5 | MIT |
| @tailwindcss/oxide-darwin-arm64 | 4.3.5 | MIT |
| @tailwindcss/oxide-darwin-x64 | 4.3.5 | MIT |
| @tailwindcss/oxide-freebsd-x64 | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-arm-gnueabihf | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-arm64-gnu | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-arm64-musl | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-x64-gnu | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-x64-musl | 4.3.5 | MIT |
| @tailwindcss/oxide-wasm32-wasi | 4.3.5 | MIT |
| @tailwindcss/oxide-win32-arm64-msvc | 4.3.5 | MIT |
| @tailwindcss/oxide-win32-x64-msvc | 4.3.5 | MIT |
| @tailwindcss/vite | 4.3.5 | MIT |
| @tanstack/query-core | 5.108.11 | MIT |
| @tanstack/react-query | 5.108.11 | MIT |
| @tybys/wasm-util | 0.10.3 | MIT |
| @types/dom-mediacapture-record | 1.0.22 | MIT |
| @types/react | 19.3.4 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @types/sdp-transform | 2.15.0 | MIT |
| @typescript/typescript-aix-ppc64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-android-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-darwin-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-darwin-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-freebsd-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-freebsd-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-arm | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-loong64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-mips64el | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-ppc64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-riscv64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-s390x | 7.1.2 | Apache-2.0 |
| @typescript/typescript-linux-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-netbsd-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-netbsd-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-openbsd-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-openbsd-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-sunos-x64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-win32-arm64 | 7.1.2 | Apache-2.0 |
| @typescript/typescript-win32-x64 | 7.1.2 | Apache-2.0 |
| @vitejs/plugin-react | 6.4.0 | MIT |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| clsx | 2.1.1 | MIT |
| csstype | 3.2.4 | MIT |
| detect-libc | 2.1.2 | Apache-2.0 |
| detect-node-es | 1.1.0 | MIT |
| enhanced-resolve | 5.27.3 | MIT |
| events | 3.3.0 | MIT |
| fdir | 6.5.0 | MIT |
| fsevents | 2.3.3 | MIT |
| get-nonce | 1.0.1 | MIT |
| graceful-fs | 4.2.12 | BlueOak-1.0.0 |
| jiti | 2.7.0 | MIT |
| jose | 6.3.1 | MIT |
| lightningcss | 1.33.0 | MPL-2.0 |
| lightningcss-android-arm64 | 1.33.0 | MPL-2.0 |
| lightningcss-darwin-arm64 | 1.33.0 | MPL-2.0 |
| lightningcss-darwin-x64 | 1.33.0 | MPL-2.0 |
| lightningcss-freebsd-x64 | 1.33.0 | MPL-2.0 |
| lightningcss-linux-arm-gnueabihf | 1.33.0 | MPL-2.0 |
| lightningcss-linux-arm64-gnu | 1.33.0 | MPL-2.0 |
| lightningcss-linux-arm64-musl | 1.33.0 | MPL-2.0 |
| lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 |
| lightningcss-linux-x64-musl | 1.33.0 | MPL-2.0 |
| lightningcss-win32-arm64-msvc | 1.33.0 | MPL-2.0 |
| lightningcss-win32-x64-msvc | 1.33.0 | MPL-2.0 |
| livekit-client | 2.26.3 | Apache-2.0 |
| lodash.debounce | 4.0.8 | MIT |
| loglevel | 1.9.2 | MIT |
| lucide-react | 1.96.0 | ISC |
| machina | 7.0.1 | MIT |
| magic-string | 1.5.3 | MIT |
| nanoid | 3.3.20 | MIT |
| napi-windows-process-start-time | 0.1.0 | MIT |
| picocolors | 1.1.1 | ISC |
| picomatch | 4.0.7 | MIT |
| postcss | 8.5.35 | MIT |
| radix-ui | 1.10.1 | MIT |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| react-remove-scroll | 2.7.2 | MIT |
| react-remove-scroll-bar | 2.3.9 | MIT |
| react-style-singleton | 2.2.3 | MIT |
| rolldown | 1.6.0 | MIT |
| rxjs | 7.8.2 | Apache-2.0 |
| scheduler | 0.28.0 | MIT |
| sdp | 3.2.3 | MIT |
| sdp-transform | 2.15.0 | MIT |
| source-map-js | 1.3.0 | BSD-3-Clause |
| tailwind-merge | 3.7.3 | MIT |
| tailwindcss | 4.3.5 | MIT |
| tapable | 2.3.6 | MIT |
| tinyglobby | 0.2.17 | MIT |
| tslib | 2.8.1 | 0BSD |
| tslib | 2.9.1 | 0BSD |
| typed-emitter | 2.1.0 | MIT |
| typescript | 7.1.2 | Apache-2.0 |
| use-callback-ref | 1.3.3 | MIT |
| use-sidecar | 1.1.3 | MIT |
| usehooks-ts | 3.1.1 | MIT |
| vite | 8.4.6 | MIT |
| webrtc-adapter | 9.0.6 | BSD-3-Clause |

## Test packages

| Package | Version | Licence |
|---|---|---|
| @playwright/test | 1.66.1 | Apache-2.0 |
| playwright | 1.66.1 | Apache-2.0 |
| playwright-core | 1.66.1 | Apache-2.0 |
