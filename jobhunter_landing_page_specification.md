# JobHunter Landing Page Redesign — Developer Specification

This document outlines the architecture, design system, sections, and content mapping to implement the redesigned **JobHunter** landing page (`https://job-hunter-2n18.onrender.com`) in any frontend stack (HTML/Tailwind, React, Next.js, or Django/Flask/EJS templates).

---

## 1. Visual Identity & Design System

| Token | Light Mode | Dark Mode | Usage |
| :--- | :--- | :--- | :--- |
| **Background** | `#F8FAFC` (`slate-50`) | `#090E1A` (`slate-950`) | Main page background |
| **Surface / Card** | `#FFFFFF` (`white`) | `#0F172A` (`slate-900`) | Cards, navbar, preview frame |
| **Border** | `#E2E8F0` (`slate-200`) | `#1E293B` (`slate-800`) | Subtle dividers & card outlines |
| **Primary Accent** | `#4F46E5` (`indigo-600`) | `#818CF8` (`indigo-400`) | CTAs, links, active states |
| **Success Accent** | `#10B981` (`emerald-500`) | `#34D399` (`emerald-400`) | Live indicators, offers |
| **Text Primary** | `#0F172A` (`slate-900`) | `#F8FAFC` (`slate-100`) | Headings |
| **Text Secondary** | `#475569` (`slate-600`) | `#94A3B8` (`slate-400`) | Body copy & captions |

- **Font Family:** `Inter`, `system-ui`, `-apple-system`, sans-serif
- **Border Radius:** Cards `16px` (`rounded-2xl`), Buttons `12px` (`rounded-xl`), Pills `9999px` (`rounded-full`)
- **Elevation:** Soft borders paired with subtle `shadow-sm` / `shadow-2xl` on the Hero preview mockup.

---

## 2. Page Section Architecture

1. **Sticky Navbar**
   - Brand logo (`JobHunter`) on the left.
   - Anchor links (`Features`, `How It Works`, `Testimonials`, `FAQ`) centered on desktop.
   - Dark/Light mode toggle + `Sign In` + primary `Get Started` button on the right.
2. **Hero Section**
   - Dot-grid background (`bg-grid`) with centered ambient gradient glow.
   - Status announcement pill.
   - Bold `H1` headline with gradient highlight phrase.
   - Concise 1–2 sentence value proposition.
   - Dual CTAs: primary (`Start Tracking Free`) and secondary (`See How It Works`).
   - Browser-framed product preview mockup showing a 3-column pipeline (`Applied`, `Interviewing`, `Offers`).
3. **Metrics / Social Proof Strip**
   - 4-column stat strip (`10k+`, `3.2x`, `100%`, `24/7`) — replace with your actual site metrics.
4. **Features Grid (3-Column)**
   - Each card has a soft tinted icon container, bold title, and 2-line description.
5. **How It Works (3-Step Process)**
   - Numbered steps (`1` → `2` → `3`) explaining the user journey from onboarding to outcome.
6. **Testimonials (3-Column)**
   - Short user quotes with monogram avatars, names, and roles.
7. **FAQ Accordion**
   - Native HTML `<details>` / `<summary>` elements (zero JavaScript required).
8. **Final CTA Banner**
   - High-contrast gradient card (`indigo-600` → `slate-900`) with a direct link to launch the app.
9. **Footer**
   - Minimal single-row footer with brand mark, anchor links, and copyright.

---

## 3. Content Mapping Checklist (Swap in Live Site Copy)

- [ ] **Navbar Links:** Point `Sign In` and `Get Started` to your actual auth routes (e.g., `/login`, `/signup`).
- [ ] **Hero Copy:** Replace the headline and subheadline with your current website's core tagline if preferred.
- [ ] **Product Preview:** Swap the static 3-column mockup with a screenshot or live mini-component from your app.
- [ ] **Metrics Strip:** Update numbers with real stats from your database or keep qualitative highlights.
- [ ] **Features & FAQ:** Update each card and accordion item to match your exact feature set.
- [ ] **Footer Links:** Add Privacy Policy, Terms, or GitHub/LinkedIn links as needed.

---

## 4. Quick Integration Tips

- **Tailwind CSS:** Include Tailwind v3/v4 in your project with `darkMode: 'class'`.
- **Dark Mode Persistence:** Store the user's choice in `localStorage` under `jh_lp_theme` and toggle the `dark` class on `<html>`.
- **Accessibility:** Ensure all buttons/links have visible focus states and sufficient color contrast in both light and dark modes.
- **Performance:** Replace external CDN Tailwind with a compiled build (`npm run build`) before deploying to production on Render.