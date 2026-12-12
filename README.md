# Freelancer 24/7 Cloud Auto-Bidder (`@priyankaj496`)

Runs every **2 hours** in the cloud via **GitHub Actions** (even when your laptop is completely turned off), using the **official Freelancer.com REST API** and **Gmail SMTP** for updates.

## What It Does
1. Checks your active bids and unread Freelancer message threads.
2. Searches latest active projects in Graphic Design, Logo Design, Brand Identity, Website Design, Frontend HTML/CSS, and SEO/Content Writing.
3. Filters out high-competition (>20 bids), NDA/Recruiter-only, unverified payment, and off-platform contact spam (`WhatsApp`, `Telegram`, `gmail.com`, etc.).
4. Analyzes existing competitor bids to pick an accessible, competitive price & timeline.
5. Generates a tailored proposal as **Priyanka Jain (with Nishant Kumar)** with your Behance & Netlify portfolio links (and optional Gemini AI tailoring if `GEMINI_API_KEY` is set).
6. Emails a 2-hour summary report to `nishantkumarrodezweb@gmail.com` and `info.jainpriyanka09@gmail.com`.

## Setup Steps (5 Minutes)

### 1. Get Your Freelancer.com API Token
1. Go to [developers.freelancer.com](https://developers.freelancer.com/) (or Freelancer **Account Settings → Developer / OAuth**).
2. Create an OAuth2 application / Personal Access Token with **read & bid** scopes.
3. Copy the token (`FREELANCER_OAUTH_TOKEN`).

### 2. Get a Gmail App Password
1. In your Google Account (`nishantkumarrodezweb@gmail.com`), enable **2-Step Verification**.
2. Go to **Security → App passwords**, create one named `Freelancer Bot`, and copy the 16-character password (`GMAIL_APP_PASSWORD`).

### 3. Push `freelancer-auto-bidder/` to a Private GitHub Repo
Create a **private** repository on GitHub and push the contents of this `freelancer-auto-bidder` folder to it.

### 4. Add GitHub Secrets & Variables
In your GitHub repo → **Settings → Secrets and variables → Actions**:
- **Secrets:**
  - `FREELANCER_OAUTH_TOKEN` — your Freelancer API token
  - `GMAIL_USER` — `nishantkumarrodezweb@gmail.com`
  - `GMAIL_APP_PASSWORD` — your 16-character Gmail App Password
  - `NOTIFY_EMAIL` — `nishantkumarrodezweb@gmail.com`
  - `GEMINI_API_KEY` *(optional)* — for AI-tailored proposals per project
- **Variables (optional):**
  - `DRY_RUN` — starts as `true` so your first run only emails you what it *would* bid on. Change to `false` when ready for live bidding!

### 5. Test It Immediately
Go to **Actions → Freelancer 2-Hour Auto Bidder → Run workflow** to trigger a run right away! After that, it runs automatically every **2 hours** (`0 */2 * * *`), 24/7.
