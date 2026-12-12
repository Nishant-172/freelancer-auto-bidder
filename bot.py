"""24/7 Cloud-ready Freelancer.com (@priyankaj496) scanner, bidder, and Gmail notifier."""

from __future__ import annotations

import json
import os
import re
import smtplib
import statistics
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import requests

API_BASE = "https://www.freelancer.com/api"
STATE_PATH = Path(__file__).parent / "state.json"

SEARCH_QUERIES = [
    "graphic design",
    "logo design",
    "brand identity",
    "website design",
    "frontend html css",
    "content writing seo",
]

OFF_PLATFORM_PATTERNS = (
    "whatsapp",
    "telegram",
    "send a hello to our mail",
    "send hello to our mail",
    "@gmail.com",
    "contact me on mail",
)

PORTFOLIO_BEHANCE = "https://www.behance.net/gallery/222351209/My-Portfolio-Design"
PORTFOLIO_WEB = "https://unique-kelpie-9db844.netlify.app/"


def load_env_file(path: Path) -> None:
    """Load simple KEY=VALUE pairs from a local .env file if present."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def env_bool(name: str, default: bool) -> bool:
    """Parse a boolean environment variable."""
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_state() -> dict[str, Any]:
    """Load previously seen/bid project IDs from state.json."""
    if not STATE_PATH.exists():
        return {"bid_project_ids": [], "last_run": None}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"bid_project_ids": [], "last_run": None}


def save_state(state: dict[str, Any]) -> None:
    """Persist state.json cleanly."""
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


class FreelancerClient:
    """Minimal wrapper around the official Freelancer.com REST API."""

    def __init__(self, token: str) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "freelancer-oauth-v1": token.strip(),
                "Authorization": f"Bearer {token.strip()}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    def get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self.session.get(f"{API_BASE}{endpoint}", params=params, timeout=30)
        resp.raise_for_status()
        return resp.json().get("result", {})

    def post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.post(f"{API_BASE}{endpoint}", json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json().get("result", {})

    def get_self_user(self) -> dict[str, Any]:
        return self.get("/users/0.1/self/")

    def get_active_bids(self, bidder_id: int) -> list[dict[str, Any]]:
        result = self.get(
            "/projects/0.1/bids/",
            params={"bidders[]": bidder_id, "limit": 25},
        )
        return result.get("bids", [])

    def get_unread_threads(self, user_id: int) -> list[dict[str, Any]]:
        result = self.get(
            "/messages/0.1/threads/",
            params={"members[]": user_id, "unread": "true", "limit": 20},
        )
        return result.get("threads", [])

    def search_projects(self, query: str, limit: int = 15) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        result = self.get(
            "/projects/0.1/projects/active/",
            params={
                "query": query,
                "limit": limit,
                "sort_field": "submitdate",
                "reverse_sort": "true",
                "full_description": "true",
                "user_details": "true",
                "user_status": "true",
                "project_types[]": "fixed",
            },
        )
        return result.get("projects", []), result.get("users", {})

    def get_project_bids(self, project_id: int) -> list[dict[str, Any]]:
        result = self.get(
            "/projects/0.1/bids/",
            params={"projects[]": project_id, "limit": 30},
        )
        return result.get("bids", [])

    def submit_bid(
        self,
        project_id: int,
        bidder_id: int,
        amount: float,
        period: int,
        description: str,
    ) -> dict[str, Any]:
        payload = {
            "project_id": project_id,
            "bidder_id": bidder_id,
            "amount": round(amount, 2),
            "period": period,
            "milestone_percentage": 100,
            "description": description,
        }
        return self.post("/projects/0.1/bids/", payload)


def is_clean_candidate(
    project: dict[str, Any],
    owner: dict[str, Any],
    seen_ids: set[int],
    max_bids: int,
    require_payment_verified: bool,
) -> bool:
    """Filter for low-competition, legitimate, accessible projects."""
    pid = project.get("id")
    if not pid or pid in seen_ids:
        return False
    if project.get("status") != "active":
        return False
    if project.get("upgrades", {}).get("NDA") or project.get("recruiter"):
        return False

    bid_count = project.get("bid_stats", {}).get("bid_count", 0)
    if bid_count > max_bids:
        return False

    if require_payment_verified:
        if not owner.get("status", {}).get("payment_verified", False):
            return False

    text = f"{project.get('title', '')} {project.get('description', '')}".lower()
    if any(pat in text for pat in OFF_PLATFORM_PATTERNS):
        return False

    budget = project.get("budget", {})
    if not budget.get("minimum") or not budget.get("maximum"):
        return False
    return True


def analyze_competitor_bids(project: dict[str, Any], bids: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute accessible target bid amount and delivery period from existing bids."""
    budget = project.get("budget", {})
    bmin = float(budget.get("minimum", 0))
    bmax = float(budget.get("maximum", bmin))
    avg_bid = float(project.get("bid_stats", {}).get("bid_avg") or bmin)

    amounts = [float(b["amount"]) for b in bids if b.get("amount")]
    periods = [int(b["period"]) for b in bids if b.get("period")]

    if amounts:
        amounts_sorted = sorted(amounts)
        low_mid = amounts_sorted[max(0, len(amounts_sorted) // 3 - 1)]
        target_amount = min(low_mid, avg_bid)
    else:
        target_amount = bmin + (bmax - bmin) * 0.25

    target_amount = max(bmin, min(bmax, round(target_amount, 2)))
    target_period = max(1, min(7, int(statistics.median(periods)) if periods else 2))

    return {
        "bid_count": len(bids),
        "avg_bid": round(avg_bid, 2),
        "min_seen": min(amounts) if amounts else None,
        "max_seen": max(amounts) if amounts else None,
        "target_amount": target_amount,
        "target_period": target_period,
    }


def extract_required_keyword(description: str) -> str | None:
    """Detect if the client asks bidders to start with a specific keyword or phrase."""
    match = re.search(
        r"(?:start|begin)\s+(?:your\s+)?(?:proposal|bid|message)\s+with\s+['\"`]([^'\"`]+)['\"`]",
        description,
        flags=re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def generate_proposal(project: dict[str, Any], period: int) -> str:
    """Create a tailored proposal using Gemini if configured, else a focused template."""
    title = project.get("title", "your project")
    desc = (project.get("description") or "").strip()
    required_kw = extract_required_keyword(desc)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    if gemini_key:
        prompt = (
            "Write a concise, human-sounding Freelancer.com bid proposal (under 150 words) "
            "as Priyanka Jain working with co-designer & developer Nishant Kumar "
            "(3+ years design experience, 50+ brands, 1,300+ creatives, GDG Lucknow DevFest). "
            f"Include both links: {PORTFOLIO_BEHANCE} and {PORTFOLIO_WEB}. "
            f"Delivery timeline: {period} day(s). "
            f"Project title: {title}\nProject description:\n{desc[:1500]}"
        )
        if required_kw:
            prompt += f"\nIMPORTANT: Start the proposal with the exact phrase: {required_kw}"
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=25,
            )
            if resp.ok:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    return text
        except requests.RequestException:
            pass

    prefix = f"{required_kw}\n\n" if required_kw else ""
    return (
        f"{prefix}Hello,\n\n"
        f"I reviewed your requirements for \"{title}\" and would love to deliver this cleanly for you within {period} day(s).\n\n"
        "I'm Priyanka Jain, collaborating with my co-designer and developer Nishant Kumar "
        "(3+ years of design & frontend experience, 1,300+ creatives across 50+ brands, GDG Lucknow DevFest). "
        "We focus on clear communication, sharp visual quality, and fast, reliable delivery.\n\n"
        "You can review our work here:\n"
        f"- Behance: {PORTFOLIO_BEHANCE}\n"
        f"- Web Portfolio: {PORTFOLIO_WEB}\n\n"
        "Share any brand assets or reference details you have, and we can get started right away.\n\n"
        "Best regards,\nPriyanka Jain (with Nishant Kumar)"
    )


def send_gmail_update(subject: str, body: str) -> str:
    """Send status email via Gmail SMTP using an App Password."""
    gmail_user = os.getenv("GMAIL_USER", "").strip()
    gmail_pass = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    notify_to = os.getenv("NOTIFY_EMAIL", gmail_user).strip()

    if not gmail_user or not gmail_pass:
        return "Skipped email: GMAIL_USER or GMAIL_APP_PASSWORD not set."

    msg = EmailMessage()
    msg["From"] = gmail_user
    msg["To"] = notify_to
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(gmail_user, gmail_pass)
        smtp.send_message(msg)
    return f"Email sent to {notify_to}"


def main() -> None:
    load_env_file(Path(__file__).parent / ".env")
    token = os.getenv("FREELANCER_OAUTH_TOKEN", "").strip()
    if not token or token == "your_freelancer_oauth_token_here":
        raise SystemExit("FREELANCER_OAUTH_TOKEN is missing.")

    dry_run = env_bool("DRY_RUN", True)
    max_bids_per_run = int(os.getenv("MAX_BIDS_PER_RUN", "2"))
    max_existing_bids = int(os.getenv("MAX_EXISTING_BIDS", "20"))
    require_verified = env_bool("REQUIRE_PAYMENT_VERIFIED", True)

    client = FreelancerClient(token)
    state = load_state()
    seen_ids = set(state.get("bid_project_ids", []))

    me = client.get_self_user()
    my_id = int(me["id"])
    username = me.get("username", "unknown")

    active_bids = client.get_active_bids(my_id)
    for b in active_bids:
        if b.get("project_id"):
            seen_ids.add(int(b["project_id"]))

    unread_threads = client.get_unread_threads(my_id)

    candidates: list[dict[str, Any]] = []
    seen_in_scan: set[int] = set()
    for query in SEARCH_QUERIES:
        projects, users = client.search_projects(query=query)
        for proj in projects:
            pid = int(proj["id"])
            if pid in seen_in_scan:
                continue
            seen_in_scan.add(pid)
            owner = users.get(str(proj.get("owner_id")), {})
            if is_clean_candidate(proj, owner, seen_ids, max_existing_bids, require_verified):
                candidates.append(proj)

    candidates.sort(key=lambda p: p.get("bid_stats", {}).get("bid_count", 999))
    selected = candidates[:max_bids_per_run]

    actions_log: list[str] = []
    for proj in selected:
        pid = int(proj["id"])
        currency = proj.get("currency", {}).get("code", "")
        existing_bids = client.get_project_bids(pid)
        analysis = analyze_competitor_bids(proj, existing_bids)
        proposal = generate_proposal(proj, analysis["target_period"])
        url = f"https://www.freelancer.com/projects/{proj.get('seo_url', pid)}"

        if dry_run:
            actions_log.append(
                f"[DRY RUN] {proj['title']} ({url}) | "
                f"Bid: {analysis['target_amount']} {currency} in {analysis['target_period']}d "
                f"(Avg: {analysis['avg_bid']} {currency}, {analysis['bid_count']} bids)"
            )
        else:
            client.submit_bid(
                project_id=pid,
                bidder_id=my_id,
                amount=analysis["target_amount"],
                period=analysis["target_period"],
                description=proposal,
            )
            seen_ids.add(pid)
            actions_log.append(
                f"[BID PLACED] {proj['title']} ({url}) | "
                f"Bid: {analysis['target_amount']} {currency} in {analysis['target_period']}d "
                f"(Avg: {analysis['avg_bid']} {currency})"
            )

    state["bid_project_ids"] = sorted(seen_ids)[-500:]
    save_state(state)

    summary_lines = [
        f"Freelancer 24/7 Cloud Run (@{username}) — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"Mode: {'DRY RUN (no live bids)' if dry_run else 'LIVE BIDDING'}",
        f"Unread Message Threads: {len(unread_threads)}",
        f"Qualifying Projects Found: {len(candidates)}",
        "",
        "Actions:",
        *(actions_log or ["No new qualifying projects found this cycle."]),
    ]
    report = "\n".join(summary_lines)
    print(report)

    email_status = send_gmail_update(
        subject=f"Freelancer (@{username}) 2-Hour Cloud Update ({len(actions_log)} processed)",
        body=report,
    )
    print(email_status)


if __name__ == "__main__":
    main()
