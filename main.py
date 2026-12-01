import os
import sys
import json
import logging
from browser import get_chrome_driver, ensure_login
from profile_booster import boost_profile, quick_boost_profile
from job_applier import apply_to_naukri_jobs
from job_agent_client import run_job_apply_agent_stage
from external_job_tracker import (
    backfill_external_jobs_from_applied_csv,
    load_external_jobs,
    EXTERNAL_JOBS_MD,
    EXTERNAL_JOBS_CSV,
)

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "naukri_bot.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ],
    force=True,
)
logger = logging.getLogger("NaukriBot")

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
CONFIG_EXAMPLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.example.json")


def load_config() -> dict:
    if not os.path.isfile(CONFIG_PATH):
        if os.path.isfile(CONFIG_EXAMPLE_PATH):
            raise FileNotFoundError(
                f"\n{'='*70}\n"
                f"Configuration file 'config.json' not found!\n\n"
                f"Please initialize your configuration by copying 'config.example.json':\n"
                f"  cp config.example.json config.json\n\n"
                f"Then edit 'config.json' with your personal details and job search criteria.\n"
                f"{'='*70}"
            )
        raise FileNotFoundError(f"Configuration file not found at: {CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def print_banner(config=None):
    tagline = "Configured for: Smart Career Automation"
    if config:
        personals = config.get("personals", {})
        search_cfg = config.get("search", {})
        role = personals.get("job_title") or (search_cfg.get("search_terms") or ["Technology Professional"])[0]
        skills = list((personals.get("skills_experience") or {}).keys())[:2]
        locs = personals.get("target_locations", []) or search_cfg.get("locations", [])
        parts = [role]
        if skills:
            parts.extend(skills)
        if locs:
            parts.append(locs[0])
        tagline = "Configured for: " + " | ".join(parts)

    print(rf"""
========================================================================
   _  __           __       _     ___       __         ___               ___         
  / |/ /___ _ __ __/ /__ ____(_)   / _ | __ __/ /____    / _ | ___  ___   / (_)__ ____
 /    // _ `// // //  '_// __/ /   / __ |/ // // __/ _ \  / __ |/ _ \/ _ \ / / / -_) __/
/_/|_/ \_,_/ \_,_//_/\_\/_/ /_/   /_/ |_|\_,_/ \__/\___/ /_/ |_/ .__/ .__//_/_/\__/_/   
                                                               /_/  /_/                   
========================================================================
  Auto Job Applier & Daily Profile Booster for Naukri.com
  {tagline}
========================================================================
""")


def main():
    config = load_config()
    print_banner(config)

    # If an argument is provided (e.g. `python main.py boost` or `python main.py apply`)
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else None

    if not arg:
        print("Choose an action:")
        print("  1) Full Automation (Profile Booster + AI Agent + Apply) [Default]")
        print("  2) Quick Profile Boost (~30s headline freshness touch)")
        print("  3) Full Profile Booster (Resume sync & recruiter actions)")
        print("  4) Auto-Apply to Jobs (AI Agent + Search Apply)")
        print("  5) Analytics Dashboard (Generate insights.html & tracker)")
        print("  6) Tech Skills Market Analysis & Query Insights (DuckDB)")
        print("  7) Exit")
        choice = input("\nEnter choice [1-7] (default 1): ").strip() or "1"
    else:
        if "quick" in arg or "headline" in arg:
            choice = "2"
        elif "boost" in arg or "refresh" in arg:
            choice = "3"
        elif "agent" in arg or "neo" in arg:
            choice = "agent"
        elif "apply" in arg:
            choice = "4"
        elif "tracker" in arg or "external" in arg or "insight" in arg or "dashboard" in arg or "html" in arg:
            choice = "5"
        elif "skill" in arg or "tech" in arg or "keyword" in arg or "query" in arg:
            choice = "6"
        else:
            choice = "1"

    if choice in ["7", "exit", "q"]:
        print("Exiting.")
        return

    if choice == "6":
        from skill_analyzer import SkillAnalyzer
        analyzer = SkillAnalyzer()
        results = analyzer.run_full_analysis()
        print(analyzer.format_table(results))
        print(analyzer.format_summary(results))
        return

    if choice == "5":
        logger.info("Generating Analytics Dashboard and syncing External Jobs...")
        backfilled = backfill_external_jobs_from_applied_csv(config)
        jobs = load_external_jobs()
        from insights_generator import generate_insights_html
        path = generate_insights_html()
        tier1 = sum(1 for j in jobs if "tier 1" in (j.get("Priority Tier") or "").lower())
        tier2 = sum(1 for j in jobs if "tier 2" in (j.get("Priority Tier") or "").lower())
        pending = sum(1 for j in jobs if "pending" in (j.get("Status") or "").lower())

        print("\n" + "=" * 65)
        print("            📊 NAUKRI BOT ANALYTICS & INSIGHTS              ")
        print("=" * 65)
        print(f"✓ Interactive Dashboard: {path}")
        print(f"✓ Total External Jobs:    {len(jobs)} ({tier1} Tier 1, {tier2} Tier 2, {pending} Pending)")
        if backfilled > 0:
            print(f"✓ Newly Indexed Roles:    {backfilled}")
        print(f"✓ External Jobs List:     {EXTERNAL_JOBS_MD}")
        print("-" * 65)
        print("Tip: Open insights.html directly in Chrome/Firefox to explore!")
        print("=" * 65 + "\n")
        return

    settings = config.get("settings", {})
    profile_dir = settings.get("chrome_profile_dir", "~/.naukri-bot-profile")
    headless = any(arg in sys.argv for arg in ["--headless", "-headless", "headless"]) or settings.get("headless", False)

    logger.info("Initializing browser with dedicated profile...")
    driver = get_chrome_driver(profile_dir=profile_dir, headless=headless)

    try:
        ensure_login(driver)

        if choice == "2":
            quick_boost_profile(driver, config)
        elif choice in ["1", "3"]:
            boost_profile(driver, config)

        if choice == "agent":
            # Dedicated run of Naukri Native Job Agent (Neo)
            agent_applied = 0
            try:
                agent_applied = run_job_apply_agent_stage(driver, config)
            except Exception as e:
                logger.warning(f"Native Job Apply Agent encountered an error: {e}")

            if agent_applied > 0:
                logger.info(f"\n★ SUCCESS: Native Neo Agent applied to {agent_applied} recommended jobs!")
            else:
                logger.info(
                    "\n✓ Native Neo Agent stage completed (0 new applications submitted - "
                    "recommendations may already be applied or non-matching)."
                )

        if choice in ["1", "4"]:
            if choice == "1":
                logger.info("\n☕ Candidate break: Browsing homepage naturally before searching jobs (12-20s)...")
                try:
                    import random
                    import time
                    from browser import human_scroll
                    driver.get("https://www.naukri.com/mnjuser/homepage")
                    time.sleep(random.uniform(5.0, 8.0))
                    human_scroll(driver, distance=350, steps=3)
                    time.sleep(random.uniform(3.0, 6.0))
                    human_scroll(driver, distance=-350, steps=2)
                    time.sleep(random.uniform(4.0, 7.0))
                except Exception:
                    import time
                    time.sleep(10)

            # In Full Automation (1) and Auto-Apply (4), first run the native Neo Job Apply Agent
            try:
                run_job_apply_agent_stage(driver, config)
            except Exception as e:
                logger.warning(f"Native Job Apply Agent stage skipped due to: {e}")

            apply_to_naukri_jobs(driver, config)

    except KeyboardInterrupt:
        logger.info("\nExecution interrupted by user.")
    except Exception as e:
        logger.error(f"Error during execution: {e}", exc_info=True)
    finally:
        logger.info("Closing browser session...")
        try:
            driver.quit()
        except Exception:
            pass
        logger.info("Done!")


if __name__ == "__main__":
    main()
