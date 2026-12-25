# Memit 1.1.0 UI Acceptance Checklist (BrowserOS Neo)

- **Release scope**: `1.1.0` Concept F brand identity, landing page redesign, and web/MCP icon assets.
- **Required runner**: BrowserOS Neo MCP (Playwright is retired).
- **Session status**: `NOT_AVAILABLE` — BrowserOS Neo MCP is not connected in this session; all browser acceptance cases remain `NOT RUN`.

## 1. Landing Page (`/`) Visual, Bilingual & Responsive Checks

| ID | Case | Verification Target | Status | Notes |
|---|---|---|---|---|
| `UI-01` | Light mode desktop rendering (EN) | Soft white-to-blue/emerald canvas, subtle dot grid, ambient emerald/blue glows, Concept F mark + `Memit` wordmark, `Open-source` & `Native MCP` pills, highlighted headline (`Wiki` emerald, `AI agents.` blue), `Works with` 5 client icons (`ChatGPT`, `Claude`, `Gemini`, `Antigravity`, `Grok`), gradient-bordered `memit:validate_wiki_page` + `SOURCE-CITED RETRIEVAL` showcase card | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-02` | Dark mode desktop rendering (`prefers-color-scheme: dark`) | Dark canvas gradient and dot grid, dark-mode-safe Concept F bottom chevron (`#E2E8F0`), crisp white/light client icon tiles (OpenAI and Grok marks remain legible), readable showcase card contrast | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-03` | SSR & client-side bilingual toggle (`#langToggle`) | Initial EN/ZH SSR matches `Accept-Language` and `memit-lang` cookie; clicking `#langToggle` updates `html[lang]`, `document.title`, top pills, eyebrow pill, highlighted headline spans, subtitle `@Memit` mention, CTA button, `Works with` label, showcase card copy, modal copy, and footer without reload | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-04` | Mobile responsive layout (`<= 960px` and `<= 640px`) | 2-column hero stacks cleanly to single column (`<= 960px`), `.nav-pills` compacts/hides (`<= 640px`), zero horizontal overflow, touch targets remain accessible | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |

## 2. Connect Modal & Skill Download Checks

| ID | Case | Verification Target | Status | Notes |
|---|---|---|---|---|
| `UI-05` | Open modal & copy prompt | Clicking `#installBtn` opens `#modalBackdrop` with populated `#installPrompt` using live `window.location.origin`; clicking `#copyPromptBtn` copies text and shows `#toast` feedback | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-06` | Skill archive download | Clicking `/download/skill.zip` inside the modal downloads a valid `skill.zip` archive | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-07` | Modal dismiss & focus return | Pressing `Escape`, clicking `#closeModalBtn`, or clicking outside on `#modalBackdrop` closes the dialog and restores focus | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |

## 3. Concept F Logo, Favicon & Social Preview Assets

| ID | Case | Verification Target | Status | Notes |
|---|---|---|---|---|
| `UI-08` | Header brand mark across pages | Concept F `brandMark()` renders sharply in light and dark mode on `/`, `/dash`, `/admin`, and `/v1/health` | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-09` | Direct icon & favicon endpoints | Browser renders `/icon.svg`, `/favicon.svg`, `/icon.png` (`256x256`), `/apple-touch-icon.png` (`180x180`), and `/favicon.ico` (`32x32`) cleanly with zero console/network errors | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
| `UI-10` | Open Graph preview image | Browser renders `/og-image.webp` (`1200x630`) showing the updated Concept F landing hero banner without clipping or distortion | `NOT RUN` | BrowserOS Neo MCP `NOT_AVAILABLE` in session |
