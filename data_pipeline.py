#!/usr/bin/env python3
"""
data_pipeline.py - Unified ETL & Transformation Engine
======================================================
Cleans, normalizes, enriches, and transforms job application and market intelligence
datasets symmetrically across Naukri and LinkedIn repositories.

Capabilities:
- Symmetrical canonical schema ingestion (Applied Jobs, External Jobs, Screening Q&A, Recruiter Leads).
- Robust date normalization (ISO, US 12-hour, timestamps).
- Title, seniority, company, and location parsing (detects Remote/Hybrid/On-site).
- Technical skill tagging via master taxonomy (skills_taxonomy.py).
- Historical data ingestion (e.g. 2,399 multi-year LinkedIn applications + 2,000+ interview Q&As).
- Ingestion into high-performance embedded DuckDB tables and views.
"""

import os
import re
import csv
import json
import logging
import tempfile
from datetime import datetime
from collections import Counter, defaultdict
from typing import Dict, List, Any, Optional, Tuple, Set

try:
    import duckdb
except ImportError:
    duckdb = None

from skills_taxonomy import (
    SKILL_TAXONOMY,
    SKILL_TO_CATEGORY,
    extract_skills_from_text,
    extract_skills_by_category,
    get_all_skills,
    get_taxonomy_categories,
    discover_unmapped_terms,
)

logger = logging.getLogger("DataPipeline")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


class DataPipeline:
    """
    Unified Data Cleaning & ETL Pipeline supporting local and cross-platform ingestion.
    """

    def __init__(
        self,
        base_dir: Optional[str] = None,
        naukri_dir: Optional[str] = None,
        linkedin_dir: Optional[str] = None,
        indeed_dir: Optional[str] = None,
    ):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))

        # Auto-detect sibling directories if not explicitly provided
        self.naukri_dir = naukri_dir or self._discover_repo_dir(
            ["Auto_job_applier_naukri", "auto_job_applier_naukri", "naukri"]
        )
        self.linkedin_dir = linkedin_dir or self._discover_repo_dir(
            ["Auto_job_applier_linkedIn", "auto_job_applier_linkedin", "Auto_job_applier_linkedin", "linkedin"]
        )
        self.indeed_dir = indeed_dir or self._discover_repo_dir(
            ["Auto_job_applier_indeed", "auto_job_applier_indeed", "indeed"]
        )

        # Output DuckDB path
        self.db_path = os.path.join(self.base_dir, "career_analytics.duckdb")

    def _discover_repo_dir(self, possible_names: List[str]) -> Optional[str]:
        """Auto-discovers sister repo directory if present."""
        current_name = os.path.basename(self.base_dir)
        for name in possible_names:
            if current_name.lower() == name.lower():
                return self.base_dir

        parent_dir = os.path.dirname(self.base_dir)
        for name in possible_names:
            candidate = os.path.join(parent_dir, name)
            if os.path.isdir(candidate):
                return candidate
        return None

    # =========================================================================
    # NORMALIZATION & CLEANING HELPERS
    # =========================================================================

    @staticmethod
    def parse_datetime(date_str: Optional[str]) -> Optional[str]:
        """
        Parses diverse date formats into canonical standard 'YYYY-MM-DD HH:MM:SS'.
        Supports:
          - ISO: '2026-09-20 11:04:04', '2026-09-20T11:04:04'
          - US 12-hr: '7/12/22, 5:23 AM', '10/24/23, 11:45 PM', '07/12/2022 05:23 AM'
          - Date only: '2026-09-20', '09/20/2026'
        """
        if not date_str:
            return None
        d = str(date_str).strip()
        if not d or d.lower() in ("none", "null", "nan"):
            return None

        # Try common formats
        date_formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%m/%d/%y, %I:%M %p",
            "%m/%d/%Y, %I:%M %p",
            "%m/%d/%y %I:%M %p",
            "%m/%d/%Y %I:%M %p",
            "%d/%m/%Y %H:%M:%S",
            "%Y-%m-%d",
            "%m/%d/%Y",
            "%d-%m-%Y",
        ]
        for fmt in date_formats:
            try:
                dt = datetime.strptime(d, fmt)
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue

        # Regex fallback for 'YYYY-MM-DD'
        m = re.search(r"(\d{4}-\d{2}-\d{2})", d)
        if m:
            return f"{m.group(1)} 00:00:00"

        return d

    @staticmethod
    def clean_title(title: Optional[str]) -> Tuple[str, str]:
        """
        Cleans job title and extracts seniority level.
        Returns: (clean_title, seniority)
        """
        if not title:
            return "Unknown Role", "Mid-Level"

        raw = str(title).strip()
        # Remove emojis and special decorative characters
        raw = re.sub(r"[\U00010000-\U0010ffff]", "", raw)
        raw = re.sub(r"[\u2600-\u27bf]", "", raw)
        raw = re.sub(r"\(.*?YOE.*?\)", "", raw, flags=re.I)
        raw = re.sub(r"\(\d+\+?\s*(?:yrs|years).*?\)", "", raw, flags=re.I)
        raw = re.sub(r"\b(urgent(?:ly)?\s+hiring|immediate\s+joiner)\b", "", raw, flags=re.I)
        raw = re.sub(r"[!#*]", "", raw)
        raw = re.sub(r"\s+", " ", raw).strip(" -|:,;!?./")

        clean = raw if raw else "Unknown Role"

        # Seniority extraction
        t_low = clean.lower()
        if any(w in t_low for w in ["principal", "director", "architect"]):
            seniority = "Principal / Architect"
        elif any(w in t_low for w in ["lead", "staff", "manager"]):
            seniority = "Lead / Staff"
        elif any(w in t_low for w in ["senior", "sr.", "sr ", "iii", "level 3", "level 2"]):
            seniority = "Senior"
        elif any(w in t_low for w in ["intern", "trainee", "fresher", "apprentice"]):
            seniority = "Intern / Entry"
        elif any(w in t_low for w in ["junior", "jr.", "jr ", "associate", "i", "level 1"]):
            seniority = "Junior"
        else:
            seniority = "Mid-Level"

        return clean, seniority

    @staticmethod
    def clean_company(company: Optional[str]) -> str:
        """
        Normalizes company name by stripping marketing slogans, partner tags, and corporate suffixes.
        """
        if not company:
            return "Unknown Company"
        c = str(company).strip()
        # Split on pipeline marketing (e.g. "Smart Tech LLC | Databricks Partner | Snowflake Partner")
        if "|" in c:
            c = c.split("|")[0].strip()
        # Strip common legal suffixes
        c = re.sub(r"\b(Pvt\.?\s*Ltd\.?|Private\s+Limited|Ltd\.?|LLC\.?|Inc\.?|Corp\.?|Services\s+Pvt\s+Ltd)\b", "", c, flags=re.I)
        c = re.sub(r"\s+", " ", c).strip(" ,.-")
        return c if c else "Unknown Company"

    @staticmethod
    def clean_location(location: Optional[str]) -> Dict[str, Any]:
        """
        Normalizes location string into city, is_remote, and is_hybrid flags.
        """
        loc_raw = str(location or "").strip()
        loc_low = loc_raw.lower()

        is_remote = any(r in loc_low for r in ["remote", "work from home", "wfh", "anywhere"])
        is_hybrid = "hybrid" in loc_low

        # Clean city name
        clean_loc = loc_raw
        clean_loc = re.sub(r"\b(remote|hybrid|on-site|onsite|work from home|wfh)\b", "", clean_loc, flags=re.I)
        clean_loc = re.sub(r"\(.*?\)", "", clean_loc)
        clean_loc = re.sub(r"\s+", " ", clean_loc).strip(" -,/")

        # Take primary city if comma-separated
        primary_city = clean_loc.split(",")[0].strip() if clean_loc else ("Remote" if is_remote else "Not specified")
        if not primary_city:
            primary_city = "Remote" if is_remote else "Not specified"

        return {
            "raw": loc_raw,
            "city": primary_city,
            "is_remote": is_remote,
            "is_hybrid": is_hybrid,
        }

    @staticmethod
    def clean_status(status: Optional[str], platform: str) -> str:
        """
        Maps platform-specific raw status strings to canonical states:
        - Applied
        - External Skipped
        - External Tracked
        - Easy Apply
        - Failed
        """
        s = str(status or "").strip()
        s_low = s.lower()
        if "skip" in s_low:
            return "External Skipped"
        if "fail" in s_low or "error" in s_low:
            return "Failed"
        if "easy apply" in s_low:
            return "Applied (Easy Apply)"
        if "neo agent" in s_low:
            return "Applied (Neo Agent)"
        if "historical" in s_low:
            return "Applied (Historical)"
        if "applied" in s_low:
            return f"Applied ({platform.title()})"
        if "pending" in s_low:
            return "External Tracked"
        return s if s else "Applied"

    # Candidate profile fields exported inside LinkedIn historical QA blobs (not job requirements)
    PROFILE_QA_KEYS = {
        "email address", "mobile phone number", "phone", "first name", "last name",
        "company", "dates of employment", "your title", "description", "summary",
        "headline", "cover letter", "skill set", "degree", "school",
        "major / field of study", "dates attended", "city", "location (city)",
        "linkedin profile", "website", "github", "portfolio", "submit a resume",
        "携帯電話番号", "メールアドレス", "履歴書またはlinkedinのプロフィールを送信してください",
    }

    @classmethod
    def _parse_real_qa_pairs(cls, qa_blob: Optional[str]) -> List[Tuple[str, str]]:
        """Parses LinkedIn QA blob into (question, answer) pairs, excluding self-profile fields."""
        if not qa_blob:
            return []
        pairs: List[Tuple[str, str]] = []
        for item in re.split(r"[|\n]", str(qa_blob)):
            item = item.strip()
            if not item:
                continue
            if "?:" in item:
                q, a = item.split("?:", 1)
                q = q.strip() + "?"
            elif ":" in item:
                q, a = item.split(":", 1)
                q = q.strip()
            else:
                q, a = item, ""
            a = a.strip()
            if not q or len(q) < 5:
                continue
            q_low = q.lower()
            if q_low in cls.PROFILE_QA_KEYS or any(
                b in q_low for b in ("phone number", "email address", "submit a resume")
            ):
                continue
            pairs.append((q, a))
        return pairs

    # =========================================================================
    # DATA INGESTION & EXTRACTION
    # =========================================================================

    def load_applied_jobs(self, source: str = "all") -> List[Dict[str, Any]]:
        """
        Loads, cleans, and deduplicates applied job records across Naukri and LinkedIn.
        """
        records: List[Dict[str, Any]] = []
        seen_keys: Set[str] = set()

        # 1. Naukri applied_jobs.csv
        if source in ("all", "naukri") and self.naukri_dir:
            n_path = os.path.join(self.naukri_dir, "applied_jobs.csv")
            if os.path.isfile(n_path):
                try:
                    with open(n_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date"))
                            raw_title = row.get("Title", "")
                            raw_comp = row.get("Company", "")
                            raw_loc = row.get("Location", "")
                            jid = (row.get("Job ID") or "").strip()
                            url = (row.get("Job URL") or "").strip()
                            st = (row.get("Status") or "Applied").strip()

                            if not raw_title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(raw_title)
                            clean_c = self.clean_company(raw_comp)
                            loc_info = self.clean_location(raw_loc)
                            skills = extract_skills_from_text(f"{raw_title} {clean_t}")

                            # Deduplication key
                            dedup_key = f"naukri:{jid}" if jid else f"naukri:{clean_c}:{clean_t}:{dt}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date": dt,
                                "job_id": jid,
                                "title": raw_title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "company": raw_comp,
                                "clean_company": clean_c,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "is_hybrid": loc_info["is_hybrid"],
                                "status": self.clean_status(st, "naukri"),
                                "job_url": url,
                                "platform": "naukri",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading Naukri applied_jobs.csv: {e}")

        # 2. LinkedIn applied_jobs.csv
        if source in ("all", "linkedin") and self.linkedin_dir:
            l_path = os.path.join(self.linkedin_dir, "applied_jobs.csv")
            if os.path.isfile(l_path):
                try:
                    with open(l_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date"))
                            raw_title = row.get("Title", "")
                            raw_comp = row.get("Company", "")
                            raw_loc = row.get("Location", "")
                            jid = (row.get("Job ID") or "").strip()
                            url = (row.get("Job URL") or "").strip()
                            st = (row.get("Status") or "Applied").strip()

                            if not raw_title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(raw_title)
                            clean_c = self.clean_company(raw_comp)
                            loc_info = self.clean_location(raw_loc)
                            skills = extract_skills_from_text(f"{raw_title} {clean_t}")

                            dedup_key = f"linkedin:{jid}" if jid else f"linkedin:{clean_c}:{clean_t}:{dt}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date": dt,
                                "job_id": jid,
                                "title": raw_title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "company": raw_comp,
                                "clean_company": clean_c,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "is_hybrid": loc_info["is_hybrid"],
                                "status": self.clean_status(st, "linkedin"),
                                "job_url": url,
                                "platform": "linkedin",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading LinkedIn applied_jobs.csv: {e}")

        # 3. LinkedIn historical_job_applications_all.csv
        if source in ("all", "linkedin") and self.linkedin_dir:
            h_path = os.path.join(self.linkedin_dir, "historical_job_applications_all.csv")
            if os.path.isfile(h_path):
                try:
                    with open(h_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date"))
                            raw_title = row.get("Title", "")
                            raw_comp = row.get("Company", "")
                            url = (row.get("Job URL") or "").strip()
                            qa_text = row.get("QA", "")

                            if not raw_title and not url:
                                continue

                            # Extract job id from LinkedIn URL if present
                            jid_match = re.search(r"view/(\d+)", url)
                            jid = jid_match.group(1) if jid_match else ""

                            clean_t, seniority = self.clean_title(raw_title)
                            clean_c = self.clean_company(raw_comp)
                            loc_info = self.clean_location("")
                            real_qa = self._parse_real_qa_pairs(qa_text)
                            qa_questions_text = " ".join(q for q, _ in real_qa)
                            skills = extract_skills_from_text(f"{raw_title} {clean_t} {qa_questions_text}")

                            dedup_key = f"linkedin:{jid}" if jid else f"linkedin:{clean_c}:{clean_t}:{dt}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date": dt,
                                "job_id": jid,
                                "title": raw_title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "company": raw_comp,
                                "clean_company": clean_c,
                                "location": "Not specified",
                                "is_remote": loc_info["is_remote"],
                                "is_hybrid": loc_info["is_hybrid"],
                                "status": "Applied (Historical)",
                                "job_url": url,
                                "platform": "linkedin",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading historical_job_applications_all.csv: {e}")

        # 4. Indeed applied_jobs.csv
        if source in ("all", "indeed") and self.indeed_dir:
            i_path = os.path.join(self.indeed_dir, "applied_jobs.csv")
            if os.path.isfile(i_path):
                try:
                    with open(i_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date"))
                            raw_title = row.get("Title", "")
                            raw_comp = row.get("Company", "")
                            raw_loc = row.get("Location", "")
                            jid = (row.get("Job ID") or "").strip()
                            url = (row.get("Job URL") or "").strip()
                            st = (row.get("Status") or "Applied").strip()

                            if not raw_title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(raw_title)
                            clean_c = self.clean_company(raw_comp)
                            loc_info = self.clean_location(raw_loc)
                            skills = extract_skills_from_text(f"{raw_title} {clean_t}")

                            dedup_key = f"indeed:{jid}" if jid else f"indeed:{clean_c}:{clean_t}:{dt}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date": dt,
                                "job_id": jid,
                                "title": raw_title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "company": raw_comp,
                                "clean_company": clean_c,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "is_hybrid": loc_info["is_hybrid"],
                                "status": self.clean_status(st, "indeed"),
                                "job_url": url,
                                "platform": "indeed",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading Indeed applied_jobs.csv: {e}")

        # Sort by date descending (safely handle None)
        records.sort(key=lambda r: r.get("date") or "1970-01-01", reverse=True)
        return records

    def load_external_jobs(self, source: str = "all") -> List[Dict[str, Any]]:
        """
        Loads, cleans, and normalizes external job postings from both repositories.
        """
        records: List[Dict[str, Any]] = []
        seen_keys: Set[str] = set()

        # 1. Naukri external_jobs.csv
        if source in ("all", "naukri") and self.naukri_dir:
            n_path = os.path.join(self.naukri_dir, "external_jobs.csv")
            if os.path.isfile(n_path):
                try:
                    with open(n_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date Discovered") or row.get("Date"))
                            jid = (row.get("Job ID") or "").strip()
                            comp = (row.get("Company") or "").strip()
                            title = (row.get("Title") or "").strip()
                            loc = (row.get("Location") or "").strip()
                            tier = (row.get("Priority Tier") or "Tier 3 (Standard)").strip()
                            score_val = row.get("Priority Score") or "0"
                            try:
                                score = int(score_val)
                            except ValueError:
                                score = 0
                            exp = (row.get("Experience") or row.get("Experience Requirement") or "").strip()
                            direct_url = (row.get("Direct Apply URL") or row.get("External Apply URL") or "").strip()
                            platform_url = (row.get("Naukri URL") or row.get("Platform URL") or row.get("Job URL") or "").strip()
                            st = (row.get("Status") or "Pending").strip()
                            notes = (row.get("Notes") or "").strip()

                            if not title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(title)
                            clean_c = self.clean_company(comp)
                            loc_info = self.clean_location(loc)
                            skills = extract_skills_from_text(f"{title} {notes}")

                            dedup_key = f"naukri_ext:{jid}" if jid else f"naukri_ext:{clean_c}:{clean_t}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date_discovered": dt,
                                "job_id": jid,
                                "company": comp,
                                "clean_company": clean_c,
                                "title": title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "priority_tier": tier,
                                "priority_score": score,
                                "experience": exp,
                                "platform_url": platform_url,
                                "external_apply_url": direct_url,
                                "status": st,
                                "notes": notes,
                                "platform": "naukri",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading Naukri external_jobs.csv: {e}")

        # 2. LinkedIn external_jobs.csv
        if source in ("all", "linkedin") and self.linkedin_dir:
            l_path = os.path.join(self.linkedin_dir, "external_jobs.csv")
            if os.path.isfile(l_path):
                try:
                    with open(l_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date Discovered") or row.get("Date"))
                            jid = (row.get("Job ID") or "").strip()
                            tier = (row.get("Priority Tier") or "Tier 3 (Standard)").strip()
                            score_val = row.get("Priority Score") or "0"
                            try:
                                score = int(score_val)
                            except ValueError:
                                score = 0
                            comp = (row.get("Company") or "").strip()
                            title = (row.get("Title") or "").strip()
                            loc = (row.get("Location") or "").strip()
                            exp = (row.get("Experience Requirement") or row.get("Experience") or "").strip()
                            platform_url = (row.get("LinkedIn URL") or row.get("Platform URL") or "").strip()
                            external_url = (row.get("External Apply URL") or row.get("Direct Apply URL") or "").strip()
                            st = (row.get("Status") or "Pending").strip()
                            notes = (row.get("Notes") or "").strip()

                            if not title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(title)
                            clean_c = self.clean_company(comp)
                            loc_info = self.clean_location(loc)
                            skills = extract_skills_from_text(f"{title} {notes}")

                            dedup_key = f"linkedin_ext:{jid}" if jid else f"linkedin_ext:{clean_c}:{clean_t}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date_discovered": dt,
                                "job_id": jid,
                                "company": comp,
                                "clean_company": clean_c,
                                "title": title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "priority_tier": tier,
                                "priority_score": score,
                                "experience": exp,
                                "platform_url": platform_url,
                                "external_apply_url": external_url,
                                "status": st,
                                "notes": notes,
                                "platform": "linkedin",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading LinkedIn external_jobs.csv: {e}")

        # 3. Indeed external_jobs.csv
        if source in ("all", "indeed") and self.indeed_dir:
            i_path = os.path.join(self.indeed_dir, "external_jobs.csv")
            if os.path.isfile(i_path):
                try:
                    with open(i_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            dt = self.parse_datetime(row.get("Date Discovered") or row.get("Date"))
                            jid = (row.get("Job ID") or "").strip()
                            comp = (row.get("Company") or "").strip()
                            title = (row.get("Title") or "").strip()
                            loc = (row.get("Location") or "").strip()
                            tier = (row.get("Priority Tier") or "Tier 3 (Standard)").strip()
                            score_val = row.get("Priority Score") or "0"
                            try:
                                score = int(score_val)
                            except ValueError:
                                score = 0
                            exp = (row.get("Experience") or row.get("Experience Requirement") or "").strip()
                            direct_url = (row.get("Direct Apply URL") or row.get("External Apply URL") or "").strip()
                            platform_url = (row.get("Indeed URL") or row.get("Platform URL") or row.get("Job URL") or "").strip()
                            st = (row.get("Status") or "Pending Manual Apply").strip()
                            notes = (row.get("Notes") or "").strip()

                            if not title and not jid:
                                continue

                            clean_t, seniority = self.clean_title(title)
                            clean_c = self.clean_company(comp)
                            loc_info = self.clean_location(loc)
                            skills = extract_skills_from_text(f"{title} {notes}")

                            dedup_key = f"indeed_ext:{jid}" if jid else f"indeed_ext:{clean_c}:{clean_t}"
                            if dedup_key in seen_keys:
                                continue
                            seen_keys.add(dedup_key)

                            records.append({
                                "date_discovered": dt,
                                "job_id": jid,
                                "company": comp,
                                "clean_company": clean_c,
                                "title": title,
                                "clean_title": clean_t,
                                "seniority": seniority,
                                "location": loc_info["city"],
                                "is_remote": loc_info["is_remote"],
                                "is_hybrid": loc_info["is_hybrid"],
                                "priority_tier": tier,
                                "priority_score": score,
                                "experience": exp,
                                "platform_url": platform_url,
                                "external_apply_url": direct_url or platform_url,
                                "status": st,
                                "notes": notes,
                                "platform": "indeed",
                                "skills": skills,
                                "skills_count": len(skills),
                            })
                except Exception as e:
                    logger.warning(f"Error loading Indeed external_jobs.csv: {e}")

        records.sort(key=lambda r: (r.get("priority_score", 0), r.get("date_discovered") or "1970-01-01"), reverse=True)
        return records

    def load_screening_questions(self, source: str = "all") -> List[Dict[str, Any]]:
        """
        Loads and cleans screening questions and technical interview criteria from:
        - Naukri screening_questions.json
        - LinkedIn linkedin_screening_qa_bank.json
        - LinkedIn historical_job_applications_all.csv (embedded Q&As)
        """
        questions: List[Dict[str, Any]] = []
        seen_q: Set[str] = set()

        # 1. Naukri screening_questions.json
        if source in ("all", "naukri") and self.naukri_dir:
            n_path = os.path.join(self.naukri_dir, "screening_questions.json")
            if os.path.isfile(n_path):
                try:
                    with open(n_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if isinstance(data, list):
                            for item in data:
                                q_text = (item.get("question") or "").strip()
                                if not q_text:
                                    continue
                                q_norm = re.sub(r"\s+", " ", q_text.lower())
                                skills = extract_skills_from_text(q_text)
                                questions.append({
                                    "timestamp": self.parse_datetime(item.get("timestamp")),
                                    "platform": "naukri",
                                    "job_title": item.get("job_title", "Unknown Job"),
                                    "company": self.clean_company(item.get("company", "Unknown")),
                                    "question": q_text,
                                    "field_type": item.get("field_type", "text"),
                                    "answer": str(item.get("answer", "")),
                                    "status": item.get("status", "answered"),
                                    "skills": skills,
                                })
                except Exception as e:
                    logger.warning(f"Error loading Naukri screening_questions.json: {e}")

        # 2. LinkedIn QA bank
        if source in ("all", "linkedin") and self.linkedin_dir:
            l_bank = os.path.join(self.linkedin_dir, "linkedin_screening_qa_bank.json")
            if os.path.isfile(l_bank):
                try:
                    with open(l_bank, "r", encoding="utf-8") as f:
                        qa_dict = json.load(f)
                        if isinstance(qa_dict, dict):
                            for q_text, ans_text in qa_dict.items():
                                q_strip = q_text.strip()
                                if not q_strip:
                                    continue
                                skills = extract_skills_from_text(q_strip)
                                questions.append({
                                    "timestamp": None,
                                    "platform": "linkedin",
                                    "job_title": "General Screening Bank",
                                    "company": "LinkedIn Recruiters",
                                    "question": q_strip,
                                    "field_type": "text",
                                    "answer": str(ans_text),
                                    "status": "answered",
                                    "skills": skills,
                                })
                except Exception as e:
                    logger.warning(f"Error loading linkedin_screening_qa_bank.json: {e}")

        # 3. LinkedIn historical embedded QA
        if source in ("all", "linkedin") and self.linkedin_dir:
            h_path = os.path.join(self.linkedin_dir, "historical_job_applications_all.csv")
            if os.path.isfile(h_path):
                try:
                    with open(h_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            qa_blob = (row.get("QA") or "").strip()
                            if not qa_blob:
                                continue
                            dt = self.parse_datetime(row.get("Date"))
                            title = row.get("Title", "Unknown")
                            company = self.clean_company(row.get("Company", "Unknown"))

                            # Split pairs by '|' or '\n' and filter out candidate profile metadata
                            for q, a in self._parse_real_qa_pairs(qa_blob):
                                skills = extract_skills_from_text(q)
                                questions.append({
                                    "timestamp": dt,
                                    "platform": "linkedin",
                                    "job_title": title,
                                    "company": company,
                                    "question": q,
                                    "field_type": "text",
                                    "answer": a,
                                    "status": "answered",
                                    "skills": skills,
                                })
                except Exception as e:
                    logger.warning(f"Error parsing historical QA from LinkedIn: {e}")

        return questions

    def load_recruiter_touchpoints(self, source: str = "all") -> List[Dict[str, Any]]:
        """
        Loads recruiter contact intelligence and search appearances.
        """
        touchpoints: List[Dict[str, Any]] = []

        # 1. LinkedIn Recruiter Leads
        if source in ("all", "linkedin") and self.linkedin_dir:
            leads_path = os.path.join(self.linkedin_dir, "recruiter_job_leads.csv")
            if os.path.isfile(leads_path):
                try:
                    with open(leads_path, "r", encoding="utf-8", errors="replace") as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            name = (row.get("Recruiter / Poster") or "").strip()
                            headline = (row.get("Headline") or "").strip()
                            skills_text = (row.get("Key Skills") or "").strip()
                            skills = [s.strip() for s in skills_text.split(",") if s.strip()] or extract_skills_from_text(f"{headline} {row.get('Snippet Preview', '')}")
                            touchpoints.append({
                                "date": self.parse_datetime(row.get("Date Extracted")),
                                "platform": "linkedin",
                                "type": "recruiter_lead",
                                "contact_name": name,
                                "headline": headline,
                                "company": self.clean_company(headline.split(" at ")[-1] if " at " in headline else ""),
                                "category": row.get("Job Category", "Tech"),
                                "emails": row.get("Extracted Emails", ""),
                                "phones": row.get("Extracted Phones", ""),
                                "profile_url": row.get("Recruiter Profile URL", ""),
                                "skills": skills,
                            })
                except Exception as e:
                    logger.warning(f"Error loading recruiter_job_leads.csv: {e}")

        # 2. Naukri Search Appearances Keywords
        if source in ("all", "naukri") and self.naukri_dir:
            search_path = os.path.join(self.naukri_dir, "search_appearances_keywords.json")
            if os.path.isfile(search_path):
                try:
                    with open(search_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        raw_insights = data.get("raw_insights", [])
                        for item in raw_insights:
                            summary = item.get("summary", "")
                            # Parse out "Keyword | Count times"
                            parts = [p.strip() for p in summary.split("|")]
                            for idx, part in enumerate(parts):
                                if "times" in part and idx > 0:
                                    kw = parts[idx - 1]
                                    m_count = re.search(r"(\d+)", part)
                                    count = int(m_count.group(1)) if m_count else 1
                                    skills = extract_skills_from_text(kw)
                                    touchpoints.append({
                                        "date": self.parse_datetime(item.get("timestamp")),
                                        "platform": "naukri",
                                        "type": "recruiter_search_appearance",
                                        "contact_name": "Naukri Recruiter Resdex",
                                        "headline": f"Recruiter Search for: {kw}",
                                        "company": "Recruiter Search Impression",
                                        "category": "Resdex",
                                        "emails": "",
                                        "phones": "",
                                        "profile_url": "",
                                        "skills": skills,
                                        "count": count,
                                    })
                except Exception as e:
                    logger.warning(f"Error loading search_appearances_keywords.json: {e}")

        return touchpoints

    def compute_skill_demand(
        self,
        applied_jobs: List[Dict[str, Any]],
        external_jobs: List[Dict[str, Any]],
        questions: List[Dict[str, Any]],
        recruiter_touchpoints: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Computes aggregated market intelligence for all skills across touchpoints and platforms.
        """
        counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {
            "total": 0,
            "applied": 0,
            "external": 0,
            "questions": 0,
            "recruiter": 0,
            "naukri": 0,
            "linkedin": 0,
            "indeed": 0,
        })

        # Count from Applied Jobs
        for job in applied_jobs:
            plat = job.get("platform", "other")
            for skill in job.get("skills", []):
                counts[skill]["total"] += 1
                counts[skill]["applied"] += 1
                counts[skill][plat] = counts[skill].get(plat, 0) + 1

        # Count from External Jobs
        for job in external_jobs:
            plat = job.get("platform", "other")
            for skill in job.get("skills", []):
                counts[skill]["total"] += 1
                counts[skill]["external"] += 1
                counts[skill][plat] = counts[skill].get(plat, 0) + 1

        # Count from Screening Questions
        for q in questions:
            plat = q.get("platform", "other")
            for skill in q.get("skills", []):
                counts[skill]["total"] += 1
                counts[skill]["questions"] += 1
                counts[skill][plat] = counts[skill].get(plat, 0) + 1

        # Count from Recruiter Touchpoints
        for tp in recruiter_touchpoints:
            plat = tp.get("platform", "other")
            factor = tp.get("count", 1)
            for skill in tp.get("skills", []):
                counts[skill]["total"] += factor
                counts[skill]["recruiter"] += factor
                counts[skill][plat] = counts[skill].get(plat, 0) + factor

        # Build table
        result: List[Dict[str, Any]] = []
        for skill_name, data in counts.items():
            category = SKILL_TO_CATEGORY.get(skill_name, "Other Technical Skills")
            result.append({
                "skill": skill_name,
                "category": category,
                "total_mentions": data["total"],
                "applied_count": data["applied"],
                "external_count": data["external"],
                "question_count": data["questions"],
                "recruiter_count": data["recruiter"],
                "naukri_count": data["naukri"],
                "linkedin_count": data["linkedin"],
                "indeed_count": data.get("indeed", 0),
            })

        result.sort(key=lambda x: x["total_mentions"], reverse=True)
        return result

    # =========================================================================
    # DUCKDB INGESTION & PIPELINE EXECUTION
    # =========================================================================

    def run_etl(
        self,
        target_db_path: Optional[str] = None,
        source: str = "all",
    ) -> Dict[str, Any]:
        """
        Executes the end-to-end cleaning, transformation, and DuckDB loading pipeline.
        Returns pipeline summary metrics.
        """
        db_path = target_db_path or self.db_path
        logger.info(f"Starting Data Transformation & ETL Pipeline (source: {source})...")

        applied_jobs = self.load_applied_jobs(source=source)
        logger.info(f"  ✓ Cleaned & Normalized Applied Jobs: {len(applied_jobs):,}")

        external_jobs = self.load_external_jobs(source=source)
        logger.info(f"  ✓ Cleaned & Normalized External Jobs: {len(external_jobs):,}")

        questions = self.load_screening_questions(source=source)
        logger.info(f"  ✓ Cleaned & Normalized Screening Questions: {len(questions):,}")

        recruiter_touchpoints = self.load_recruiter_touchpoints(source=source)
        logger.info(f"  ✓ Cleaned Recruiter Touchpoints & Resdex Searches: {len(recruiter_touchpoints):,}")

        skill_demand = self.compute_skill_demand(applied_jobs, external_jobs, questions, recruiter_touchpoints)
        logger.info(f"  ✓ Aggregated Skill Intelligence for {len(skill_demand)} technical competencies")

        # Dynamically discover emerging unmapped keywords to prevent confirmation bias
        market_texts = (
            [j.get("title", "") for j in applied_jobs]
            + [j.get("title", "") + " " + j.get("notes", "") for j in external_jobs]
            + [q.get("question", "") for q in questions]
        )
        unmapped_terms = discover_unmapped_terms(market_texts, min_freq=5, top_n=50)
        logger.info(f"  ✓ Discovered {len(unmapped_terms)} emerging unmapped market keywords via dynamic NLP extraction")

        if duckdb:
            self._save_to_duckdb(
                db_path=db_path,
                applied_jobs=applied_jobs,
                external_jobs=external_jobs,
                questions=questions,
                recruiter_touchpoints=recruiter_touchpoints,
                skill_demand=skill_demand,
                unmapped_terms=unmapped_terms,
            )
            logger.info(f"  ✓ Persisted unified tables and analytics views to: {db_path}")

        summary = {
            "applied_jobs_count": len(applied_jobs),
            "external_jobs_count": len(external_jobs),
            "questions_count": len(questions),
            "recruiter_touchpoints_count": len(recruiter_touchpoints),
            "skills_tracked_count": len(skill_demand),
            "unmapped_keywords_count": len(unmapped_terms),
            "db_path": db_path,
        }
        return summary

    @staticmethod
    def _bulk_insert_ndjson(
        con,
        table_name: str,
        columns_spec: List[Tuple[str, str]],
        rows: List[Dict[str, Any]],
    ) -> None:
        """Bulk-loads a list of dicts into an existing DuckDB table via NDJSON in ~0.2s."""
        if not rows:
            return
        col_names = [name for name, _ in columns_spec]
        schema_sql = ", ".join(f"'{name}': '{dtype}'" for name, dtype in columns_spec)
        select_cols = ", ".join(col_names)
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
                tmp_path = tf.name
                for r in rows:
                    tf.write(json.dumps({k: r.get(k) for k in col_names}, ensure_ascii=False) + "\n")
            safe_path = tmp_path.replace("'", "''")
            con.execute(
                f"INSERT INTO {table_name} SELECT {select_cols} FROM read_json('{safe_path}', format='newline_delimited', columns={{{schema_sql}}})"
            )
        finally:
            if tmp_path and os.path.isfile(tmp_path):
                os.unlink(tmp_path)

    def _save_to_duckdb(
        self,
        db_path: str,
        applied_jobs: List[Dict[str, Any]],
        external_jobs: List[Dict[str, Any]],
        questions: List[Dict[str, Any]],
        recruiter_touchpoints: List[Dict[str, Any]],
        skill_demand: List[Dict[str, Any]],
        unmapped_terms: Optional[List[Tuple[str, int]]] = None,
    ) -> None:
        """Saves clean normalized data into DuckDB with typed tables."""
        con = duckdb.connect(db_path)
        try:
            # 1. applied_jobs table
            applied_cols = [
                ("date", "TIMESTAMP"), ("job_id", "VARCHAR"), ("title", "VARCHAR"),
                ("clean_title", "VARCHAR"), ("seniority", "VARCHAR"), ("company", "VARCHAR"),
                ("clean_company", "VARCHAR"), ("location", "VARCHAR"), ("is_remote", "BOOLEAN"),
                ("is_hybrid", "BOOLEAN"), ("status", "VARCHAR"), ("job_url", "VARCHAR"),
                ("platform", "VARCHAR"), ("skills", "VARCHAR[]"), ("skills_count", "INTEGER"),
            ]
            con.execute("DROP TABLE IF EXISTS applied_jobs")
            con.execute(f"CREATE TABLE applied_jobs ({', '.join(f'{c} {t}' for c, t in applied_cols)})")
            self._bulk_insert_ndjson(con, "applied_jobs", applied_cols, applied_jobs)

            # 2. external_jobs table
            ext_cols = [
                ("date_discovered", "TIMESTAMP"), ("job_id", "VARCHAR"), ("company", "VARCHAR"),
                ("clean_company", "VARCHAR"), ("title", "VARCHAR"), ("clean_title", "VARCHAR"),
                ("seniority", "VARCHAR"), ("location", "VARCHAR"), ("is_remote", "BOOLEAN"),
                ("priority_tier", "VARCHAR"), ("priority_score", "INTEGER"), ("experience", "VARCHAR"),
                ("platform_url", "VARCHAR"), ("external_apply_url", "VARCHAR"), ("status", "VARCHAR"),
                ("notes", "VARCHAR"), ("platform", "VARCHAR"), ("skills", "VARCHAR[]"), ("skills_count", "INTEGER"),
            ]
            con.execute("DROP TABLE IF EXISTS external_jobs")
            con.execute(f"CREATE TABLE external_jobs ({', '.join(f'{c} {t}' for c, t in ext_cols)})")
            self._bulk_insert_ndjson(con, "external_jobs", ext_cols, external_jobs)

            # 3. screening_questions table
            q_cols = [
                ("timestamp", "TIMESTAMP"), ("platform", "VARCHAR"), ("job_title", "VARCHAR"),
                ("company", "VARCHAR"), ("question", "VARCHAR"), ("field_type", "VARCHAR"),
                ("answer", "VARCHAR"), ("status", "VARCHAR"), ("skills", "VARCHAR[]"),
            ]
            con.execute("DROP TABLE IF EXISTS screening_questions")
            con.execute(f"CREATE TABLE screening_questions ({', '.join(f'{c} {t}' for c, t in q_cols)})")
            self._bulk_insert_ndjson(con, "screening_questions", q_cols, questions)

            # 4. skills_demand table
            skill_cols = [
                ("skill", "VARCHAR"), ("category", "VARCHAR"), ("total_mentions", "INTEGER"),
                ("applied_count", "INTEGER"), ("external_count", "INTEGER"), ("question_count", "INTEGER"),
                ("recruiter_count", "INTEGER"), ("naukri_count", "INTEGER"), ("linkedin_count", "INTEGER"),
                ("indeed_count", "INTEGER"),
            ]
            con.execute("DROP TABLE IF EXISTS skills_demand")
            con.execute("""
                CREATE TABLE skills_demand (
                    skill VARCHAR PRIMARY KEY,
                    category VARCHAR,
                    total_mentions INTEGER,
                    applied_count INTEGER,
                    external_count INTEGER,
                    question_count INTEGER,
                    recruiter_count INTEGER,
                    naukri_count INTEGER,
                    linkedin_count INTEGER,
                    indeed_count INTEGER DEFAULT 0
                )
            """)
            self._bulk_insert_ndjson(
                con,
                "skills_demand",
                skill_cols,
                [{**r, "indeed_count": r.get("indeed_count", 0)} for r in skill_demand],
            )

            # 5. unmapped_keywords table (Dynamic discovery)
            if unmapped_terms:
                con.execute("DROP TABLE IF EXISTS unmapped_keywords")
                con.execute("""
                    CREATE TABLE unmapped_keywords (
                        keyword VARCHAR PRIMARY KEY,
                        frequency INTEGER
                    )
                """)
                self._bulk_insert_ndjson(
                    con,
                    "unmapped_keywords",
                    [("keyword", "VARCHAR"), ("frequency", "INTEGER")],
                    [{"keyword": k, "frequency": f} for k, f in unmapped_terms],
                )

            # Create high-performance analytical views
            con.execute("""
                CREATE OR REPLACE VIEW v_top_skills AS
                SELECT skill, category, total_mentions, applied_count, external_count,
                       naukri_count, linkedin_count, indeed_count
                FROM skills_demand
                ORDER BY total_mentions DESC
            """)

            con.execute("""
                CREATE OR REPLACE VIEW v_company_activity AS
                SELECT clean_company AS company, platform, COUNT(*) AS application_count,
                       MAX(date) AS last_applied
                FROM applied_jobs
                GROUP BY clean_company, platform
                ORDER BY application_count DESC
            """)

            con.execute("""
                CREATE OR REPLACE VIEW v_location_trends AS
                SELECT location, is_remote, COUNT(*) AS total_postings
                FROM (
                    SELECT location, is_remote FROM applied_jobs
                    UNION ALL
                    SELECT location, is_remote FROM external_jobs
                )
                GROUP BY location, is_remote
                ORDER BY total_postings DESC
            """)

        finally:
            con.close()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Unified Job Applier ETL Data Pipeline")
    parser.add_argument("--source", choices=["all", "naukri", "linkedin", "indeed"], default="all", help="Data source to ingest")
    parser.add_argument("--output", type=str, default=None, help="Target DuckDB database path")
    args = parser.parse_args()

    pipeline = DataPipeline()
    summary = pipeline.run_etl(target_db_path=args.output, source=args.source)

    print("\n" + "=" * 65)
    print("      🚀 CAREER INTELLIGENCE DATA PIPELINE EXECUTION DONE       ")
    print("=" * 65)
    print(f"✓ Applied Applications Processed:    {summary['applied_jobs_count']:,}")
    print(f"✓ External Jobs Discovered:          {summary['external_jobs_count']:,}")
    print(f"✓ Screening Questions Normalized:    {summary['questions_count']:,}")
    print(f"✓ Recruiter Leads & Touchpoints:     {summary['recruiter_touchpoints_count']:,}")
    print(f"✓ Technical Skills Tracked:          {summary['skills_tracked_count']:,}")
    print(f"✓ Database Ready:                    {summary['db_path']}")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
