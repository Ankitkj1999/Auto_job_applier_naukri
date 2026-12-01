"""
test_skill_analyzer.py - Unit tests for skill_analyzer.py
"""

import os
import json
import csv
import tempfile
import pytest
from skill_analyzer import SkillAnalyzer, SKILL_TAXONOMY


def test_match_skills_boundary_and_case():
    analyzer = SkillAnalyzer()

    # Exact programming languages
    assert "Python" in analyzer._match_skills("Senior Python Developer")
    assert "SQL" in analyzer._match_skills("Strong SQL and PL/SQL queries")
    assert "Scala" in analyzer._match_skills("Scala and Spark engineer")
    assert "Java / J2EE" in analyzer._match_skills("Java J2EE backend")

    # Cloud platforms
    assert "AWS" in analyzer._match_skills("AWS Cloud Engineer with Glue and EMR")
    assert "Azure" in analyzer._match_skills("Azure Data Factory (ADF) & Synapse")
    assert "GCP" in analyzer._match_skills("Google Cloud Platform (GCP) and BigQuery")

    # Modern Data Stack
    assert "Snowflake" in analyzer._match_skills("Snowflake Cloud Data Warehouse")
    assert "Databricks" in analyzer._match_skills("Databricks Lakehouse Platform")
    assert "DBT" in analyzer._match_skills("Experience with dbt (data build tool)")
    assert "Microsoft Fabric" in analyzer._match_skills("Experience in MS Fabric")

    # Big Data & Distributed
    assert "PySpark" in analyzer._match_skills("PySpark pipeline development")
    assert "Apache Spark" in analyzer._match_skills("Apache Spark cluster optimization")
    assert "Kafka / Streaming" in analyzer._match_skills("Real-time Kafka streaming")

    # Architecture & Methodologies
    assert "Data Modeling" in analyzer._match_skills("Star schema dimensional modeling")
    assert "Data Warehousing" in analyzer._match_skills("Enterprise DWH architecture")
    assert "Lakehouse Architecture" in analyzer._match_skills("Delta lake and Medallion architecture")
    assert "Open Table Formats" in analyzer._match_skills("Experience in Apache Iceberg and Delta Lake")


def test_match_skills_negative_cases():
    analyzer = SkillAnalyzer()

    # Should NOT falsely match substrings
    assert "SQL" not in analyzer._match_skills("NoSQL database expert")
    assert "AWS" not in analyzer._match_skills("Flaws in system design")
    assert "DBT" not in analyzer._match_skills("Beyond reasonable doubt")
    assert "Apache Spark" not in analyzer._match_skills("PySpark only")  # pyspark is handled separately


def test_analyzer_with_temp_files():
    with tempfile.TemporaryDirectory() as tmpdir:
        applied_csv = os.path.join(tmpdir, "applied.csv")
        external_csv = os.path.join(tmpdir, "external.csv")
        sq_json = os.path.join(tmpdir, "sq.json")
        bot_log = os.path.join(tmpdir, "bot.log")

        # Write sample applied jobs
        with open(applied_csv, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
            writer.writerow(["2026-10-01", "101", "Snowflake Data Engineer", "Acme", "Noida", "Applied", "http://naukri/job1"])
            writer.writerow(["2026-10-02", "102", "Databricks PySpark Developer", "Beta", "Gurugram", "Applied", "http://naukri/job2"])

        # Write sample external jobs
        with open(external_csv, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Date Discovered", "Job ID", "Company", "Priority Tier", "Priority Score", "Title", "Location", "Experience", "Direct Apply URL", "Naukri URL", "Status", "Notes"])
            writer.writerow(["2026-10-01", "201", "Gamma", "Tier 1", "1", "Azure Data Engineer", "Bengaluru", "3 Yrs", "http://job3", "http://naukri/3", "Pending", ""])

        # Write sample screening questions
        with open(sq_json, "w") as f:
            json.dump([
                {"question": "How many years of experience in DBT (Data Build Tool)?"},
                {"question": "Do you have hands-on experience with Apache Iceberg?"},
            ], f)

        # Write sample bot log
        with open(bot_log, "w") as f:
            f.write("2026-10-01 10:00:00 [INFO]   [Insight] Top keywords recruiters searched you for | Python | 15 times | SQL | 12 times\n")
            f.write("Evaluating: \"AWS Cloud Data Architect\" at \"Tech Corp\"\n")

        analyzer = SkillAnalyzer(paths={
            "applied_jobs": applied_csv,
            "external_jobs": external_csv,
            "screening_questions": sq_json,
            "bot_log": bot_log,
            "search_keywords": "/nonexistent.json"
        })

        results = analyzer.run_full_analysis()
        stats_map = {r["skill"]: r for r in results}

        # Check counts
        assert stats_map["Snowflake"]["applied_jobs"] == 1
        assert stats_map["Databricks"]["applied_jobs"] == 1
        assert stats_map["PySpark"]["applied_jobs"] == 1
        assert stats_map["Azure"]["external_jobs"] == 1
        assert stats_map["DBT"]["screening_questions"] == 1
        assert stats_map["Open Table Formats"]["screening_questions"] == 1
        assert stats_map["Python"]["recruiter_searches"] == 15
        assert stats_map["SQL"]["recruiter_searches"] == 12
        assert stats_map["AWS"]["unique_evaluated_jobs"] == 1


def test_formatters():
    analyzer = SkillAnalyzer()
    results = analyzer.run_full_analysis()
    
    table = analyzer.format_table(results, top=5)
    assert "DATA ENGINEERING & CLOUD TECH STACK MARKET INTELLIGENCE REPORT" in table

    md = analyzer.format_markdown(results, top=5)
    assert "# Data Engineering & Cloud Tech Stack Market Intelligence Report" in md
    assert "| Skill | Category |" in md

    summary = analyzer.format_summary(results)
    assert "EXECUTIVE SUMMARY & TOP MARKET TAKEAWAYS" in summary
