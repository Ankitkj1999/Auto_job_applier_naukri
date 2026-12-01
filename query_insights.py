#!/usr/bin/env python3
"""
query_insights.py - Unified Multi-Platform Career & Skill Insights Engine
==========================================================================
Unified CLI and programmatic query interface for analyzing job market intelligence,
technical skill frequencies, and application metrics symmetrically across
Naukri and LinkedIn repositories.

Usage Examples:
    # 1. Executive Summary Across Platforms
    python query_insights.py --summary

    # 2. Top In-Demand Tech Skills
    python query_insights.py --skills --top 25

    # 3. Filter by Category & Source
    python query_insights.py --skills --category "cloud" --source all
    python query_insights.py --skills --category "programming" --source naukri
    python query_insights.py --skills --category "lakehouse" --source linkedin

    # 4. Side-by-Side Platform Comparison (Naukri vs LinkedIn)
    python query_insights.py --compare

    # 5. Execute Arbitrary SQL Queries (Powered by DuckDB)
    python query_insights.py --sql "SELECT clean_company, count(*) FROM applied_jobs GROUP BY 1 ORDER BY 2 DESC LIMIT 10"

    # 6. Generate Standalone HTML Analytics Dashboard
    python query_insights.py --dashboard

    # 7. Generate Comprehensive Markdown Report
    python query_insights.py --report

    # 8. Re-run ETL Pipeline & Sync Data
    python query_insights.py --sync
"""

import os
import sys
import argparse
from datetime import datetime
from typing import Dict, List, Any, Optional

from analytics_db import CareerAnalyticsDB
from data_pipeline import DataPipeline
from skills_taxonomy import get_taxonomy_categories

# Terminal Color Codes
BOLD = "\033[1m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
PURPLE = "\033[35m"
RED = "\033[31m"
GRAY = "\033[90m"
RESET = "\033[0m"


class InsightsQueryCLI:
    def __init__(self, db_path: Optional[str] = None):
        self.analytics = CareerAnalyticsDB(db_path=db_path)

    # =========================================================================
    # EXECUTIVE SUMMARY
    # =========================================================================

    def print_summary(self, platform: str = "all") -> None:
        """Displays high-level KPIs and platform overview."""
        kpis = self.analytics.get_kpis(platform=platform)
        source_label = "CROSS-PLATFORM (UNIFIED)" if platform == "all" else platform.upper()

        print(f"\n{BOLD}{CYAN}╔══════════════════════════════════════════════════════════════════════════════╗{RESET}")
        print(f"{BOLD}{CYAN}║              CAREER INTELLIGENCE & APPLICATION PERFORMANCE                   ║{RESET}")
        print(f"{BOLD}{CYAN}║                     Scope: {source_label.ljust(48)}  ║{RESET}")
        print(f"{BOLD}{CYAN}╚══════════════════════════════════════════════════════════════════════════════╝{RESET}\n")

        print(f"{BOLD}📊 APPLICATION FUNNEL METRICS:{RESET}")
        print(f"  • {BOLD}Total Applications Tracked:{RESET}  {GREEN}{kpis['total_applications']:,}{RESET}")
        if platform == "all":
            print(f"    - Naukri Applications:         {kpis['naukri_applications']:,} ({kpis['naukri_applications']*100//(kpis['total_applications'] or 1)}%)")
            print(f"    - LinkedIn Applications:       {kpis['linkedin_applications']:,} ({kpis['linkedin_applications']*100//(kpis['total_applications'] or 1)}%)")
        print(f"  • {BOLD}Unique Hiring Companies:{RESET}      {kpis['unique_companies']:,}")
        print(f"  • {BOLD}Remote Application Share:{RESET}      {kpis['remote_application_pct']}%")
        print(f"  • {BOLD}Application History Span:{RESET}      {kpis['oldest_application'] or 'N/A'}  →  {kpis['latest_application'] or 'N/A'}")

        print(f"\n{BOLD}🎯 EXTERNAL SOURCING PIPELINE:{RESET}")
        print(f"  • {BOLD}Total External Jobs Tracked:{RESET}   {YELLOW}{kpis['total_external_jobs']:,}{RESET}")
        print(f"  • {BOLD}Tier 1 High Priority Leads:{RESET}    {PURPLE}{kpis['tier1_external_jobs']:,}{RESET}")
        print(f"  • {BOLD}Pending Applications:{RESET}          {kpis['pending_external_jobs']:,}")

        print(f"\n{BOLD}🧠 MARKET & INTERVIEW INTELLIGENCE:{RESET}")
        print(f"  • {BOLD}Screening Questions Logged:{RESET}   {BLUE}{kpis['screening_questions_count']:,}{RESET}")
        print(f"  • {BOLD}Technical Skills Cataloged:{RESET}   {GREEN}{kpis['skills_tracked_count']:,}{RESET}")

        # Top 5 Skills preview
        top_skills = self.analytics.get_top_skills(platform=platform, top_n=5)
        print(f"\n{BOLD}🔥 TOP 5 IN-DEMAND SKILLS:{RESET}")
        for i, s in enumerate(top_skills, 1):
            bar = "█" * min(30, int(s["total_mentions"] / (top_skills[0]["total_mentions"] or 1) * 30))
            print(f"  {i}. {BOLD}{s['skill'].ljust(16)}{RESET} {CYAN}{str(s['total_mentions']).rjust(5)} mentions{RESET}  {GRAY}{bar}{RESET}")

        # Top 5 Companies preview
        top_comps = self.analytics.get_top_companies(platform=platform, top_n=5)
        print(f"\n{BOLD}🏢 TOP 5 EMPLOYERS APPLIED TO:{RESET}")
        for i, c in enumerate(top_comps, 1):
            print(f"  {i}. {c['company'].ljust(28)} {GREEN}{c['applications']} apps{RESET} ({c['distinct_roles']} distinct roles)")

        print(f"\n{GRAY}{'─' * 78}{RESET}\n")

    # =========================================================================
    # SKILLS TABLE
    # =========================================================================

    def print_skills(
        self,
        category: Optional[str] = None,
        platform: str = "all",
        top_n: int = 20,
    ) -> None:
        """Prints formatted skill demand table."""
        skills = self.analytics.get_top_skills(category=category, platform=platform, top_n=top_n)

        cat_label = f"Category: '{category}'" if category else "All Categories"
        plat_label = "Cross-Platform" if platform == "all" else platform.capitalize()

        print(f"\n{BOLD}{CYAN}=== TECHNICAL SKILLS MARKET DEMAND ({plat_label} | {cat_label} | Top {len(skills)}) ==={RESET}\n")

        header = f"{'Rank':<5} {'Technical Skill':<24} {'Category':<28} {'Total':<7} {'Applied':<8} {'External':<9} {'Q&A':<6} {'Naukri':<7} {'LinkedIn':<8}"
        print(f"{BOLD}{header}{RESET}")
        print(f"{GRAY}{'─' * len(header)}{RESET}")

        for idx, s in enumerate(skills, 1):
            rank_str = f"#{idx}"
            skill_str = s["skill"][:23]
            cat_str = s["category"][:27]
            tot_str = f"{s['total_mentions']:,}"
            app_str = f"{s['applied_count']:,}"
            ext_str = f"{s['external_count']:,}"
            qa_str = f"{s['question_count']:,}"
            nk_str = f"{s['naukri_count']:,}"
            li_str = f"{s['linkedin_count']:,}"

            # Color highlight for top 5
            c_skill = f"{GREEN}{skill_str}{RESET}" if idx <= 5 else skill_str

            print(f"{rank_str:<5} {c_skill:<33} {cat_str:<28} {BOLD}{tot_str:<7}{RESET} {app_str:<8} {ext_str:<9} {qa_str:<6} {nk_str:<7} {li_str:<8}")

        print(f"{GRAY}{'─' * len(header)}{RESET}\n")

    # =========================================================================
    # PLATFORM COMPARISON
    # =========================================================================

    def print_platform_comparison(self, top_n: int = 20) -> None:
        """Side-by-side comparison of Naukri vs LinkedIn skill demand and trends."""
        con = self.analytics.get_connection(read_only=True)
        try:
            query = f"""
                SELECT skill, category, total_mentions, naukri_count, linkedin_count,
                       ROUND(naukri_count * 100.0 / NULLIF(total_mentions, 0), 1) as naukri_pct,
                       ROUND(linkedin_count * 100.0 / NULLIF(total_mentions, 0), 1) as linkedin_pct
                FROM skills_demand
                ORDER BY total_mentions DESC
                LIMIT {top_n}
            """
            rows = con.execute(query).fetchall()

            print(f"\n{BOLD}{CYAN}=== SIDE-BY-SIDE PLATFORM COMPARISON: NAUKRI VS LINKEDIN (Top {top_n}) ==={RESET}\n")
            header = f"{'Skill':<22} {'Total':<7} {'Naukri':<8} {'Naukri %':<10} {'LinkedIn':<9} {'LinkedIn %':<11} {'Platform Skew':<18}"
            print(f"{BOLD}{header}{RESET}")
            print(f"{GRAY}{'─' * len(header)}{RESET}")

            for r in rows:
                skill = r[0]
                tot = r[2]
                nk = r[3]
                li = r[4]
                nk_pct = r[5] or 0.0
                li_pct = r[6] or 0.0

                if nk_pct >= 60.0:
                    skew = f"{BLUE}Naukri Dominant{RESET}"
                elif li_pct >= 60.0:
                    skew = f"{PURPLE}LinkedIn Dominant{RESET}"
                else:
                    skew = f"{GREEN}Balanced Demand{RESET}"

                print(f"{skill:<22} {tot:<7} {nk:<8} {nk_pct:<10.1f} {li:<9} {li_pct:<11.1f} {skew}")

            print(f"{GRAY}{'─' * len(header)}{RESET}\n")
        finally:
            con.close()

    # =========================================================================
    # ARBITRARY SQL RUNNER
    # =========================================================================

    def run_sql(self, query: str) -> None:
        """Executes arbitrary SQL query and prints tabular results."""
        cols, rows = self.analytics.execute_sql(query)
        if not cols:
            print(f"{YELLOW}Query executed successfully. (0 rows returned){RESET}")
            return

        print(f"\n{BOLD}{CYAN}=== SQL QUERY RESULTS ({len(rows)} rows) ==={RESET}")
        print(f"{GRAY}Query: {query}{RESET}\n")

        # Compute column widths
        widths = [len(c) for c in cols]
        str_rows = []
        for r in rows:
            row_strs = [str(val if val is not None else "") for val in r]
            str_rows.append(row_strs)
            for i, val_s in enumerate(row_strs):
                widths[i] = max(widths[i], min(40, len(val_s)))

        # Header
        hdr_line = " | ".join(c.ljust(widths[i]) for i, c in enumerate(cols))
        sep_line = "-+-".join("-" * widths[i] for i in range(len(cols)))
        print(f"{BOLD}{hdr_line}{RESET}")
        print(f"{GRAY}{sep_line}{RESET}")

        # Rows (limit terminal output to 100 rows for readability)
        for r in str_rows[:100]:
            print(" | ".join(r[i][:40].ljust(widths[i]) for i in range(len(cols))))

        if len(str_rows) > 100:
            print(f"\n{GRAY}... and {len(str_rows) - 100} more rows (output truncated to 100){RESET}")
        print()

    # =========================================================================
    # MARKDOWN REPORT GENERATOR
    # =========================================================================

    def generate_report(self, output_path: str = "skill_demand_report.md") -> str:
        """Generates comprehensive Markdown report of skills demand and market intelligence."""
        kpis = self.analytics.get_kpis(platform="all")
        categories = self.analytics.get_skills_by_category(platform="all")
        top_skills = self.analytics.get_top_skills(platform="all", top_n=30)
        top_comps = self.analytics.get_top_companies(platform="all", top_n=15)
        top_locs = self.analytics.get_location_distribution(platform="all", top_n=12)

        lines = [
            "# 📈 Unified Career Intelligence & Technical Skills Report",
            "",
            f"- **Generated At**: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
            f"- **Cross-Platform Coverage**: Naukri & LinkedIn Datasets Unified",
            f"- **Total Applications Tracked**: `{kpis['total_applications']:,}` (`{kpis['naukri_applications']:,}` Naukri, `{kpis['linkedin_applications']:,}` LinkedIn)",
            f"- **External Jobs Tracked**: `{kpis['total_external_jobs']:,}` (`{kpis['tier1_external_jobs']:,}` Tier 1)",
            f"- **Screening Questions Analyzed**: `{kpis['screening_questions_count']:,}`",
            "",
            "---",
            "",
            "## 🏆 Top 30 Most Demanded Technical Skills",
            "",
            "| # | Skill | Category | Total Mentions | Applied Jobs | External Jobs | Naukri | LinkedIn |",
            "|---|-------|----------|----------------|--------------|---------------|--------|----------|",
        ]

        for i, s in enumerate(top_skills, 1):
            lines.append(
                f"| {i} | **{s['skill']}** | {s['category']} | **{s['total_mentions']:,}** | {s['applied_count']:,} | {s['external_count']:,} | {s['naukri_count']:,} | {s['linkedin_count']:,} |"
            )

        lines.extend([
            "",
            "---",
            "",
            "## 📂 Detailed Breakdown by Skill Category",
            "",
        ])

        for cat, skills in categories.items():
            lines.extend([
                f"### {cat}",
                "",
                "| Skill | Total Mentions | Applied Jobs | External Jobs | Naukri | LinkedIn |",
                "|-------|----------------|--------------|---------------|--------|----------|",
            ])
            for s in skills:
                lines.append(
                    f"| {s['skill']} | {s['total_mentions']:,} | {s['applied_count']:,} | {s['external_count']:,} | {s['naukri_count']:,} | {s['linkedin_count']:,} |"
                )
            lines.append("")

        lines.extend([
            "---",
            "",
            "## 🏢 Top Employers Applied To",
            "",
            "| # | Company | Total Applications | Distinct Roles | Last Applied |",
            "|---|---------|--------------------|----------------|--------------|",
        ])
        for i, c in enumerate(top_comps, 1):
            lines.append(f"| {i} | {c['company']} | **{c['applications']}** | {c['distinct_roles']} | `{c['last_applied']}` |")

        lines.extend([
            "",
            "---",
            "",
            "## 📍 Top Geographic Locations",
            "",
            "| Location | Postings Count | Remote Postings | Hybrid Postings |",
            "|----------|----------------|-----------------|-----------------|",
        ])
        for l in top_locs:
            lines.append(f"| {l['location']} | **{l['count']}** | {l['remote_count']} | {l['hybrid_count']} |")

        lines.append("")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        print(f"✓ Saved Intelligence Report: {os.path.abspath(output_path)}")
        return output_path


def main():
    parser = argparse.ArgumentParser(description="Unified Career Intelligence & Skill Insights Engine")
    parser.add_argument("--summary", action="store_true", help="Print executive KPI summary")
    parser.add_argument("--skills", action="store_true", help="Print skills demand analysis")
    parser.add_argument("--category", type=str, default=None, help="Filter skills by taxonomy category")
    parser.add_argument("--top", type=int, default=20, help="Number of items to show (default: 20)")
    parser.add_argument("--source", choices=["all", "naukri", "linkedin"], default="all", help="Source platform filter (default: all)")
    parser.add_argument("--compare", action="store_true", help="Side-by-side platform comparison (Naukri vs LinkedIn)")
    parser.add_argument("--sql", type=str, default=None, help="Execute arbitrary SQL query against DuckDB")
    parser.add_argument("--dashboard", action="store_true", help="Generate interactive insights.html dashboard")
    parser.add_argument("--report", action="store_true", help="Generate skill_demand_report.md")
    parser.add_argument("--sync", action="store_true", help="Run full ETL pipeline to ingest newest data into DuckDB")
    parser.add_argument("--db", type=str, default=None, help="Override path to DuckDB database")

    args = parser.parse_args()

    # Re-run ETL if requested
    if args.sync:
        pipeline = DataPipeline()
        summary = pipeline.run_etl(source=args.source)
        print("✓ ETL Sync Complete.")

    cli = InsightsQueryCLI(db_path=args.db)

    # Dispatch requested actions
    if args.sql:
        cli.run_sql(args.sql)
        return

    if args.compare:
        cli.print_platform_comparison(top_n=args.top)
        return

    if args.report:
        cli.generate_report()
        return

    if args.dashboard:
        from insights_generator import generate_insights_html
        path = generate_insights_html()
        print(f"✓ Interactive Dashboard ready: {path}")
        return

    if args.skills:
        cli.print_skills(category=args.category, platform=args.source, top_n=args.top)
        return

    # Default to summary if no action or if --summary
    cli.print_summary(platform=args.source)
    cli.print_skills(category=args.category, platform=args.source, top_n=args.top)


if __name__ == "__main__":
    main()
