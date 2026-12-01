#!/usr/bin/env python3
"""
skill_analyzer.py - Data Engineering & Cloud Skills Market Intelligence Engine

Analyzes the frequency and demand for technical skills across multiple touchpoints:
1. Naukri Recruiter Resdex Search Impressions (search_appearances_keywords.json & naukri_bot.log)
2. Direct Applications Submitted (applied_jobs.csv)
3. External Job Postings Discovered (external_jobs.csv)
4. Application Screening Questions / Technical Gating Criteria (screening_questions.json)
5. Evaluated Pipeline Opportunities (naukri_bot.log)

Can be executed standalone via CLI or imported as a reusable module.
"""

import os
import re
import csv
import json
import sys
import argparse
from datetime import datetime
from collections import Counter, defaultdict
from typing import Dict, List, Any, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_PATHS = {
    "applied_jobs": os.path.join(BASE_DIR, "applied_jobs.csv"),
    "external_jobs": os.path.join(BASE_DIR, "external_jobs.csv"),
    "screening_questions": os.path.join(BASE_DIR, "screening_questions.json"),
    "search_keywords": os.path.join(BASE_DIR, "search_appearances_keywords.json"),
    "bot_log": os.path.join(BASE_DIR, "naukri_bot.log"),
}

# Categorized Skill Taxonomy with Boundary-Safe Regular Expressions
SKILL_TAXONOMY = {
    "Programming": {
        "Python": [r"\bpython\b"],
        "SQL": [r"\bsql\b", r"\bpl/?sql\b", r"\bt-?sql\b"],
        "Scala": [r"\bscala\b"],
        "Java / J2EE": [r"\bjava\b", r"\bj2ee\b"],
        "Bash / Shell": [r"\bbash\b", r"\bshell\b", r"\blinux\s*script(?:ing)?\b"],
    },
    "Cloud Platforms": {
        "AWS": [r"\baws\b", r"amazon\s*web\s*services\b", r"\bglue\b", r"\bemr\b", r"\bathena\b"],
        "Azure": [r"\bazure\b", r"\badf\b", r"azure\s*data\s*factory\b", r"\bsynapse\b"],
        "GCP": [r"\bgcp\b", r"google\s*cloud\b", r"\bdataproc\b", r"\bdataflow\b"],
    },
    "Orchestration": {
        "Airflow": [r"\bairflow\b", r"apache\s*airflow\b"],
        "Control-M": [r"\bcontrol-?m\b"],
        "Prefect / Dagster": [r"\bprefect\b", r"\bdagster\b"],
    },
    "Modern Data Stack & Warehousing": {
        "Snowflake": [r"\bsnowflake\b"],
        "Databricks": [r"\bdatabricks\b"],
        "DBT": [r"\bdbt\b", r"data\s*build\s*tool\b"],
        "Microsoft Fabric": [r"\bfabric\b", r"azure\s*fabric\b", r"ms\s*fabric\b"],
        "Google BigQuery": [r"\bbigquery\b"],
        "Amazon Redshift": [r"\bredshift\b"],
    },
    "Big Data & Distributed Tools": {
        "PySpark": [r"\bpyspark\b"],
        "Apache Spark": [r"\bspark\b", r"apache\s*spark\b"],
        "Kafka / Streaming": [r"\bkafka\b", r"stream(?:ing|s)?\b", r"\bflink\b", r"real[\s-]time\b"],
        "Hadoop / Hive": [r"\bhadoop\b", r"\bhive\b", r"\bhdfs\b", r"\bmapreduce\b"],
        "Pandas / NumPy": [r"\bpandas\b", r"\bnumpy\b"],
    },
    "Architecture & Methodologies": {
        "ETL / ELT": [r"\betl\b", r"\belt\b", r"data\s*pipeline(?:s)?\b", r"pipeline(?:s)?\b"],
        "Data Warehousing": [r"data\s*warehous(?:e|ing)?\b", r"\bdwh\b", r"\bedw\b"],
        "Lakehouse Architecture": [r"lakehouse\b", r"data\s*lake(?:house)?\b", r"medallion\b"],
        "Open Table Formats": [r"iceberg\b", r"delta\s*(?:lake|table)?\b", r"hudi\b", r"open\s*table\b"],
        "Data Modeling": [r"data\s*model(?:ing)?\b", r"dimensional\s*model(?:ing)?\b", r"star\s*schema\b", r"snowflake\s*schema\b", r"fact\s*(?:&|and)\s*dimension\b", r"data\s*vault\b"],
    },
    "DevOps & Supporting Stack": {
        "CI/CD & Git": [r"\bci/?cd\b", r"\bgit\b", r"\bgithub\b", r"\bgitlab\b", r"\bjenkins\b"],
        "Docker & Containers": [r"\bdocker\b", r"container(?:s|ization)?\b"],
        "Kubernetes": [r"\bk8s\b", r"\bkubernetes\b"],
        "Linux / Unix": [r"\blinux\b", r"\bunix\b"],
        "RDBMS & NoSQL": [r"\bpostgresql\b", r"\bpostgres\b", r"\bmongodb\b", r"\bredis\b", r"\bmysql\b", r"\boracle\b"],
    }
}


class SkillAnalyzer:
    def __init__(self, paths: Optional[Dict[str, str]] = None):
        self.paths = DEFAULT_PATHS.copy()
        if paths:
            self.paths.update(paths)
        self.stats: Dict[str, Dict[str, Any]] = {}
        self.samples: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
        self.totals: Dict[str, int] = defaultdict(int)
        self._init_stats_structure()

    def _init_stats_structure(self):
        for cat, skills in SKILL_TAXONOMY.items():
            for skill in skills:
                self.stats[skill] = {
                    "skill": skill,
                    "category": cat,
                    "recruiter_searches": 0,
                    "applied_jobs": 0,
                    "external_jobs": 0,
                    "screening_questions": 0,
                    "unique_evaluated_jobs": 0,
                    "total_market_touchpoints": 0,
                }

    def _match_skills(self, text: str) -> List[str]:
        matched = []
        if not text:
            return matched
        t_low = text.lower()
        for cat, skills in SKILL_TAXONOMY.items():
            for skill, patterns in skills.items():
                for pat in patterns:
                    if re.search(pat, t_low, re.IGNORECASE):
                        matched.append(skill)
                        break
        return matched

    def analyze_recruiter_searches(self) -> int:
        """Parses unique date recruiter search appearance snapshots from bot log and keywords JSON."""
        daily_snapshots = {}
        log_path = self.paths.get("bot_log")
        if log_path and os.path.isfile(log_path):
            try:
                with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        m = re.search(r"(\d{4}-\d{2}-\d{2}).*Top keywords recruiters searched you for \| (.*)", line)
                        if m:
                            date, rest = m.group(1), m.group(2)
                            parts = [p.strip() for p in rest.split("|")]
                            day_dict = {}
                            for i in range(0, len(parts) - 1, 2):
                                s_name = parts[i].strip()
                                t_str = parts[i + 1].strip()
                                tm = re.search(r"(\d+)\s*times", t_str, re.IGNORECASE)
                                if tm:
                                    day_dict[s_name] = int(tm.group(1))
                            if day_dict:
                                daily_snapshots[date] = day_dict
            except Exception as e:
                sys.stderr.write(f"Warning: error reading {log_path}: {e}\n")

        # Also incorporate search_keywords json if available
        kw_path = self.paths.get("search_keywords")
        if kw_path and os.path.isfile(kw_path):
            try:
                with open(kw_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data.get("raw_insights", []):
                        ts = item.get("timestamp", "")[:10]
                        summary = item.get("summary", "")
                        if ts and summary and ts not in daily_snapshots:
                            parts = [p.strip() for p in summary.split("|")]
                            day_dict = {}
                            for i in range(1, len(parts) - 1, 2):
                                s_name = parts[i].strip()
                                t_str = parts[i + 1].strip()
                                tm = re.search(r"(\d+)\s*times", t_str, re.IGNORECASE)
                                if tm:
                                    day_dict[s_name] = int(tm.group(1))
                            if day_dict:
                                daily_snapshots[ts] = day_dict
            except Exception as e:
                sys.stderr.write(f"Warning: error reading {kw_path}: {e}\n")

        total_searches = 0
        for date, day_data in daily_snapshots.items():
            for term, count in day_data.items():
                matched_skills = self._match_skills(term)
                for skill in matched_skills:
                    self.stats[skill]["recruiter_searches"] += count
                    total_searches += count

        self.totals["recruiter_snapshot_days"] = len(daily_snapshots)
        self.totals["recruiter_search_impressions"] = total_searches
        return total_searches

    def analyze_applied_jobs(self) -> int:
        """Analyzes skill presence in applied jobs titles and URLs."""
        path = self.paths.get("applied_jobs")
        if not path or not os.path.isfile(path):
            return 0
        count = 0
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    title = row.get("Title", "")
                    url = row.get("Job URL", "")
                    text = f"{title} {url}"
                    matched = self._match_skills(text)
                    for s in matched:
                        self.stats[s]["applied_jobs"] += 1
                        if len(self.samples[s]["applied"]) < 3:
                            self.samples[s]["applied"].append(f"{title} ({row.get('Company', 'Unknown')})")
                    if title or url:
                        count += 1
        except Exception as e:
            sys.stderr.write(f"Warning: error reading {path}: {e}\n")
        self.totals["applied_jobs"] = count
        return count

    def analyze_external_jobs(self) -> int:
        """Analyzes skill presence in external discovered jobs."""
        path = self.paths.get("external_jobs")
        if not path or not os.path.isfile(path):
            return 0
        count = 0
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    title = row.get("Title", "")
                    url = row.get("Direct Apply URL", "") or row.get("Naukri URL", "")
                    text = f"{title} {url}"
                    matched = self._match_skills(text)
                    for s in matched:
                        self.stats[s]["external_jobs"] += 1
                        if len(self.samples[s]["external"]) < 3:
                            self.samples[s]["external"].append(f"{title} ({row.get('Company', 'Unknown')})")
                    if title or url:
                        count += 1
        except Exception as e:
            sys.stderr.write(f"Warning: error reading {path}: {e}\n")
        self.totals["external_jobs"] = count
        return count

    def analyze_screening_questions(self) -> int:
        """Analyzes skills tested in company screening questions."""
        path = self.paths.get("screening_questions")
        if not path or not os.path.isfile(path):
            return 0
        count = 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                questions = json.load(f)
                for item in questions:
                    q = item.get("question", "")
                    if not q:
                        continue
                    count += 1
                    matched = self._match_skills(q)
                    for s in matched:
                        self.stats[s]["screening_questions"] += 1
                        if len(self.samples[s]["screening"]) < 3:
                            self.samples[s]["screening"].append(q)
        except Exception as e:
            sys.stderr.write(f"Warning: error reading {path}: {e}\n")
        self.totals["screening_questions"] = count
        return count

    def analyze_evaluated_jobs(self) -> int:
        """Analyzes skills in unique evaluated jobs logged by the bot."""
        path = self.paths.get("bot_log")
        if not path or not os.path.isfile(path):
            return 0
        unique_titles = set()
        total_evals = 0
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    m = re.search(r"Evaluating:\s*\"([^\"]+)\"", line)
                    if m:
                        total_evals += 1
                        unique_titles.add(m.group(1).strip())
        except Exception as e:
            sys.stderr.write(f"Warning: error reading {path}: {e}\n")

        for title in unique_titles:
            matched = self._match_skills(title)
            for s in matched:
                self.stats[s]["unique_evaluated_jobs"] += 1

        self.totals["total_evaluations"] = total_evals
        self.totals["unique_evaluated_titles"] = len(unique_titles)
        return len(unique_titles)

    def run_full_analysis(self) -> List[Dict[str, Any]]:
        """Runs analysis across all data sources and calculates totals."""
        self.analyze_recruiter_searches()
        self.analyze_applied_jobs()
        self.analyze_external_jobs()
        self.analyze_screening_questions()
        self.analyze_evaluated_jobs()

        for s, d in self.stats.items():
            d["total_market_touchpoints"] = (
                d["recruiter_searches"]
                + d["applied_jobs"]
                + d["external_jobs"]
                + d["screening_questions"]
                + d["unique_evaluated_jobs"]
            )

        # Sort descending by total market touchpoints
        results = sorted(
            self.stats.values(),
            key=lambda x: (x["total_market_touchpoints"], x["recruiter_searches"], x["applied_jobs"]),
            reverse=True,
        )
        return results

    def format_table(self, results: List[Dict[str, Any]], category: Optional[str] = None, top: Optional[int] = None) -> str:
        """Formats output into an ASCII terminal table."""
        filtered = results
        if category and category.lower() != "all":
            filtered = [r for r in filtered if r["category"].lower() == category.lower()]
        if top and top > 0:
            filtered = filtered[:top]

        lines = []
        lines.append("\n" + "=" * 118)
        lines.append("  DATA ENGINEERING & CLOUD TECH STACK MARKET INTELLIGENCE REPORT")
        lines.append("=" * 118)
        header = f"{'Skill':<25} | {'Category':<28} | {'Recruiter':<10} | {'Applied':<8} | {'External':<8} | {'Screening':<10} | {'Evaluated':<10} | {'Total':<8}"
        lines.append(header)
        lines.append("-" * 118)

        for r in filtered:
            line = (
                f"{r['skill']:<25} | "
                f"{r['category']:<28} | "
                f"{r['recruiter_searches']:10,d} | "
                f"{r['applied_jobs']:8,d} | "
                f"{r['external_jobs']:8,d} | "
                f"{r['screening_questions']:10,d} | "
                f"{r['unique_evaluated_jobs']:10,d} | "
                f"{r['total_market_touchpoints']:8,d}"
            )
            lines.append(line)

        lines.append("-" * 118)
        lines.append(
            f"Touchpoint Totals: {self.totals.get('applied_jobs', 0):,} Applied Jobs | "
            f"{self.totals.get('external_jobs', 0):,} External Jobs | "
            f"{self.totals.get('screening_questions', 0):,} Screening Questions | "
            f"{self.totals.get('recruiter_snapshot_days', 0)} Recruiter Days Tracked"
        )
        lines.append("=" * 118 + "\n")
        return "\n".join(lines)

    def format_markdown(self, results: List[Dict[str, Any]], category: Optional[str] = None, top: Optional[int] = None) -> str:
        """Formats output into GitHub-flavored Markdown."""
        filtered = results
        if category and category.lower() != "all":
            filtered = [r for r in filtered if r["category"].lower() == category.lower()]
        if top and top > 0:
            filtered = filtered[:top]

        lines = [
            "# Data Engineering & Cloud Tech Stack Market Intelligence Report",
            "",
            f"> **Report Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
            f"> **Dataset Coverage**: {self.totals.get('applied_jobs', 0):,} Applied Jobs, {self.totals.get('external_jobs', 0):,} External Jobs, {self.totals.get('screening_questions', 0):,} Screening Questions, {self.totals.get('unique_evaluated_titles', 0):,} Unique Evaluated Roles.",
            "",
            "| Skill | Category | Recruiter Searches | Applied Jobs | External Jobs | Screening Questions | Evaluated Roles | Total Touchpoints |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]

        for r in filtered:
            row = (
                f"| **{r['skill']}** | {r['category']} | "
                f"{r['recruiter_searches']:,} | "
                f"{r['applied_jobs']:,} | "
                f"{r['external_jobs']:,} | "
                f"{r['screening_questions']:,} | "
                f"{r['unique_evaluated_jobs']:,} | "
                f"**{r['total_market_touchpoints']:,}** |"
            )
            lines.append(row)

        lines.append("")
        return "\n".join(lines)

    def format_summary(self, results: List[Dict[str, Any]]) -> str:
        """Generates key executive takeaways and strategic insights."""
        lines = []
        lines.append("\n" + "=" * 80)
        lines.append("  EXECUTIVE SUMMARY & TOP MARKET TAKEAWAYS")
        lines.append("=" * 80)

        # 1. Top Skills by Category
        by_cat = defaultdict(list)
        for r in results:
            by_cat[r["category"]].append(r)

        lines.append("\n1. LEADERS BY CATEGORY (Overall Market Demand):")
        for cat, items in by_cat.items():
            top_item = items[0]
            top_3 = ", ".join([f"{x['skill']} ({x['total_market_touchpoints']:,})" for x in items[:3]])
            lines.append(f"   • {cat:<32}: {top_3}")

        # 2. Recruiter Resdex vs Screening Gatekeeper Contrast
        top_recruiter = sorted(results, key=lambda x: x["recruiter_searches"], reverse=True)[:5]
        top_screening = sorted(results, key=lambda x: x["screening_questions"], reverse=True)[:5]
        top_applied = sorted(results, key=lambda x: x["applied_jobs"], reverse=True)[:5]

        lines.append("\n2. RECRUITER SEARCH DEMAND (What Resdex searches look for):")
        for x in top_recruiter:
            if x["recruiter_searches"] > 0:
                lines.append(f"   • {x['skill']:<20}: {x['recruiter_searches']:,} recruiter search appearances")

        lines.append("\n3. SCREENING QUESTIONS (Technical Gatekeepers during application):")
        for x in top_screening:
            if x["screening_questions"] > 0:
                lines.append(f"   • {x['skill']:<20}: {x['screening_questions']:,} screening questions asked")

        lines.append("\n4. JOB MARKET VOLUME (Direct demand in applied roles):")
        for x in top_applied:
            lines.append(f"   • {x['skill']:<20}: {x['applied_jobs']:,} applied job postings")

        lines.append("\n" + "=" * 80)
        return "\n".join(lines)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Analyze skill frequency across Naukri applications, recruiter appearances, and screening questions."
    )
    parser.add_argument(
        "--format",
        choices=["table", "markdown", "json", "summary", "csv"],
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "--category",
        choices=["all", "Programming", "Cloud Platforms", "Orchestration", "Modern Data Stack & Warehousing", "Big Data & Distributed Tools", "Architecture & Methodologies", "DevOps & Supporting Stack"],
        default="all",
        help="Filter results by specific skill category",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=None,
        help="Display only top N skills",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Save output to a specified file path",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show sample matched job titles and screening questions for skills",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    analyzer = SkillAnalyzer()
    results = analyzer.run_full_analysis()

    output_text = ""
    if args.format == "table":
        output_text = analyzer.format_table(results, category=args.category, top=args.top)
    elif args.format == "markdown":
        output_text = analyzer.format_markdown(results, category=args.category, top=args.top)
    elif args.format == "summary":
        output_text = analyzer.format_summary(results)
    elif args.format == "json":
        output_text = json.dumps(
            {
                "metadata": {
                    "generated_at": datetime.now().isoformat(),
                    "totals": analyzer.totals,
                },
                "skills": results if args.category == "all" else [r for r in results if r["category"] == args.category],
            },
            indent=2,
        )
    elif args.format == "csv":
        import io
        buf = io.StringIO()
        fieldnames = ["skill", "category", "recruiter_searches", "applied_jobs", "external_jobs", "screening_questions", "unique_evaluated_jobs", "total_market_touchpoints"]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            if args.category == "all" or r["category"] == args.category:
                writer.writerow({k: r[k] for k in fieldnames})
        output_text = buf.getvalue()

    if args.verbose:
        output_text += "\n\n" + "=" * 80 + "\nSAMPLE MATCH EVIDENCE:\n" + "=" * 80 + "\n"
        for r in (results[:15] if not args.top else results[:args.top]):
            s = r["skill"]
            samples = analyzer.samples[s]
            output_text += f"\n▶ {s} ({r['category']}):\n"
            if samples["screening"]:
                output_text += "   [Screening Questions]:\n"
                for q in samples["screening"]:
                    output_text += f"     - {q}\n"
            if samples["applied"]:
                output_text += "   [Applied Roles]:\n"
                for a in samples["applied"]:
                    output_text += f"     - {a}\n"

    print(output_text)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_text)
        print(f"\n[✓] Results successfully exported to: {args.output}")


if __name__ == "__main__":
    main()
