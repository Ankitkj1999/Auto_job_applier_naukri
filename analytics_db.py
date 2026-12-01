#!/usr/bin/env python3
"""
analytics_db.py - Analytical Query Layer powered by DuckDB
===========================================================
High-performance analytical engine for job applications, external opportunities,
recruiter outreach, and technical skill intelligence across Naukri & LinkedIn.

Provides:
- Instant SQL execution over millions of data points.
- Pre-aggregated views for skills, companies, locations, and time-series application trends.
- Symmetrical interface for CLI tools, Python scripts, and web dashboards.
"""

import os
import logging
from typing import Dict, List, Any, Optional, Tuple

try:
    import duckdb
except ImportError:
    duckdb = None

from data_pipeline import DataPipeline

logger = logging.getLogger("AnalyticsDB")


class CareerAnalyticsDB:
    """
    Analytical Database Interface for cross-platform career intelligence.
    """

    def __init__(self, db_path: Optional[str] = None):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.db_path = db_path or os.path.join(base_dir, "career_analytics.duckdb")
        self._ensure_database_ready()

    def _ensure_database_ready(self) -> None:
        """Initializes database with ETL if not present or empty."""
        if not duckdb:
            logger.warning("duckdb module is not installed. SQL queries will be unavailable.")
            return

        needs_init = False
        if not os.path.isfile(self.db_path) or os.path.getsize(self.db_path) == 0:
            needs_init = True
        else:
            try:
                con = duckdb.connect(self.db_path, read_only=True)
                tables = [t[0] for t in con.execute("SHOW TABLES").fetchall()]
                con.close()
                if "applied_jobs" not in tables or "skills_demand" not in tables:
                    needs_init = True
            except Exception:
                needs_init = True

        if needs_init:
            logger.info("Initializing analytics database via DataPipeline...")
            pipeline = DataPipeline()
            pipeline.run_etl(target_db_path=self.db_path)

    def sync_if_stale(self, base_dir: Optional[str] = None) -> bool:
        """
        Checks if any source CSV/JSON file in the active pipelines is newer than
        the DuckDB database; if so, runs the fast ETL pipeline to refresh all
        tables (applied_jobs, external_jobs, screening_questions, skills_demand).
        Returns True if a refresh ran.
        """
        if not duckdb:
            return False
        base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        pipeline = DataPipeline(base_dir=base_dir)
        candidate_dirs = [d for d in (base_dir, pipeline.naukri_dir, pipeline.linkedin_dir, pipeline.indeed_dir) if d]
        source_names = (
            "applied_jobs.csv",
            "external_jobs.csv",
            "screening_questions.json",
            "search_appearances_keywords.json",
            "linkedin_screening_qa_bank.json",
            "historical_job_applications_all.csv",
            "recruiter_job_leads.csv",
        )
        db_mtime = os.path.getmtime(self.db_path) if os.path.isfile(self.db_path) else 0.0
        latest_src_mtime = 0.0
        for d in candidate_dirs:
            for fname in source_names:
                fpath = os.path.join(d, fname)
                if os.path.isfile(fpath):
                    latest_src_mtime = max(latest_src_mtime, os.path.getmtime(fpath))

        if latest_src_mtime > db_mtime:
            logger.info("Detected updated source files; refreshing DuckDB analytics...")
            pipeline.run_etl(target_db_path=self.db_path)
            return True
        return False

    def sync_recent_applied_jobs(self, csv_path: Optional[str] = None) -> int:
        """
        Fast incremental sync: checks applied_jobs.csv and inserts any missing
        applications into the DuckDB applied_jobs table.
        Returns the count of newly inserted rows.
        """
        if not duckdb or not os.path.isfile(self.db_path):
            return 0
        base_dir = os.path.dirname(os.path.abspath(__file__))
        csv_path = csv_path or os.path.join(base_dir, "applied_jobs.csv")
        if not os.path.isfile(csv_path):
            return 0

        con = None
        try:
            con = self.get_connection(read_only=False)
            existing_keys = set()
            for r in con.execute("SELECT job_id, job_url, date FROM applied_jobs WHERE platform = 'naukri'").fetchall():
                if r[0]:
                    existing_keys.add(r[0])
                if r[1]:
                    existing_keys.add(r[1])

            pipeline = DataPipeline(naukri_dir=base_dir)
            naukri_jobs = pipeline.load_applied_jobs(source="naukri")

            new_jobs = []
            for j in naukri_jobs:
                jid = j.get("job_id")
                jurl = j.get("job_url")
                if (jid and jid in existing_keys) or (jurl and jurl in existing_keys):
                    continue
                new_jobs.append(j)
                if jid:
                    existing_keys.add(jid)
                if jurl:
                    existing_keys.add(jurl)

            if new_jobs:
                logger.info(f"Syncing {len(new_jobs)} new applied jobs into DuckDB...")
                con.executemany(
                    "INSERT INTO applied_jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            j["date"], j["job_id"], j["title"], j["clean_title"],
                            j["seniority"], j["company"], j["clean_company"],
                            j["location"], j["is_remote"], j["is_hybrid"],
                            j["status"], j["job_url"], j["platform"],
                            j["skills"], j["skills_count"]
                        )
                        for j in new_jobs
                    ]
                )
            return len(new_jobs)
        except Exception as e:
            logger.warning(f"Fast incremental sync skipped: {e}")
            return 0
        finally:
            if con:
                con.close()

    def get_connection(self, read_only: bool = True):
        """Returns a DuckDB connection."""
        if not duckdb:
            raise RuntimeError("DuckDB is not installed.")
        return duckdb.connect(self.db_path, read_only=read_only)

    def execute_sql(self, sql_query: str) -> Tuple[List[str], List[Tuple[Any, ...]]]:
        """
        Executes arbitrary SQL query and returns (column_names, rows).
        """
        con = self.get_connection(read_only=True)
        try:
            rel = con.execute(sql_query)
            cols = [desc[0] for desc in rel.description] if rel.description else []
            rows = rel.fetchall()
            return cols, rows
        finally:
            con.close()

    # =========================================================================
    # PRE-BUILT ANALYTICAL QUERIES
    # =========================================================================

    def get_kpis(self, platform: str = "all") -> Dict[str, Any]:
        """
        Returns high-level key performance metrics.
        """
        con = self.get_connection(read_only=True)
        try:
            plat_filter = ""
            if platform in ("naukri", "linkedin", "indeed"):
                plat_filter = f"WHERE platform = '{platform}'"

            # Applied jobs counts
            res = con.execute(f"""
                SELECT
                    COUNT(*) as total_apps,
                    COUNT(CASE WHEN platform = 'naukri' THEN 1 END) as naukri_apps,
                    COUNT(CASE WHEN platform = 'linkedin' THEN 1 END) as linkedin_apps,
                    COUNT(CASE WHEN platform = 'indeed' THEN 1 END) as indeed_apps,
                    COUNT(DISTINCT clean_company) as unique_companies,
                    ROUND(AVG(CASE WHEN is_remote THEN 100.0 ELSE 0.0 END), 1) as remote_pct,
                    MIN(date) as oldest_app,
                    MAX(date) as latest_app
                FROM applied_jobs
                {plat_filter}
            """).fetchone()

            # External jobs count
            ext_res = con.execute(f"""
                SELECT
                    COUNT(*) as total_ext,
                    COUNT(CASE WHEN priority_tier LIKE '%Tier 1%' THEN 1 END) as tier1_count,
                    COUNT(CASE WHEN status LIKE '%Pending%' THEN 1 END) as pending_ext
                FROM external_jobs
                {plat_filter}
            """).fetchone()

            # Questions count
            q_res = con.execute(f"""
                SELECT COUNT(*) FROM screening_questions {plat_filter}
            """).fetchone()

            # Skills tracked
            s_res = con.execute("SELECT COUNT(*) FROM skills_demand").fetchone()

            return {
                "total_applications": res[0] or 0,
                "naukri_applications": res[1] or 0,
                "linkedin_applications": res[2] or 0,
                "indeed_applications": res[3] or 0,
                "unique_companies": res[4] or 0,
                "remote_application_pct": res[5] or 0.0,
                "oldest_application": str(res[6]) if res[6] else None,
                "latest_application": str(res[7]) if res[7] else None,
                "total_external_jobs": ext_res[0] or 0,
                "tier1_external_jobs": ext_res[1] or 0,
                "pending_external_jobs": ext_res[2] or 0,
                "screening_questions_count": q_res[0] or 0,
                "skills_tracked_count": s_res[0] or 0,
            }
        finally:
            con.close()

    def get_top_skills(
        self,
        category: Optional[str] = None,
        platform: str = "all",
        top_n: int = 20,
    ) -> List[Dict[str, Any]]:
        """
        Returns top technical skills ranked by total demand.
        """
        con = self.get_connection(read_only=True)
        try:
            where_clauses = []
            if category:
                where_clauses.append(f"category ILIKE '%{category}%'")

            col = "total_mentions"
            if platform == "naukri":
                col = "naukri_count"
                where_clauses.append("naukri_count > 0")
            elif platform == "linkedin":
                col = "linkedin_count"
                where_clauses.append("linkedin_count > 0")
            elif platform == "indeed":
                col = "indeed_count"
                where_clauses.append("indeed_count > 0")

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            query = f"""
                SELECT skill, category, total_mentions, applied_count, external_count,
                       question_count, recruiter_count, naukri_count, linkedin_count, indeed_count
                FROM skills_demand
                {where_sql}
                ORDER BY {col} DESC
                LIMIT {top_n}
            """
            rows = con.execute(query).fetchall()
            return [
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
                for r in rows
            ]
        finally:
            con.close()

    def get_skills_by_category(self, platform: str = "all") -> Dict[str, List[Dict[str, Any]]]:
        """
        Returns all skills grouped under their taxonomy categories.
        """
        con = self.get_connection(read_only=True)
        try:
            col = "total_mentions"
            where_sql = ""
            if platform == "naukri":
                col = "naukri_count"
                where_sql = "WHERE naukri_count > 0"
            elif platform == "linkedin":
                col = "linkedin_count"
                where_sql = "WHERE linkedin_count > 0"
            elif platform == "indeed":
                col = "indeed_count"
                where_sql = "WHERE indeed_count > 0"

            query = f"""
                SELECT skill, category, total_mentions, applied_count, external_count,
                       naukri_count, linkedin_count, indeed_count
                FROM skills_demand
                {where_sql}
                ORDER BY category ASC, {col} DESC
            """
            rows = con.execute(query).fetchall()
            result: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                cat = r[1]
                if cat not in result:
                    result[cat] = []
                result[cat].append({
                    "skill": r[0],
                    "total_mentions": r[2],
                    "applied_count": r[3],
                    "external_count": r[4],
                    "naukri_count": r[5],
                    "linkedin_count": r[6],
                    "indeed_count": r[7],
                })
            return result
        finally:
            con.close()

    def get_top_companies(self, platform: str = "all", top_n: int = 15) -> List[Dict[str, Any]]:
        """
        Returns top companies applied to.
        """
        con = self.get_connection(read_only=True)
        try:
            where_sql = ""
            if platform in ("naukri", "linkedin", "indeed"):
                where_sql = f"WHERE platform = '{platform}'"

            query = f"""
                SELECT clean_company as company, COUNT(*) as app_count,
                       COUNT(DISTINCT clean_title) as roles_count,
                       COUNT(CASE WHEN platform = 'naukri' THEN 1 END) as naukri_count,
                       COUNT(CASE WHEN platform = 'linkedin' THEN 1 END) as linkedin_count,
                       COUNT(CASE WHEN platform = 'indeed' THEN 1 END) as indeed_count,
                       MAX(date) as last_applied
                FROM applied_jobs
                {where_sql}
                GROUP BY clean_company
                ORDER BY app_count DESC
                LIMIT {top_n}
            """
            rows = con.execute(query).fetchall()
            return [
                {
                    "company": r[0],
                    "applications": r[1],
                    "distinct_roles": r[2],
                    "naukri_count": r[3],
                    "linkedin_count": r[4],
                    "indeed_count": r[5],
                    "last_applied": str(r[6]) if r[6] else "",
                }
                for r in rows
            ]
        finally:
            con.close()

    def get_location_distribution(self, platform: str = "all", top_n: int = 15) -> List[Dict[str, Any]]:
        """
        Returns top job locations and remote/hybrid counts.
        """
        con = self.get_connection(read_only=True)
        try:
            where_sql = ""
            if platform in ("naukri", "linkedin", "indeed"):
                where_sql = f"WHERE platform = '{platform}'"

            query = f"""
                SELECT location, COUNT(*) as count,
                       COUNT(CASE WHEN is_remote THEN 1 END) as remote_count,
                       COUNT(CASE WHEN is_hybrid THEN 1 END) as hybrid_count
                FROM applied_jobs
                {where_sql}
                GROUP BY location
                ORDER BY count DESC
                LIMIT {top_n}
            """
            rows = con.execute(query).fetchall()
            return [
                {
                    "location": r[0],
                    "count": r[1],
                    "remote_count": r[2],
                    "hybrid_count": r[3],
                }
                for r in rows
            ]
        finally:
            con.close()

    def get_screening_questions(
        self,
        keyword: Optional[str] = None,
        platform: str = "all",
        top_n: int = 20,
    ) -> List[Dict[str, Any]]:
        """
        Queries most frequent interview screening questions.
        """
        con = self.get_connection(read_only=True)
        try:
            where_clauses = []
            if keyword:
                where_clauses.append(f"(question ILIKE '%{keyword}%' OR answer ILIKE '%{keyword}%')")
            if platform in ("naukri", "linkedin", "indeed"):
                where_clauses.append(f"platform = '{platform}'")

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

            query = f"""
                SELECT question, answer, platform, COUNT(*) as frequency
                FROM screening_questions
                {where_sql}
                GROUP BY question, answer, platform
                ORDER BY frequency DESC
                LIMIT {top_n}
            """
            rows = con.execute(query).fetchall()
            return [
                {
                    "question": r[0],
                    "answer": r[1],
                    "platform": r[2],
                    "frequency": r[3],
                }
                for r in rows
            ]
        finally:
            con.close()

    def get_timeline(self, platform: str = "all", freq: str = "month") -> List[Dict[str, Any]]:
        """
        Returns application velocity timeline.
        freq can be 'day' or 'month'.
        """
        con = self.get_connection(read_only=True)
        try:
            where_sql = ""
            if platform in ("naukri", "linkedin", "indeed"):
                where_sql = f"WHERE platform = '{platform}'"

            date_fmt = "%Y-%m-%d" if freq == "day" else "%Y-%m"
            query = f"""
                SELECT strftime(date, '{date_fmt}') as period,
                       COUNT(*) as total,
                       COUNT(CASE WHEN platform = 'naukri' THEN 1 END) as naukri_count,
                       COUNT(CASE WHEN platform = 'linkedin' THEN 1 END) as linkedin_count,
                       COUNT(CASE WHEN platform = 'indeed' THEN 1 END) as indeed_count
                FROM applied_jobs
                {where_sql}
                WHERE date IS NOT NULL
                GROUP BY period
                ORDER BY period ASC
            """
            rows = con.execute(query).fetchall()
            return [
                {
                    "period": r[0],
                    "total": r[1],
                    "naukri_count": r[2],
                    "linkedin_count": r[3],
                    "indeed_count": r[4],
                }
                for r in rows
            ]
        finally:
            con.close()
