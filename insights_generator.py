#!/usr/bin/env python3
"""
insights_generator.py - Interactive Cross-Platform Career Intelligence Dashboard
==================================================================================
Generates a standalone, zero-dependency HTML dashboard embedding full analytics
across Naukri and LinkedIn repositories:
- Technical Skills Market Demand (with category filtering & Chart.js visualizations)
- Application Volume & Velocity Timelines
- Top Hiring Companies & Geographic Demographics
- Applied Jobs History (with matched skill tags and platform toggles)
- External High-Priority Opportunities Tracker
- Interview & Screening Question Intelligence Bank

Zero server required: runs 100% in-browser offline via Chart.js CDN.
"""

import os
import json
import logging
from datetime import datetime
from typing import Dict, List, Any, Optional

try:
    import duckdb
except ImportError:
    duckdb = None

from analytics_db import CareerAnalyticsDB
from data_pipeline import DataPipeline

logger = logging.getLogger("InsightsGenerator")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSIGHTS_HTML = os.path.join(BASE_DIR, "insights.html")


def _extract_csv_fallback(base_dir: str = BASE_DIR) -> Dict[str, Any]:
    """Fallback extractor when DuckDB is not installed or unavailable."""
    import csv
    applied_csv = os.path.join(base_dir, "applied_jobs.csv")
    ext_csv = os.path.join(base_dir, "external_jobs.csv")

    applied_jobs = []
    if os.path.isfile(applied_csv):
        try:
            with open(applied_csv, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                    if cleaned.get("Job ID") or cleaned.get("Title") or cleaned.get("Company"):
                        applied_jobs.append({
                            "date": cleaned.get("Date", ""),
                            "job_id": cleaned.get("Job ID", ""),
                            "title": cleaned.get("Title", ""),
                            "clean_title": cleaned.get("Title", ""),
                            "company": cleaned.get("Company", ""),
                            "clean_company": cleaned.get("Company", ""),
                            "location": cleaned.get("Location", ""),
                            "is_remote": "remote" in cleaned.get("Location", "").lower(),
                            "is_hybrid": "hybrid" in cleaned.get("Location", "").lower(),
                            "status": cleaned.get("Status", "Applied"),
                            "job_url": cleaned.get("Job URL", ""),
                            "platform": "linkedin" if "linkedin" in base_dir.lower() else "naukri",
                            "skills": [],
                        })
        except Exception as e:
            logger.warning(f"Error reading applied_jobs.csv: {e}")

    external_jobs = []
    if os.path.isfile(ext_csv):
        try:
            with open(ext_csv, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                    if cleaned.get("Job ID") or cleaned.get("Title") or cleaned.get("Company"):
                        tier = cleaned.get("Priority Tier", "Tier 3")
                        external_jobs.append({
                            "date_discovered": cleaned.get("Date Discovered", ""),
                            "job_id": cleaned.get("Job ID", ""),
                            "company": cleaned.get("Company", ""),
                            "clean_company": cleaned.get("Company", ""),
                            "title": cleaned.get("Title", ""),
                            "clean_title": cleaned.get("Title", ""),
                            "location": cleaned.get("Location", ""),
                            "is_remote": "remote" in cleaned.get("Location", "").lower(),
                            "priority_tier": tier,
                            "priority_score": int(cleaned.get("Priority Score", 0) or 0),
                            "experience": cleaned.get("Experience", ""),
                            "platform_url": cleaned.get("Naukri URL", ""),
                            "external_apply_url": cleaned.get("Direct Apply URL", ""),
                            "status": cleaned.get("Status", "Pending"),
                            "notes": cleaned.get("Notes", ""),
                            "platform": "linkedin" if "linkedin" in base_dir.lower() else "naukri",
                            "skills": [],
                        })
        except Exception as e:
            logger.warning(f"Error reading external_jobs.csv: {e}")

    total_apps = len(applied_jobs)
    companies = {j["clean_company"] for j in applied_jobs if j["clean_company"]}
    remote_apps = sum(1 for j in applied_jobs if j["is_remote"])
    remote_pct = round(remote_apps * 100.0 / total_apps, 1) if total_apps else 0.0
    tier1 = sum(1 for j in external_jobs if "Tier 1" in j["priority_tier"])

    kpis_all = {
        "total_applications": total_apps,
        "naukri_applications": total_apps,
        "linkedin_applications": 0,
        "indeed_applications": 0,
        "unique_companies": len(companies),
        "remote_application_pct": remote_pct,
        "oldest_application": applied_jobs[-1]["date"] if applied_jobs else None,
        "latest_application": applied_jobs[0]["date"] if applied_jobs else None,
        "total_external_jobs": len(external_jobs),
        "tier1_external_jobs": tier1,
        "pending_external_jobs": len(external_jobs),
        "screening_questions_count": 0,
        "skills_tracked_count": 0,
    }

    return {
        "kpis": {
            "all": kpis_all,
            "naukri": kpis_all,
            "linkedin": {k: 0 for k in kpis_all},
            "indeed": {k: 0 for k in kpis_all},
        },
        "applied_jobs": applied_jobs,
        "external_jobs": external_jobs,
        "skills_demand": [],
        "screening_questions": [],
        "timeline": [],
        "top_companies": [],
        "top_locations": [],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def extract_dashboard_data(base_dir: str = BASE_DIR, auto_sync: bool = True) -> Dict[str, Any]:
    """
    Extracts unified or local data from CareerAnalyticsDB/DuckDB,
    falling back to DataPipeline/CSV if database is not yet populated.
    """
    db_path = os.path.join(base_dir, "career_analytics.duckdb")
    if not duckdb or not os.path.isfile(db_path):
        return _extract_csv_fallback(base_dir)

    try:
        analytics = CareerAnalyticsDB(db_path=db_path)
        if auto_sync:
            try:
                if not analytics.sync_if_stale(base_dir=base_dir):
                    analytics.sync_recent_applied_jobs()
            except Exception as e:
                logger.debug(f"Auto-sync skipped: {e}")
        con = analytics.get_connection(read_only=True)
    except Exception as e:
        logger.warning(f"Could not connect to DuckDB: {e}; falling back to CSV.")
        return _extract_csv_fallback(base_dir)

    try:
        # 1. KPIs
        kpis_all = analytics.get_kpis(platform="all")
        kpis_naukri = analytics.get_kpis(platform="naukri")
        kpis_linkedin = analytics.get_kpis(platform="linkedin")
        kpis_indeed = analytics.get_kpis(platform="indeed")

        # 2. Applied Jobs (fetch up to 6,000 recent rows with skills)
        applied_rows = con.execute("""
            SELECT strftime(date, '%Y-%m-%d %H:%M') as dt, job_id, title, clean_title,
                   company, clean_company, location, is_remote, is_hybrid,
                   status, job_url, platform, skills
            FROM applied_jobs
            ORDER BY date DESC NULLS LAST
            LIMIT 6000
        """).fetchall()

        applied_jobs = [
            {
                "date": r[0] or "",
                "job_id": r[1] or "",
                "title": r[2] or "",
                "clean_title": r[3] or "",
                "company": r[4] or "",
                "clean_company": r[5] or "",
                "location": r[6] or "",
                "is_remote": bool(r[7]),
                "is_hybrid": bool(r[8]),
                "status": r[9] or "Applied",
                "job_url": r[10] or "",
                "platform": r[11] or "naukri",
                "skills": r[12] if r[12] is not None else [],
            }
            for r in applied_rows
        ]

        # 3. External Jobs
        ext_rows = con.execute("""
            SELECT strftime(date_discovered, '%Y-%m-%d %H:%M') as dt, job_id, company,
                   clean_company, title, clean_title, location, is_remote,
                   priority_tier, priority_score, experience, platform_url,
                   external_apply_url, status, notes, platform, skills
            FROM external_jobs
            ORDER BY priority_score DESC, date_discovered DESC NULLS LAST
            LIMIT 3000
        """).fetchall()

        external_jobs = [
            {
                "date_discovered": r[0] or "",
                "job_id": r[1] or "",
                "company": r[2] or "",
                "clean_company": r[3] or "",
                "title": r[4] or "",
                "clean_title": r[5] or "",
                "location": r[6] or "",
                "is_remote": bool(r[7]),
                "priority_tier": r[8] or "Tier 3",
                "priority_score": int(r[9] or 0),
                "experience": r[10] or "",
                "platform_url": r[11] or "",
                "external_apply_url": r[12] or "",
                "status": r[13] or "Pending",
                "notes": r[14] or "",
                "platform": r[15] or "naukri",
                "skills": r[16] if r[16] is not None else [],
            }
            for r in ext_rows
        ]

        # 4. Skills Demand Table & Charts
        skills_rows = con.execute("""
            SELECT skill, category, total_mentions, applied_count, external_count,
                   question_count, recruiter_count, naukri_count, linkedin_count, indeed_count
            FROM skills_demand
            ORDER BY total_mentions DESC
        """).fetchall()

        skills_demand = [
            {
                "skill": r[0],
                "category": r[1],
                "total_mentions": r[2],
                "applied_count": r[3],
                "external_count": r[4],
                "question_count": r[5],
                "recruiter_count": r[6],
                "naukri_count": r[7],
                "linkedin_count": r[8],
                "indeed_count": r[9],
            }
            for r in skills_rows
        ]

        # 5. Top Interview / Screening Questions
        qa_rows = con.execute("""
            SELECT question, answer, platform, COUNT(*) as frequency
            FROM screening_questions
            WHERE length(trim(question)) > 3
            GROUP BY question, answer, platform
            ORDER BY frequency DESC
            LIMIT 300
        """).fetchall()

        screening_questions = [
            {
                "question": r[0],
                "answer": r[1],
                "platform": r[2],
                "frequency": r[3],
            }
            for r in qa_rows
        ]

        # 6. Timeline Trends (Monthly)
        timeline_rows = con.execute("""
            SELECT strftime(date, '%Y-%m') as period,
                   COUNT(*) as total,
                   COUNT(CASE WHEN platform = 'naukri' THEN 1 END) as naukri_count,
                   COUNT(CASE WHEN platform = 'linkedin' THEN 1 END) as linkedin_count,
                   COUNT(CASE WHEN platform = 'indeed' THEN 1 END) as indeed_count
            FROM applied_jobs
            WHERE date IS NOT NULL
            GROUP BY period
            ORDER BY period ASC
        """).fetchall()

        timeline = [
            {"period": r[0], "total": r[1], "naukri": r[2], "linkedin": r[3], "indeed": r[4]}
            for r in timeline_rows
        ]

        # 7. Top Companies
        company_rows = con.execute("""
            SELECT clean_company, COUNT(*) as cnt,
                   COUNT(CASE WHEN platform = 'naukri' THEN 1 END) as nk,
                   COUNT(CASE WHEN platform = 'linkedin' THEN 1 END) as li,
                   COUNT(CASE WHEN platform = 'indeed' THEN 1 END) as ind
            FROM applied_jobs
            GROUP BY clean_company
            ORDER BY cnt DESC
            LIMIT 15
        """).fetchall()

        top_companies = [
            {"company": r[0], "total": r[1], "naukri": r[2], "linkedin": r[3], "indeed": r[4]}
            for r in company_rows
        ]

        # 8. Top Locations
        loc_rows = con.execute("""
            SELECT location, COUNT(*) as cnt
            FROM applied_jobs
            WHERE location IS NOT NULL AND location != 'Not specified'
            GROUP BY location
            ORDER BY cnt DESC
            LIMIT 15
        """).fetchall()

        top_locations = [{"location": r[0], "count": r[1]} for r in loc_rows]

        return {
            "kpis": {
                "all": kpis_all,
                "naukri": kpis_naukri,
                "linkedin": kpis_linkedin,
                "indeed": kpis_indeed,
            },
            "applied_jobs": applied_jobs,
            "external_jobs": external_jobs,
            "skills_demand": skills_demand,
            "screening_questions": screening_questions,
            "timeline": timeline,
            "top_companies": top_companies,
            "top_locations": top_locations,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    finally:
        con.close()


def generate_insights_html(output_path: str = INSIGHTS_HTML, **kwargs) -> str:
    """
    Builds the standalone interactive HTML dashboard.
    """
    if "output_html_path" in kwargs:
        output_path = kwargs["output_html_path"]
    data = extract_dashboard_data()
    data_json_str = json.dumps(data, ensure_ascii=False)

    k_all = data.get("kpis", {}).get("all", {})
    init_total_apps = f"{k_all.get('total_applications', len(data.get('applied_jobs', []))):,}"
    nk_apps = k_all.get('naukri_applications', 0)
    li_apps = k_all.get('linkedin_applications', 0)
    ind_apps = k_all.get('indeed_applications', 0)
    init_apps_subtext = f"{nk_apps:,} Naukri • {li_apps:,} LinkedIn • {ind_apps:,} Indeed"
    init_ext_jobs = f"{k_all.get('total_external_jobs', len(data.get('external_jobs', []))):,}"
    init_tier1 = f"{k_all.get('tier1_external_jobs', 0):,} Tier 1 High Priority"
    init_skills_count = f"{k_all.get('skills_tracked_count', len(data.get('skills_demand', []))):,}"
    init_qa_count = f"{k_all.get('screening_questions_count', len(data.get('screening_questions', []))):,}"
    init_companies_count = f"{k_all.get('unique_companies', 0):,}"
    init_remote_pct = f"{k_all.get('remote_application_pct', 0)}%"
    badge_applied = f"{k_all.get('total_applications', len(data.get('applied_jobs', []))):,}"
    badge_ext = f"{k_all.get('total_external_jobs', len(data.get('external_jobs', []))):,}"
    badge_skills = f"{len(data.get('skills_demand', [])):,}"
    badge_qa = f"{len(data.get('screening_questions', [])):,}"

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Career Intelligence & Job Market Analytics (Naukri, LinkedIn & Indeed)</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
  <style>
    :root {{
      --bg-color: #0b0f19;
      --card-bg: #151d2f;
      --card-border: #232f48;
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
      --primary: #38bdf8;
      --primary-hover: #0284c7;
      --accent: #818cf8;
      --naukri-color: #0284c7;
      --linkedin-color: #0a66c2;
      --indeed-color: #2164f3;
      --success: #34d399;
      --warning: #fbbf24;
      --danger: #f87171;
      --purple: #a855f7;
      --tier-1-bg: rgba(251, 191, 36, 0.15);
      --tier-1-border: rgba(251, 191, 36, 0.4);
      --tier-1-text: #fde047;
      --tier-2-bg: rgba(129, 140, 248, 0.15);
      --tier-2-border: rgba(129, 140, 248, 0.4);
      --tier-2-text: #a5b4fc;
      --tier-3-bg: rgba(148, 163, 184, 0.12);
      --tier-3-border: rgba(148, 163, 184, 0.3);
      --tier-3-text: #cbd5e1;
    }}
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    }}
    body {{
      background-color: var(--bg-color);
      color: var(--text-main);
      padding: 24px;
      line-height: 1.5;
    }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 24px;
      flex-wrap: wrap;
      gap: 16px;
      border-bottom: 1px solid var(--card-border);
      padding-bottom: 18px;
    }}
    .title-area h1 {{
      font-size: 1.75rem;
      font-weight: 700;
      background: linear-gradient(135deg, #38bdf8 0%, #818cf8 50%, #c084fc 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      margin-bottom: 4px;
    }}
    .title-area p {{
      color: var(--text-muted);
      font-size: 0.9rem;
    }}
    .platform-switcher {{
      display: flex;
      background: #111827;
      border: 1px solid var(--card-border);
      border-radius: 10px;
      padding: 4px;
      gap: 4px;
    }}
    .platform-btn {{
      background: transparent;
      border: none;
      color: var(--text-muted);
      padding: 8px 16px;
      border-radius: 8px;
      font-size: 0.88rem;
      font-weight: 600;
      cursor: pointer;
      display: flex;
      align-items: center;
      gap: 8px;
      transition: all 0.2s;
    }}
    .platform-btn:hover {{
      color: var(--text-main);
      background: rgba(255, 255, 255, 0.05);
    }}
    .platform-btn.active {{
      background: var(--primary);
      color: #0b0f19;
      box-shadow: 0 2px 8px rgba(56, 189, 248, 0.35);
    }}
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}
    .stat-card {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 12px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      position: relative;
      overflow: hidden;
    }}
    .stat-card::after {{
      content: "";
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 3px;
      background: linear-gradient(90deg, var(--primary), var(--accent));
      opacity: 0.7;
    }}
    .stat-label {{
      font-size: 0.8rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      margin-bottom: 6px;
    }}
    .stat-value {{
      font-size: 1.85rem;
      font-weight: 700;
      color: var(--text-main);
      line-height: 1.2;
    }}
    .stat-subtext {{
      font-size: 0.78rem;
      color: var(--text-muted);
      margin-top: 6px;
    }}
    .tabs-nav {{
      display: flex;
      border-bottom: 1px solid var(--card-border);
      margin-bottom: 24px;
      gap: 8px;
      overflow-x: auto;
      padding-bottom: 2px;
    }}
    .tab-btn {{
      background: transparent;
      border: none;
      color: var(--text-muted);
      padding: 10px 18px;
      font-size: 0.95rem;
      font-weight: 600;
      cursor: pointer;
      border-bottom: 3px solid transparent;
      display: flex;
      align-items: center;
      gap: 8px;
      white-space: nowrap;
      transition: all 0.2s;
    }}
    .tab-btn:hover {{
      color: var(--text-main);
    }}
    .tab-btn.active {{
      color: var(--primary);
      border-bottom-color: var(--primary);
    }}
    .tab-badge {{
      background: #1e293b;
      padding: 2px 8px;
      border-radius: 12px;
      font-size: 0.75rem;
      font-weight: 700;
      color: var(--text-muted);
      border: 1px solid var(--card-border);
    }}
    .tab-btn.active .tab-badge {{
      background: rgba(56, 189, 248, 0.15);
      color: var(--primary);
      border-color: rgba(56, 189, 248, 0.4);
    }}
    .charts-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
      gap: 20px;
      margin-bottom: 24px;
    }}
    .chart-card {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 12px;
      padding: 20px;
      display: flex;
      flex-direction: column;
    }}
    .chart-card h3 {{
      font-size: 1.05rem;
      font-weight: 600;
      margin-bottom: 14px;
      color: var(--text-main);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .chart-wrapper {{
      position: relative;
      flex-grow: 1;
      min-height: 280px;
      width: 100%;
    }}
    .filter-bar {{
      display: flex;
      gap: 12px;
      margin-bottom: 16px;
      flex-wrap: wrap;
      align-items: center;
    }}
    .search-input {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      color: var(--text-main);
      padding: 10px 14px;
      border-radius: 8px;
      font-size: 0.9rem;
      flex-grow: 1;
      min-width: 240px;
      outline: none;
    }}
    .search-input:focus {{
      border-color: var(--primary);
      box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.2);
    }}
    .select-input {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      color: var(--text-main);
      padding: 10px 14px;
      border-radius: 8px;
      font-size: 0.9rem;
      outline: none;
      cursor: pointer;
    }}
    .category-pills {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }}
    .cat-pill {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      color: var(--text-muted);
      padding: 6px 14px;
      border-radius: 20px;
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s;
    }}
    .cat-pill:hover {{
      color: var(--text-main);
      border-color: var(--primary);
    }}
    .cat-pill.active {{
      background: rgba(56, 189, 248, 0.15);
      border-color: var(--primary);
      color: var(--primary);
    }}
    .table-container {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 12px;
      overflow-x: auto;
      margin-bottom: 20px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
      text-align: left;
    }}
    th {{
      background: #111827;
      padding: 12px 16px;
      color: var(--text-muted);
      font-weight: 600;
      text-transform: uppercase;
      font-size: 0.75rem;
      letter-spacing: 0.05em;
      border-bottom: 1px solid var(--card-border);
      cursor: pointer;
      user-select: none;
    }}
    th:hover {{
      color: var(--text-main);
    }}
    td {{
      padding: 12px 16px;
      border-bottom: 1px solid var(--card-border);
      color: var(--text-main);
    }}
    tr:last-child td {{
      border-bottom: none;
    }}
    tr:hover td {{
      background-color: rgba(255, 255, 255, 0.02);
    }}
    .badge {{
      display: inline-block;
      padding: 3px 8px;
      border-radius: 6px;
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
    }}
    .badge-naukri {{
      background: rgba(2, 132, 199, 0.15);
      border: 1px solid rgba(2, 132, 199, 0.4);
      color: #38bdf8;
    }}
    .badge-linkedin {{
      background: rgba(10, 102, 194, 0.15);
      border: 1px solid rgba(10, 102, 194, 0.4);
      color: #60a5fa;
    }}
    .badge-indeed {{
      background: rgba(33, 100, 243, 0.15);
      border: 1px solid rgba(33, 100, 243, 0.4);
      color: #93c5fd;
    }}
    .badge-tier1 {{
      background: var(--tier-1-bg);
      border: 1px solid var(--tier-1-border);
      color: var(--tier-1-text);
    }}
    .badge-tier2 {{
      background: var(--tier-2-bg);
      border: 1px solid var(--tier-2-border);
      color: var(--tier-2-text);
    }}
    .badge-tier3 {{
      background: var(--tier-3-bg);
      border: 1px solid var(--tier-3-border);
      color: var(--tier-3-text);
    }}
    .badge-remote {{
      background: rgba(52, 211, 153, 0.15);
      border: 1px solid rgba(52, 211, 153, 0.4);
      color: var(--success);
    }}
    .skill-tag {{
      display: inline-block;
      background: #1e293b;
      border: 1px solid #334155;
      color: #cbd5e1;
      padding: 2px 7px;
      border-radius: 4px;
      font-size: 0.72rem;
      margin: 2px 2px;
    }}
    .action-link {{
      color: var(--primary);
      text-decoration: none;
      font-weight: 600;
    }}
    .action-link:hover {{
      text-decoration: underline;
    }}
    .pagination-bar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 12px 16px;
      color: var(--text-muted);
      font-size: 0.85rem;
    }}
    .page-nav-btns {{
      display: flex;
      gap: 6px;
    }}
    .page-btn {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      color: var(--text-main);
      padding: 6px 12px;
      border-radius: 6px;
      cursor: pointer;
      font-size: 0.82rem;
    }}
    .page-btn:hover:not(:disabled) {{
      background: #1e293b;
      border-color: var(--primary);
    }}
    .page-btn.active {{
      background: var(--primary);
      color: #0b0f19;
      font-weight: 700;
    }}
    .page-btn:disabled {{
      opacity: 0.4;
      cursor: not-allowed;
    }}
  </style>
</head>
<body>

  <!-- HEADER -->
  <div class="header">
    <div class="title-area">
      <h1>🚀 Career Intelligence & Tech Skills Analytics</h1>
      <p>Symmetric cross-platform intelligence across Naukri, LinkedIn & Indeed • Generated: <span id="gen-time">{data['generated_at']}</span></p>
    </div>
    <div class="platform-switcher">
      <button class="platform-btn active" id="btnPlatAll" onclick="setPlatformScope('all')">🌐 All Platforms (Unified)</button>
      <button class="platform-btn" id="btnPlatNaukri" onclick="setPlatformScope('naukri')">🔵 Naukri Only</button>
      <button class="platform-btn" id="btnPlatLinkedin" onclick="setPlatformScope('linkedin')">🔷 LinkedIn Only</button>
      <button class="platform-btn" id="btnPlatIndeed" onclick="setPlatformScope('indeed')">🟠 Indeed Only</button>
    </div>
  </div>

  <!-- STATS KPI GRID -->
  <div class="stats-grid">
    <div class="stat-card">
      <div class="stat-label">Total Applications</div>
      <div class="stat-value" id="kpi-total-apps" style="color: var(--primary);">{init_total_apps}</div>
      <div class="stat-subtext" id="kpi-apps-subtext">{init_apps_subtext}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">External Opportunities</div>
      <div class="stat-value" id="kpi-external-jobs" style="color: var(--warning);">{init_ext_jobs}</div>
      <div class="stat-subtext" id="kpi-ext-subtext">{init_tier1}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Technical Skills Tracked</div>
      <div class="stat-value" id="kpi-skills-count" style="color: var(--success);">{init_skills_count}</div>
      <div class="stat-subtext" id="kpi-skills-subtext">Across job postings & tests</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Screening Questions Logged</div>
      <div class="stat-value" id="kpi-qa-count" style="color: var(--accent);">{init_qa_count}</div>
      <div class="stat-subtext" id="kpi-qa-subtext">Actual interview criteria</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Hiring Employers</div>
      <div class="stat-value" id="kpi-companies-count" style="color: var(--purple);">{init_companies_count}</div>
      <div class="stat-subtext">Distinct companies applied to</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Remote / WFH Share</div>
      <div class="stat-value" id="kpi-remote-pct" style="color: #38bdf8;">{init_remote_pct}</div>
      <div class="stat-subtext">Remote-first application pace</div>
    </div>
  </div>

  <!-- NAVIGATION TABS -->
  <div class="tabs-nav">
    <button class="tab-btn active" id="tabBtnApplied" onclick="switchMainTab('applied')">
      📝 Applied Jobs History <span class="tab-badge" id="badgeAppliedCount">{badge_applied}</span>
    </button>
    <button class="tab-btn" id="tabBtnExternal" onclick="switchMainTab('external')">
      🎯 External Opportunities Tracker <span class="tab-badge" id="badgeExternalCount">{badge_ext}</span>
    </button>
    <button class="tab-btn" id="tabBtnSkills" onclick="switchMainTab('skills')">
      🔥 Tech Skills Market Intelligence <span class="tab-badge" id="badgeSkillsCount">{badge_skills}</span>
    </button>
    <button class="tab-btn" id="tabBtnFunnel" onclick="switchMainTab('funnel')">
      📈 Application Velocity & Demographics
    </button>
    <button class="tab-btn" id="tabBtnQA" onclick="switchMainTab('qa')">
      ❓ Interview & Screening Q&A <span class="tab-badge" id="badgeQACount">{badge_qa}</span>
    </button>
  </div>

  <!-- ===================================================================== -->
  <!-- TAB 1: TECH SKILLS INTELLIGENCE                                       -->
  <!-- ===================================================================== -->
  <div id="tabViewSkills" style="display: none;">
    <div class="charts-grid">
      <div class="chart-card">
        <h3>Top Technical Skills Market Demand (Mentions) <span style="font-size: 0.8rem; color: var(--text-muted);">Horizontal Bar</span></h3>
        <div class="chart-wrapper">
          <canvas id="topSkillsChart"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <h3>Skills Share by Category <span style="font-size: 0.8rem; color: var(--text-muted);">Doughnut</span></h3>
        <div class="chart-wrapper">
          <canvas id="skillsCategoryChart"></canvas>
        </div>
      </div>
    </div>

    <!-- Category Pills Filter -->
    <div class="category-pills" id="categoryPillsContainer"></div>

    <!-- Skills Table Filter Bar -->
    <div class="filter-bar">
      <input type="text" id="skillSearchInput" class="search-input" placeholder="Search technical skill (e.g. Python, Databricks, Snowflake, PySpark, Airflow)..." oninput="renderSkillsTable()">
      <span id="skillTableStats" style="color: var(--text-muted); font-size: 0.85rem;"></span>
    </div>

    <div class="table-container">
      <table id="skillsTable">
        <thead>
          <tr>
            <th onclick="sortSkills('total_mentions')">Rank</th>
            <th onclick="sortSkills('skill')">Technical Skill</th>
            <th onclick="sortSkills('category')">Category</th>
            <th onclick="sortSkills('total_mentions')">Total Mentions ▼</th>
            <th onclick="sortSkills('applied_count')">Applied</th>
            <th onclick="sortSkills('external_count')">External</th>
            <th onclick="sortSkills('question_count')">Screening Q&A</th>
            <th onclick="sortSkills('naukri_count')">Naukri</th>
            <th onclick="sortSkills('linkedin_count')">LinkedIn</th>
            <th>Market Skew</th>
          </tr>
        </thead>
        <tbody id="skillsTableBody"></tbody>
      </table>
    </div>
  </div>

  <!-- ===================================================================== -->
  <!-- TAB 2: APPLICATION VELOCITY & DEMOGRAPHICS                            -->
  <!-- ===================================================================== -->
  <div id="tabViewFunnel" style="display: none;">
    <div class="charts-grid">
      <div class="chart-card">
        <h3>Monthly Application Volume & Growth</h3>
        <div class="chart-wrapper">
          <canvas id="timelineChart"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <h3>Top 10 Hiring Companies Applied To</h3>
        <div class="chart-wrapper">
          <canvas id="companiesChart"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <h3>Top Geographic Hiring Locations</h3>
        <div class="chart-wrapper">
          <canvas id="locationsChart"></canvas>
        </div>
      </div>
      <div class="chart-card">
        <h3>Workplace Flexibility (Remote vs Hybrid vs On-site)</h3>
        <div class="chart-wrapper">
          <canvas id="remoteDoughnutChart"></canvas>
        </div>
      </div>
    </div>
  </div>

  <!-- ===================================================================== -->
  <!-- TAB 3: APPLIED JOBS HISTORY                                           -->
  <!-- ===================================================================== -->
  <div id="tabViewApplied" style="display: block;">
    <div class="filter-bar">
      <input type="text" id="appliedSearchInput" class="search-input" placeholder="Search by title, company, location, or skill..." oninput="handleAppliedFilter()">
      <select id="appliedStatusFilter" class="select-input" onchange="handleAppliedFilter()">
        <option value="all">All Application Statuses</option>
        <option value="applied">Applied (Direct / Easy Apply)</option>
        <option value="historical">Historical Applications</option>
        <option value="skipped">External Skipped</option>
      </select>
      <select id="appliedPageSizeSelect" class="select-input" onchange="changeAppliedPageSize(this.value)">
        <option value="25">25 per page</option>
        <option value="50">50 per page</option>
        <option value="100">100 per page</option>
      </select>
    </div>

    <div class="table-container">
      <table id="appliedJobsTable">
        <thead>
          <tr>
            <th onclick="sortApplied('date')">Date ▼</th>
            <th>Platform</th>
            <th onclick="sortApplied('clean_title')">Job Title</th>
            <th onclick="sortApplied('clean_company')">Company</th>
            <th onclick="sortApplied('location')">Location</th>
            <th onclick="sortApplied('status')">Status</th>
            <th>Detected Skills</th>
            <th>Job Link</th>
          </tr>
        </thead>
        <tbody id="appliedTableBody"></tbody>
      </table>
      <div class="pagination-bar">
        <span id="appliedPageInfo"></span>
        <div class="page-nav-btns" id="appliedPageNav"></div>
      </div>
    </div>
  </div>

  <!-- ===================================================================== -->
  <!-- TAB 4: EXTERNAL OPPORTUNITIES TRACKER                                 -->
  <!-- ===================================================================== -->
  <div id="tabViewExternal" style="display: none;">
    <div class="filter-bar">
      <input type="text" id="extSearchInput" class="search-input" placeholder="Search external roles by company, title, or skills..." oninput="handleExtFilter()">
      <select id="extTierFilter" class="select-input" onchange="handleExtFilter()">
        <option value="all">All Priority Tiers</option>
        <option value="Tier 1">⭐ Tier 1 (High Priority)</option>
        <option value="Tier 2">Tier 2 (Good Fit)</option>
        <option value="Tier 3">Tier 3 (Standard)</option>
      </select>
      <select id="extPageSizeSelect" class="select-input" onchange="changeExtPageSize(this.value)">
        <option value="25">25 per page</option>
        <option value="50">50 per page</option>
        <option value="100">100 per page</option>
      </select>
    </div>

    <div class="table-container">
      <table id="externalJobsTable">
        <thead>
          <tr>
            <th onclick="sortExt('date_discovered')">Date ▼</th>
            <th onclick="sortExt('priority_score')">Priority</th>
            <th>Platform</th>
            <th onclick="sortExt('clean_company')">Company</th>
            <th onclick="sortExt('clean_title')">Job Title</th>
            <th>Location</th>
            <th>Experience</th>
            <th>Detected Skills</th>
            <th>Status</th>
            <th>Apply URL</th>
          </tr>
        </thead>
        <tbody id="externalTableBody"></tbody>
      </table>
      <div class="pagination-bar">
        <span id="extPageInfo"></span>
        <div class="page-nav-btns" id="extPageNav"></div>
      </div>
    </div>
  </div>

  <!-- ===================================================================== -->
  <!-- TAB 5: INTERVIEW SCREENING Q&A                                        -->
  <!-- ===================================================================== -->
  <div id="tabViewQA" style="display: none;">
    <div class="filter-bar">
      <input type="text" id="qaSearchInput" class="search-input" placeholder="Search screening questions (e.g. Python, salary, notice period, authorization, years)..." oninput="renderQATable()">
      <span id="qaTableStats" style="color: var(--text-muted); font-size: 0.85rem;"></span>
    </div>

    <div class="table-container">
      <table id="qaTable">
        <thead>
          <tr>
            <th>Platform</th>
            <th>Screening / Interview Question</th>
            <th>Candidate Answer</th>
            <th onclick="sortQA('frequency')">Frequency ▼</th>
          </tr>
        </thead>
        <tbody id="qaTableBody"></tbody>
      </table>
    </div>
  </div>

  <!-- JAVASCRIPT STATE & CHART ENGINE -->
  <script>
    const RAW_DATA = {data_json_str};

    let currentPlatform = 'all'; // 'all', 'naukri', 'linkedin'
    let currentCategoryFilter = 'All';
    let charts = {{}};

    // Pagination & Sorting State
    let appliedPage = 1;
    let appliedPageSize = 25;
    let appliedSortCol = 'date';
    let appliedSortAsc = false;

    let extPage = 1;
    let extPageSize = 25;
    let extSortCol = 'priority_score';
    let extSortAsc = false;

    // 1. Platform Switcher
    function setPlatformScope(plat) {{
      currentPlatform = plat;
      document.getElementById('btnPlatAll').classList.toggle('active', plat === 'all');
      document.getElementById('btnPlatNaukri').classList.toggle('active', plat === 'naukri');
      document.getElementById('btnPlatLinkedin').classList.toggle('active', plat === 'linkedin');
      document.getElementById('btnPlatIndeed').classList.toggle('active', plat === 'indeed');

      updateKPIs();
      renderAllCharts();
      renderSkillsTable();
      handleAppliedFilter();
      handleExtFilter();
      renderQATable();
    }}

    // 2. Tab Navigation
    function switchMainTab(tabId) {{
      const tabs = ['applied', 'external', 'skills', 'funnel', 'qa'];
      tabs.forEach(t => {{
        const btn = document.getElementById('tabBtn' + t.charAt(0).toUpperCase() + t.slice(1));
        const view = document.getElementById('tabView' + t.charAt(0).toUpperCase() + t.slice(1));
        if (btn) btn.classList.toggle('active', t === tabId);
        if (view) view.style.display = (t === tabId) ? 'block' : 'none';
      }});
      if (tabId === 'skills' || tabId === 'funnel') {{
        renderAllCharts();
      }}
    }}

    // 3. Update KPIs
    function updateKPIs() {{
      const kpis = RAW_DATA.kpis[currentPlatform] || RAW_DATA.kpis.all;

      document.getElementById('kpi-total-apps').textContent = (kpis.total_applications || 0).toLocaleString();
      let appSub = `${{(kpis.unique_companies || 0).toLocaleString()}} hiring employers`;
      if (currentPlatform === 'all') {{
        appSub = `${{(kpis.naukri_applications || 0).toLocaleString()}} Naukri • ${{(kpis.linkedin_applications || 0).toLocaleString()}} LinkedIn • ${{(kpis.indeed_applications || 0).toLocaleString()}} Indeed`;
      }}
      document.getElementById('kpi-apps-subtext').textContent = appSub;

      document.getElementById('kpi-external-jobs').textContent = (kpis.total_external_jobs || 0).toLocaleString();
      document.getElementById('kpi-ext-subtext').textContent = `${{kpis.tier1_external_jobs || 0}} Tier 1 High Priority`;

      document.getElementById('kpi-skills-count').textContent = (kpis.skills_tracked_count || RAW_DATA.skills_demand.length).toLocaleString();
      document.getElementById('kpi-qa-count').textContent = (kpis.screening_questions_count || 0).toLocaleString();
      document.getElementById('kpi-companies-count').textContent = (kpis.unique_companies || 0).toLocaleString();
      document.getElementById('kpi-remote-pct').textContent = (kpis.remote_application_pct || 0) + '%';

      // Badges
      document.getElementById('badgeSkillsCount').textContent = RAW_DATA.skills_demand.length;
      document.getElementById('badgeAppliedCount').textContent = (kpis.total_applications || 0).toLocaleString();
      document.getElementById('badgeExternalCount').textContent = (kpis.total_external_jobs || 0).toLocaleString();
      document.getElementById('badgeQACount').textContent = RAW_DATA.screening_questions.length.toLocaleString();
    }}

    // 4. Render Category Pills
    function initCategoryPills() {{
      const cats = ['All', ...new Set(RAW_DATA.skills_demand.map(s => s.category))].sort();
      const cont = document.getElementById('categoryPillsContainer');
      cont.innerHTML = cats.map(c =>
        `<button class="cat-pill ${{c === currentCategoryFilter ? 'active' : ''}}" onclick="setCategoryFilter('${{c}}')">${{c}}</button>`
      ).join('');
    }}

    function setCategoryFilter(cat) {{
      currentCategoryFilter = cat;
      document.querySelectorAll('.cat-pill').forEach(el => {{
        el.classList.toggle('active', el.textContent === cat);
      }});
      renderSkillsTable();
      renderTopSkillsChart();
    }}

    // 5. Render Skills Table
    function renderSkillsTable() {{
      const query = (document.getElementById('skillSearchInput').value || '').toLowerCase();
      let list = RAW_DATA.skills_demand;

      if (currentCategoryFilter !== 'All') {{
        list = list.filter(s => s.category === currentCategoryFilter);
      }}
      if (query) {{
        list = list.filter(s => s.skill.toLowerCase().includes(query) || s.category.toLowerCase().includes(query));
      }}

      // Filter by platform count if filtered
      if (currentPlatform === 'naukri') {{
        list = list.filter(s => (s.naukri_count || 0) > 0);
      }} else if (currentPlatform === 'linkedin') {{
        list = list.filter(s => (s.linkedin_count || 0) > 0);
      }} else if (currentPlatform === 'indeed') {{
        list = list.filter(s => (s.indeed_count || 0) > 0);
      }}

      document.getElementById('skillTableStats').textContent = `Showing ${{list.length}} technical skills`;

      const tbody = document.getElementById('skillsTableBody');
      tbody.innerHTML = list.map((s, idx) => {{
        const tot = s.total_mentions || 0;
        const nk = s.naukri_count || 0;
        const li = s.linkedin_count || 0;
        const nkPct = tot ? Math.round(nk * 100 / tot) : 0;
        const liPct = tot ? Math.round(li * 100 / tot) : 0;

        let skewBadge = '<span class="badge" style="background: rgba(52, 211, 153, 0.15); color: #34d399;">Balanced</span>';
        if (nkPct >= 65) skewBadge = '<span class="badge badge-naukri">Naukri Favored</span>';
        else if (liPct >= 65) skewBadge = '<span class="badge badge-linkedin">LinkedIn Favored</span>';

        return `<tr>
          <td><strong style="color: var(--primary);">#${{idx + 1}}</strong></td>
          <td><strong>${{s.skill}}</strong></td>
          <td><span style="color: var(--text-muted); font-size: 0.85rem;">${{s.category}}</span></td>
          <td><strong style="font-size: 1rem; color: #f8fafc;">${{tot.toLocaleString()}}</strong></td>
          <td>${{s.applied_count || 0}}</td>
          <td>${{s.external_count || 0}}</td>
          <td>${{s.question_count || 0}}</td>
          <td><span style="color: #38bdf8;">${{nk}}</span></td>
          <td><span style="color: #60a5fa;">${{li}}</span></td>
          <td>${{skewBadge}}</td>
        </tr>`;
      }}).join('');
    }}

    // 6. Charts Initializer
    function renderAllCharts() {{
      if (typeof Chart === 'undefined') {{
        console.warn('Chart.js library is not loaded or browser is offline. Skipping chart rendering.');
        return;
      }}
      try {{
        renderTopSkillsChart();
        renderSkillsCategoryChart();
        renderTimelineChart();
        renderCompaniesChart();
        renderLocationsChart();
        renderRemoteDoughnut();
      }} catch (err) {{
        console.error('Error rendering charts:', err);
      }}
    }}

    function renderTopSkillsChart() {{
      const ctx = document.getElementById('topSkillsChart').getContext('2d');
      if (charts.topSkills) charts.topSkills.destroy();

      let items = RAW_DATA.skills_demand;
      if (currentCategoryFilter !== 'All') {{
        items = items.filter(s => s.category === currentCategoryFilter);
      }}
      items = items.slice(0, 15);

      const labels = items.map(s => s.skill);
      const dataNaukri = items.map(s => s.naukri_count || 0);
      const dataLinkedIn = items.map(s => s.linkedin_count || 0);
      const dataIndeed = items.map(s => s.indeed_count || 0);

      charts.topSkills = new Chart(ctx, {{
        type: 'bar',
        data: {{
          labels: labels,
          datasets: [
            {{
              label: 'Naukri Mentions',
              data: dataNaukri,
              backgroundColor: '#0284c7',
              borderRadius: 4,
            }},
            {{
              label: 'LinkedIn Mentions',
              data: dataLinkedIn,
              backgroundColor: '#38bdf8',
              borderRadius: 4,
            }},
            {{
              label: 'Indeed Mentions',
              data: dataIndeed,
              backgroundColor: '#2164f3',
              borderRadius: 4,
            }}
          ]
        }},
        options: {{
          indexAxis: 'y',
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{
            legend: {{ position: 'top', labels: {{ color: '#94a3b8' }} }}
          }},
          scales: {{
            x: {{ stacked: true, grid: {{ color: '#232f48' }}, ticks: {{ color: '#94a3b8' }} }},
            y: {{ stacked: true, grid: {{ display: false }}, ticks: {{ color: '#f8fafc', font: {{ weight: '600' }} }} }}
          }}
        }}
      }});
    }}

    function renderSkillsCategoryChart() {{
      const ctx = document.getElementById('skillsCategoryChart').getContext('2d');
      if (charts.skillsCat) charts.skillsCat.destroy();

      const catCounts = {{}};
      RAW_DATA.skills_demand.forEach(s => {{
        catCounts[s.category] = (catCounts[s.category] || 0) + (s.total_mentions || 0);
      }});

      const labels = Object.keys(catCounts);
      const data = Object.values(catCounts);

      charts.skillsCat = new Chart(ctx, {{
        type: 'doughnut',
        data: {{
          labels: labels,
          datasets: [{{
            data: data,
            backgroundColor: [
              '#38bdf8', '#818cf8', '#a855f7', '#34d399', '#fbbf24',
              '#f87171', '#fb923c', '#4ade80', '#2dd4bf', '#e879f9'
            ],
            borderColor: '#151d2f',
            borderWidth: 2
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{
            legend: {{ position: 'right', labels: {{ color: '#94a3b8', boxWidth: 12 }} }}
          }}
        }}
      }});
    }}

    function renderTimelineChart() {{
      const ctx = document.getElementById('timelineChart').getContext('2d');
      if (charts.timeline) charts.timeline.destroy();

      const labels = RAW_DATA.timeline.map(t => t.period);
      const totalData = RAW_DATA.timeline.map(t => currentPlatform === 'naukri' ? t.naukri : (currentPlatform === 'linkedin' ? t.linkedin : (currentPlatform === 'indeed' ? (t.indeed || 0) : t.total)));

      charts.timeline = new Chart(ctx, {{
        type: 'line',
        data: {{
          labels: labels,
          datasets: [{{
            label: 'Monthly Applications',
            data: totalData,
            borderColor: '#38bdf8',
            backgroundColor: 'rgba(56, 189, 248, 0.15)',
            fill: true,
            tension: 0.35,
            pointRadius: 4,
            pointHoverRadius: 6,
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{
            legend: {{ display: false }}
          }},
          scales: {{
            x: {{ grid: {{ color: '#232f48' }}, ticks: {{ color: '#94a3b8' }} }},
            y: {{ grid: {{ color: '#232f48' }}, ticks: {{ color: '#94a3b8' }} }}
          }}
        }}
      }});
    }}

    function renderCompaniesChart() {{
      const ctx = document.getElementById('companiesChart').getContext('2d');
      if (charts.companies) charts.companies.destroy();

      const top10 = RAW_DATA.top_companies.slice(0, 10);
      const labels = top10.map(c => c.company);
      const data = top10.map(c => currentPlatform === 'naukri' ? c.naukri : (currentPlatform === 'linkedin' ? c.linkedin : (currentPlatform === 'indeed' ? (c.indeed || 0) : c.total)));

      charts.companies = new Chart(ctx, {{
        type: 'bar',
        data: {{
          labels: labels,
          datasets: [{{
            data: data,
            backgroundColor: '#818cf8',
            borderRadius: 6
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{ legend: {{ display: false }} }},
          scales: {{
            x: {{ grid: {{ display: false }}, ticks: {{ color: '#94a3b8', maxRotation: 45 }} }},
            y: {{ grid: {{ color: '#232f48' }}, ticks: {{ color: '#94a3b8' }} }}
          }}
        }}
      }});
    }}

    function renderLocationsChart() {{
      const ctx = document.getElementById('locationsChart').getContext('2d');
      if (charts.locations) charts.locations.destroy();

      const top8 = RAW_DATA.top_locations.slice(0, 8);
      const labels = top8.map(l => l.location);
      const data = top8.map(l => l.count);

      charts.locations = new Chart(ctx, {{
        type: 'bar',
        data: {{
          labels: labels,
          datasets: [{{
            data: data,
            backgroundColor: '#34d399',
            borderRadius: 6
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{ legend: {{ display: false }} }},
          scales: {{
            x: {{ grid: {{ display: false }}, ticks: {{ color: '#94a3b8' }} }},
            y: {{ grid: {{ color: '#232f48' }}, ticks: {{ color: '#94a3b8' }} }}
          }}
        }}
      }});
    }}

    function renderRemoteDoughnut() {{
      const ctx = document.getElementById('remoteDoughnutChart').getContext('2d');
      if (charts.remote) charts.remote.destroy();

      let remote = 0, hybrid = 0, onsite = 0;
      RAW_DATA.applied_jobs.forEach(j => {{
        if (currentPlatform !== 'all' && j.platform !== currentPlatform) return;
        if (j.is_remote) remote++;
        else if (j.is_hybrid) hybrid++;
        else onsite++;
      }});

      charts.remote = new Chart(ctx, {{
        type: 'doughnut',
        data: {{
          labels: ['Remote', 'Hybrid', 'On-Site'],
          datasets: [{{
            data: [remote, hybrid, onsite],
            backgroundColor: ['#34d399', '#818cf8', '#64748b'],
            borderColor: '#151d2f',
            borderWidth: 2
          }}]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{ legend: {{ position: 'right', labels: {{ color: '#94a3b8' }} }} }}
        }}
      }});
    }}

    // 7. Applied Jobs Table Logic
    function handleAppliedFilter() {{
      appliedPage = 1;
      renderAppliedTable();
    }}

    function changeAppliedPageSize(val) {{
      appliedPageSize = parseInt(val);
      appliedPage = 1;
      renderAppliedTable();
    }}

    function sortApplied(col) {{
      if (appliedSortCol === col) appliedSortAsc = !appliedSortAsc;
      else {{ appliedSortCol = col; appliedSortAsc = true; }}
      renderAppliedTable();
    }}

    function renderAppliedTable() {{
      const query = (document.getElementById('appliedSearchInput').value || '').toLowerCase();
      const statusFilter = document.getElementById('appliedStatusFilter').value;

      let list = RAW_DATA.applied_jobs;
      if (currentPlatform !== 'all') {{
        list = list.filter(j => j.platform === currentPlatform);
      }}
      if (statusFilter !== 'all') {{
        list = list.filter(j => j.status.toLowerCase().includes(statusFilter));
      }}
      if (query) {{
        list = list.filter(j =>
          (j.clean_title && j.clean_title.toLowerCase().includes(query)) ||
          (j.clean_company && j.clean_company.toLowerCase().includes(query)) ||
          (j.location && j.location.toLowerCase().includes(query)) ||
          (j.skills && j.skills.some(s => s.toLowerCase().includes(query)))
        );
      }}

      // Sort
      list.sort((a, b) => {{
        let vA = a[appliedSortCol] || '';
        let vB = b[appliedSortCol] || '';
        if (vA < vB) return appliedSortAsc ? -1 : 1;
        if (vA > vB) return appliedSortAsc ? 1 : -1;
        return 0;
      }});

      const total = list.length;
      const start = (appliedPage - 1) * appliedPageSize;
      const end = Math.min(start + appliedPageSize, total);
      const pageSlice = list.slice(start, end);

      const tbody = document.getElementById('appliedTableBody');
      tbody.innerHTML = pageSlice.map(j => {{
        const platBadge = j.platform === 'linkedin'
          ? '<span class="badge badge-linkedin">LinkedIn</span>'
          : (j.platform === 'indeed'
             ? '<span class="badge badge-indeed">Indeed</span>'
             : '<span class="badge badge-naukri">Naukri</span>');
        const locBadge = j.is_remote
          ? '<span class="badge badge-remote">Remote</span>'
          : (j.is_hybrid ? '<span class="badge" style="background:#334155;color:#94a3b8;">Hybrid</span>' : (j.location || ''));
        const skillTags = (j.skills || []).slice(0, 4).map(s => `<span class="skill-tag">${{s}}</span>`).join('');

        return `<tr>
          <td style="font-size:0.82rem; color:var(--text-muted);">${{j.date}}</td>
          <td>${{platBadge}}</td>
          <td><strong>${{j.clean_title}}</strong></td>
          <td>${{j.clean_company}}</td>
          <td>${{locBadge}}</td>
          <td><span style="font-size:0.82rem; color:#cbd5e1;">${{j.status}}</span></td>
          <td>${{skillTags || '<span style=\"color:#64748b;\">-</span>'}}</td>
          <td>${{j.job_url ? `<a class=\"action-link\" href=\"${{j.job_url}}\" target=\"_blank\">Open ↗</a>` : '-'}}</td>
        </tr>`;
      }}).join('');

      document.getElementById('appliedPageInfo').textContent = `Showing ${{start + 1}} to ${{end}} of ${{total.toLocaleString()}} entries`;

      // Pagination buttons
      const maxPages = Math.ceil(total / appliedPageSize) || 1;
      let nav = `<button class="page-btn" onclick="appliedPage=1;renderAppliedTable();" ${{appliedPage===1?'disabled':''}}>« First</button>`;
      nav += `<button class="page-btn" onclick="appliedPage--;renderAppliedTable();" ${{appliedPage===1?'disabled':''}}>‹ Prev</button>`;
      nav += `<span style="padding:6px 12px; font-weight:700;">Page ${{appliedPage}} of ${{maxPages}}</span>`;
      nav += `<button class="page-btn" onclick="appliedPage++;renderAppliedTable();" ${{appliedPage===maxPages?'disabled':''}}>Next ›</button>`;
      nav += `<button class="page-btn" onclick="appliedPage=${{maxPages}};renderAppliedTable();" ${{appliedPage===maxPages?'disabled':''}}>Last »</button>`;
      document.getElementById('appliedPageNav').innerHTML = nav;
    }}

    // 8. External Opportunities Tracker Logic
    function handleExtFilter() {{
      extPage = 1;
      renderExtTable();
    }}

    function changeExtPageSize(val) {{
      extPageSize = parseInt(val);
      extPage = 1;
      renderExtTable();
    }}

    function sortExt(col) {{
      if (extSortCol === col) extSortAsc = !extSortAsc;
      else {{ extSortCol = col; extSortAsc = true; }}
      renderExtTable();
    }}

    function renderExtTable() {{
      const query = (document.getElementById('extSearchInput').value || '').toLowerCase();
      const tierFilter = document.getElementById('extTierFilter').value;

      let list = RAW_DATA.external_jobs;
      if (currentPlatform !== 'all') {{
        list = list.filter(j => j.platform === currentPlatform);
      }}
      if (tierFilter !== 'all') {{
        list = list.filter(j => j.priority_tier.includes(tierFilter));
      }}
      if (query) {{
        list = list.filter(j =>
          (j.clean_title && j.clean_title.toLowerCase().includes(query)) ||
          (j.clean_company && j.clean_company.toLowerCase().includes(query)) ||
          (j.notes && j.notes.toLowerCase().includes(query)) ||
          (j.skills && j.skills.some(s => s.toLowerCase().includes(query)))
        );
      }}

      // Sort
      list.sort((a, b) => {{
        let vA = a[extSortCol];
        let vB = b[extSortCol];
        if (vA < vB) return extSortAsc ? -1 : 1;
        if (vA > vB) return extSortAsc ? 1 : -1;
        return 0;
      }});

      const total = list.length;
      const start = (extPage - 1) * extPageSize;
      const end = Math.min(start + extPageSize, total);
      const pageSlice = list.slice(start, end);

      const tbody = document.getElementById('externalTableBody');
      tbody.innerHTML = pageSlice.map(j => {{
        let badgeTier = '<span class="badge badge-tier3">Tier 3</span>';
        if (j.priority_tier.includes('Tier 1')) badgeTier = '<span class="badge badge-tier1">⭐ Tier 1</span>';
        else if (j.priority_tier.includes('Tier 2')) badgeTier = '<span class="badge badge-tier2">Tier 2</span>';

        const platBadge = j.platform === 'linkedin'
          ? '<span class="badge badge-linkedin">LinkedIn</span>'
          : (j.platform === 'indeed'
             ? '<span class="badge badge-indeed">Indeed</span>'
             : '<span class="badge badge-naukri">Naukri</span>');

        const applyUrl = j.external_apply_url || j.platform_url;
        const skillTags = (j.skills || []).slice(0, 3).map(s => `<span class="skill-tag">${{s}}</span>`).join('');

        return `<tr>
          <td style="font-size:0.82rem; color:var(--text-muted);">${{j.date_discovered || '-'}}</td>
          <td>${{badgeTier}} <strong style="color:var(--text-muted);font-size:0.8rem;">(${{j.priority_score}})</strong></td>
          <td>${{platBadge}}</td>
          <td><strong>${{j.clean_company}}</strong></td>
          <td>${{j.clean_title}}</td>
          <td><span style="font-size:0.85rem; color:var(--text-muted);">${{j.location || '-'}}</span></td>
          <td><span style="font-size:0.82rem;">${{j.experience || '-'}}</span></td>
          <td>${{skillTags || '-'}}</td>
          <td><span style="font-size:0.8rem; color:#cbd5e1;">${{j.status}}</span></td>
          <td>${{applyUrl ? `<a class=\"action-link\" href=\"${{applyUrl}}\" target=\"_blank\">Apply Direct ↗</a>` : '-'}}</td>
        </tr>`;
      }}).join('');

      document.getElementById('extPageInfo').textContent = `Showing ${{start + 1}} to ${{end}} of ${{total.toLocaleString()}} entries`;

      const maxPages = Math.ceil(total / extPageSize) || 1;
      let nav = `<button class="page-btn" onclick="extPage=1;renderExtTable();" ${{extPage===1?'disabled':''}}>« First</button>`;
      nav += `<button class="page-btn" onclick="extPage--;renderExtTable();" ${{extPage===1?'disabled':''}}>‹ Prev</button>`;
      nav += `<span style="padding:6px 12px; font-weight:700;">Page ${{extPage}} of ${{maxPages}}</span>`;
      nav += `<button class="page-btn" onclick="extPage++;renderExtTable();" ${{extPage===maxPages?'disabled':''}}>Next ›</button>`;
      nav += `<button class="page-btn" onclick="extPage=${{maxPages}};renderExtTable();" ${{extPage===maxPages?'disabled':''}}>Last »</button>`;
      document.getElementById('extPageNav').innerHTML = nav;
    }}

    // 9. Interview Screening Q&A Table Logic
    function renderQATable() {{
      const query = (document.getElementById('qaSearchInput').value || '').toLowerCase();
      let list = RAW_DATA.screening_questions;

      if (currentPlatform !== 'all') {{
        list = list.filter(q => q.platform === currentPlatform);
      }}
      if (query) {{
        list = list.filter(q =>
          q.question.toLowerCase().includes(query) ||
          (q.answer && q.answer.toLowerCase().includes(query))
        );
      }}

      document.getElementById('qaTableStats').textContent = `Showing ${{list.length}} interview criteria questions`;

      const tbody = document.getElementById('qaTableBody');
      tbody.innerHTML = list.slice(0, 150).map(q => {{
        const platBadge = q.platform === 'linkedin'
          ? '<span class="badge badge-linkedin">LinkedIn</span>'
          : (q.platform === 'indeed'
             ? '<span class="badge badge-indeed">Indeed</span>'
             : '<span class="badge badge-naukri">Naukri</span>');
        return `<tr>
          <td>${{platBadge}}</td>
          <td><strong>${{q.question}}</strong></td>
          <td><span style="color: var(--primary); font-family: monospace;">${{q.answer || '(unanswered)'}}</span></td>
          <td><strong style="color: var(--warning);">${{q.frequency}}</strong></td>
        </tr>`;
      }}).join('');
    }}

    // Bootstrapping
    document.addEventListener('DOMContentLoaded', () => {{
      updateKPIs();
      handleAppliedFilter();
      handleExtFilter();
      renderSkillsTable();
      renderQATable();
      initCategoryPills();
      renderAllCharts();
    }});
  </script>
</body>
</html>
"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    logger.info(f"✓ Interactive Insights Dashboard generated at: {output_path}")
    return output_path


if __name__ == "__main__":
    generate_insights_html()
