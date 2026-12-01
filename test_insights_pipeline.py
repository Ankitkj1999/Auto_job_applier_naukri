"""
test_insights_pipeline.py - Comprehensive Unit & Integration Tests
==================================================================
Tests data normalization, skill taxonomy matching, DuckDB analytical engine,
and cross-platform ETL pipeline.
"""

import os
import json
import csv
import tempfile
import pytest

from skills_taxonomy import (
    extract_skills_from_text,
    extract_skills_by_category,
    get_taxonomy_categories,
    get_all_skills,
    get_category_for_skill,
)
from data_pipeline import DataPipeline
from analytics_db import CareerAnalyticsDB


# =============================================================================
# 1. TAXONOMY & REGEX BOUNDARY TESTS
# =============================================================================

def test_taxonomy_skill_extraction_positive():
    text = "Hiring Senior Data Engineer with Python, SQL, AWS, Databricks, PySpark, and Airflow"
    matched = extract_skills_from_text(text)
    assert "Python" in matched
    assert "SQL" in matched
    assert "AWS" in matched
    assert "Databricks" in matched
    assert "PySpark" in matched
    assert "Airflow" in matched


def test_taxonomy_open_table_formats_and_modern_stack():
    text = "Building Lakehouse architecture with Delta Lake and Apache Iceberg using Snowflake and DBT"
    matched = extract_skills_from_text(text)
    assert "Delta Lake" in matched
    assert "Apache Iceberg" in matched
    assert "Snowflake" in matched
    assert "DBT" in matched
    assert "Lakehouse Architecture" in matched


def test_taxonomy_boundary_safety_no_false_positives():
    # 'NoSQL' should not match bare 'SQL'
    nosql_match = extract_skills_from_text("Experience in NoSQL and MongoDB")
    assert "SQL" not in nosql_match

    # 'doubt' should not match 'DBT'
    doubt_match = extract_skills_from_text("Without a doubt an exceptional candidate")
    assert "DBT" not in doubt_match

    # 'flaws' should not match 'AWS'
    flaws_match = extract_skills_from_text("Finding architectural flaws early")
    assert "AWS" not in flaws_match

    # 'TS - Snowflake Developer' should not falsely match JavaScript / TypeScript
    ts_match = extract_skills_from_text("TS - Snowflake Developer")
    assert "JavaScript / TypeScript" not in ts_match
    assert "Snowflake" in ts_match

    # 'PySpark' should count toward both PySpark and Spark (Apache Spark)
    pyspark_match = extract_skills_from_text("Senior PySpark Developer")
    assert "PySpark" in pyspark_match
    assert "Spark (Apache Spark)" in pyspark_match


def test_parse_real_qa_pairs_filters_candidate_profile():
    qa_blob = (
        "Email address: user@example.com | "
        "Description: Built apps with Node js and REST API | "
        "Cover letter: Skilled in JavaScript | "
        "Skill Set: Python, Node.js | "
        "How many years of work experience do you have with Snowflake?:3 | "
        "Have you worked in DBT (Data Build Tool)?:Yes"
    )
    pairs = DataPipeline._parse_real_qa_pairs(qa_blob)
    questions = [q for q, _ in pairs]
    assert len(questions) == 2
    assert "How many years of work experience do you have with Snowflake?" in questions
    assert "Have you worked in DBT (Data Build Tool)?" in questions
    extracted = extract_skills_from_text(" ".join(questions))
    assert "Snowflake" in extracted
    assert "DBT" in extracted
    assert "JavaScript / TypeScript" not in extracted
    assert "REST APIs / RESTful" not in extracted


def test_taxonomy_categories_and_all_skills():
    categories = get_taxonomy_categories()
    assert "Programming Languages" in categories
    assert "Cloud Platforms" in categories
    assert "Warehouses & Lakehouse Platforms" in categories
    assert "Big Data & Distributed Processing" in categories

    skills = get_all_skills()
    assert len(skills) >= 40
    assert get_category_for_skill("Python") == "Programming Languages"
    assert get_category_for_skill("AWS") == "Cloud Platforms"
    assert get_category_for_skill("Snowflake") == "Warehouses & Lakehouse Platforms"


# =============================================================================
# 2. DATA NORMALIZATION TESTS
# =============================================================================

def test_parse_datetime_variants():
    assert DataPipeline.parse_datetime("2026-09-20 11:04:04") == "2026-09-20 11:04:04"
    assert DataPipeline.parse_datetime("7/12/22, 5:23 AM") == "2022-07-12 05:23:00"
    assert DataPipeline.parse_datetime("10/24/23, 11:45 PM") == "2023-10-24 23:45:00"
    assert DataPipeline.parse_datetime("2026-10-21") == "2026-10-21 00:00:00"
    assert DataPipeline.parse_datetime(None) is None
    assert DataPipeline.parse_datetime("") is None


def test_clean_title_and_seniority():
    title1, sen1 = DataPipeline.clean_title("Senior Data Engineer (3+ YOE) - Urgent Hiring!")
    assert title1 == "Senior Data Engineer"
    assert sen1 == "Senior"

    title2, sen2 = DataPipeline.clean_title("Lead Data Platform Architect")
    assert sen2 in ("Lead / Staff", "Principal / Architect")

    title3, sen3 = DataPipeline.clean_title("Junior Python Developer (Fresher)")
    assert sen3 in ("Junior", "Intern / Entry")


def test_clean_company():
    c1 = DataPipeline.clean_company("Smart Tech LLC | Databricks Partner | Snowflake Partner")
    assert c1 == "Smart Tech"

    c2 = DataPipeline.clean_company("Acme Solutions Pvt Ltd")
    assert c2 == "Acme Solutions"

    c3 = DataPipeline.clean_company("Infosys Limited")
    assert "Infosys" in c3


def test_clean_location_remote_and_hybrid():
    loc1 = DataPipeline.clean_location("Kansas City Metropolitan Area (Remote)")
    assert loc1["is_remote"] is True
    assert loc1["city"] == "Kansas City Metropolitan Area"

    loc2 = DataPipeline.clean_location("Hybrid - Noida, Hyderabad")
    assert loc2["is_hybrid"] is True
    assert loc2["city"] == "Noida"


# =============================================================================
# 3. DUCKDB ANALYTICS & ETL INTEGRATION TESTS
# =============================================================================

def test_pipeline_etl_and_analytics_queries():
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create mock Naukri folder
        naukri_dir = os.path.join(tmpdir, "naukri")
        os.makedirs(naukri_dir)

        # Mock applied_jobs.csv
        applied_path = os.path.join(naukri_dir, "applied_jobs.csv")
        with open(applied_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
            writer.writerow(["2026-10-01 10:00:00", "N101", "AWS Python Data Engineer", "CloudCorp", "Remote", "Applied", "http://job/1"])
            writer.writerow(["2026-10-02 11:00:00", "N102", "Azure PySpark Engineer", "DataBiz", "Bengaluru", "Applied", "http://job/2"])

        # Mock external_jobs.csv
        ext_path = os.path.join(naukri_dir, "external_jobs.csv")
        with open(ext_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date Discovered", "Job ID", "Company", "Priority Tier", "Priority Score", "Title", "Location", "Experience", "Direct Apply URL", "Naukri URL", "Status", "Notes"])
            writer.writerow(["2026-10-01 12:00:00", "E201", "SnowCorp", "⭐ Tier 1 (High Priority)", "100", "Snowflake Databricks Architect", "Gurugram", "5 Yrs", "http://apply/3", "http://naukri/3", "Pending", ""])

        # Mock screening_questions.json
        sq_path = os.path.join(naukri_dir, "screening_questions.json")
        with open(sq_path, "w", encoding="utf-8") as f:
            json.dump([
                {"timestamp": "2026-10-01 10:00:00", "question": "How many years of Python experience?", "answer": "4", "company": "CloudCorp"},
            ], f)

        # Run ETL
        db_path = os.path.join(tmpdir, "test_analytics.duckdb")
        pipeline = DataPipeline(base_dir=naukri_dir, naukri_dir=naukri_dir, linkedin_dir=None)
        summary = pipeline.run_etl(target_db_path=db_path, source="naukri")

        assert summary["applied_jobs_count"] == 2
        assert summary["external_jobs_count"] == 1
        assert summary["questions_count"] == 1

        # Query via CareerAnalyticsDB
        adb = CareerAnalyticsDB(db_path=db_path)
        kpis = adb.get_kpis(platform="all")
        assert kpis["total_applications"] == 2
        assert kpis["total_external_jobs"] == 1
        assert kpis["tier1_external_jobs"] == 1

        # Query top skills
        skills = adb.get_top_skills(platform="all", top_n=10)
        skill_names = [s["skill"] for s in skills]
        assert "Python" in skill_names
        assert "AWS" in skill_names
        assert "Azure" in skill_names
        assert "Snowflake" in skill_names
        assert "Databricks" in skill_names

        # Execute custom SQL
        cols, rows = adb.execute_sql("SELECT clean_company, title FROM applied_jobs ORDER BY date ASC")
        assert len(rows) == 2
        assert rows[0][0] == "CloudCorp"
