import os
import json
import pytest
from job_applier import (
    is_title_relevant,
    is_location_match,
    parse_experience_range,
    is_experience_suitable,
    find_naukri_apply_button,
    is_hard_quota_limit,
)
from chatbot_handler import (
    resolve_text_question,
    resolve_chip_choice,
    check_apply_success,
    sanitize_whole_number,
    is_whole_number_required,
    fill_text_input,
    handle_drawer_checkboxes,
    parse_dob_string,
    handle_drawer_dob_picker,
)


def test_title_relevance_filter():
    bad_words = [
        "Full Stack", "Frontend", "Android", "iOS", "UI/UX", "Web Developer",
        "Lead", "Principal", "Architect", "Engineering Manager", "Director", "Intern",
        "Tester", "Testing", "QA", "SDET", "Virtual Business", "Relationship Manager", "RM",
        "Sales", "SRE", "DevOps", "Data Scientist", "Scientist", "Senior Resource"
    ]
    mandatory_words = [
        "data engineer", "data engineering", "data engg", "data eng", "data developer",
        "big data", "pyspark", "spark", "databricks", "etl", "data platform", "data pipeline"
    ]

    # Should be rejected by blacklist
    assert is_title_relevant("Senior Full Stack Developer", bad_words, mandatory_words) is False
    assert is_title_relevant("Frontend Engineer", bad_words, mandatory_words) is False
    assert is_title_relevant("Lead Data Engineer", bad_words, mandatory_words) is False
    assert is_title_relevant("Principal Data Engineer", bad_words, mandatory_words) is False
    assert is_title_relevant("Data Architect", bad_words, mandatory_words) is False
    assert is_title_relevant("Etl Tester-INFY 26", bad_words, mandatory_words) is False
    assert is_title_relevant("Data Scientist_ NLP GenAI", bad_words, mandatory_words) is False
    assert is_title_relevant("SRE / Devops / Automation / Production Support", bad_words, mandatory_words) is False
    assert is_title_relevant("Walk-in || Data Engineer", bad_words + ["Walk-in"], mandatory_words) is False

    # Should be rejected by mandatory whitelist (irrelevant roles)
    assert is_title_relevant("Virtual Business-RM", bad_words, mandatory_words) is False
    assert is_title_relevant("Senior Resource", bad_words, mandatory_words) is False
    assert is_title_relevant("Senior Software Engineer(Odoo, Python)", bad_words, mandatory_words) is False
    assert is_title_relevant("Tech S And T Product Engineer", bad_words, mandatory_words) is False

    # Should be accepted
    assert is_title_relevant("Data Engineer", bad_words, mandatory_words) is True
    assert is_title_relevant("AWS Data Engineer", bad_words, mandatory_words) is True
    assert is_title_relevant("PySpark / Spark Developer", bad_words, mandatory_words) is True
    assert is_title_relevant("Senior ETL Developer - Databricks", bad_words, mandatory_words) is True
    assert is_title_relevant("Big Data Engineer", bad_words, mandatory_words) is True
    assert is_title_relevant("Sr Engineer-Data Engg", bad_words, mandatory_words) is True
    assert is_title_relevant("Data Developer", bad_words, mandatory_words) is True
    assert is_title_relevant("Azure Data Eng Consultant", bad_words, mandatory_words) is True


def test_is_hard_quota_limit():
    assert is_hard_quota_limit("Daily application limit reached for your account") is True
    assert is_hard_quota_limit("You have reached your daily limit") is True
    assert is_hard_quota_limit("Maximum applications limit exceeded") is True
    assert is_hard_quota_limit("quota reached") is True

    # Transient single-job errors should NOT be classified as hard daily quota limit
    assert is_hard_quota_limit("There was an error while processing your request, please try again later") is False
    assert is_hard_quota_limit("Something went wrong") is False
    assert is_hard_quota_limit("Unable to process your request") is False
    assert is_hard_quota_limit("") is False


def test_parse_experience_range():
    assert parse_experience_range("3-5 Yrs") == (3, 5)
    assert parse_experience_range("2 - 6 years") == (2, 6)
    assert parse_experience_range("3 to 7 Yrs") == (3, 7)
    assert parse_experience_range("5+ Yrs") == (5, 10)
    assert parse_experience_range("3 Yrs") == (3, 3)
    assert parse_experience_range("0 - 1 Yrs") == (0, 1)
    assert parse_experience_range("Not Disclosed") == (None, None)
    assert parse_experience_range("") == (None, None)


def test_is_experience_suitable():
    candidate_exp = 3
    min_allowed = 1
    max_allowed = 5
    max_stretch = 1

    # Suitable roles
    ok, _ = is_experience_suitable("3-5 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("2-4 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("1-3 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("3-8 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("4-6 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True  # 4 is within stretch (3 + 1)

    # Unsuitable roles (too high experience)
    ok, reason = is_experience_suitable("5-10 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is False
    assert "min 5" in reason

    ok, reason = is_experience_suitable("8-13 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is False

    ok, reason = is_experience_suitable("6+ Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is False

    # Unsuitable roles (too low experience / fresher)
    ok, reason = is_experience_suitable("0-0 Yrs", candidate_exp, min_allowed=2, max_allowed=5, max_stretch=1)
    assert ok is False


def test_resolve_text_questions():
    personals = {
        "current_ctc_lpa": 20,
        "expected_ctc_lpa": 24,
        "notice_period_days": 30,
        "total_experience_years": 3.5,
        "current_company": "Acme Tech Limited",
        "worked_companies": ["Acme Tech Limited", "Beta Corp", "Zalon Tech"],
        "current_city": "Gurugram",
        "class_10_year": "2016",
        "class_12_year": "2018",
        "graduation_year": "2023",
        "graduation_years": "2019 - 2023",
        "preferred_interview_time": "1:30 PM",
        "phone": "9876543210",
        "email": "candidate@example.com",
        "pan_card_number": "ABCDE1234F",
        "dob": "01/01/1998",
        "linkedin_url": "https://www.linkedin.com/in/test-candidate",
        "portfolio_url": "https://test-candidate.example.com",
    }
    skills_exp = {
        "python": 3,
        "sql": 3,
        "aws": 3,
        "spark": 3,
        "pyspark": 3,
        "gcp": 2,
        "dbt": 2,
    }

    # CTC
    assert resolve_text_question("Please share your current CTC in LPA", personals, skills_exp) == "20"
    assert resolve_text_question("What is your expected CTC (annual)", personals, skills_exp) == "24"
    assert resolve_text_question("Please mention your Current CTC & Expected CTC.", personals, skills_exp) == "20 LPA / 24 LPA"

    # Notice Period
    assert resolve_text_question("How many days is your notice period?", personals, skills_exp) == "30"

    # Experience
    assert resolve_text_question("How many years of experience in PySpark?", personals, skills_exp) == "3"
    assert resolve_text_question("Total years of experience in data engineering", personals, skills_exp) == "3.5"

    # Timeslot & Interview availability
    assert resolve_text_question("24th March (Tuesday).Mention Time from 10 am to 4pm...", personals, skills_exp) == "1:30 PM"
    assert resolve_text_question("What is your preferred timeslot for interview?", personals, skills_exp) == "1:30 PM"
    assert resolve_text_question("Are your available upcoming Saturday for first round", personals, skills_exp) == "Yes"
    assert resolve_text_question("Surely will u attend virtual interview on 24th March?", personals, skills_exp) == "Yes"

    # Education completion years (crucial: must not match skill experience numbers like 2)
    assert resolve_text_question("10th or diploma Which year completed? No Data Analytics...", personals, skills_exp) == "2016"
    assert resolve_text_question("12th or If done only Diploma please mention...", personals, skills_exp) == "2018"
    assert resolve_text_question("Ug or Bachelor or Graduation , If you done PG please mention graduation year", personals, skills_exp) == "2023"
    assert resolve_text_question("College duration (from - to years)", personals, skills_exp) == "2019 - 2023"

    # Personal details
    assert resolve_text_question("What is your current company name?", personals, skills_exp) == "Acme Tech Limited"
    assert resolve_text_question("What is your current city / location?", personals, skills_exp) == "Gurugram"
    assert resolve_text_question("Highest qualification / degree", personals, skills_exp) == "B.Tech"

    # PAN Card / Government ID
    assert resolve_text_question("What is your PAN Card Number?", personals, skills_exp) == "ABCDE1234F"
    assert resolve_text_question("Please enter PAN number", personals, skills_exp) == "ABCDE1234F"

    # Ex-Employee & Prior Company Questions
    assert resolve_text_question("Are you ex-infosys employee ?if yes mention your id", personals, skills_exp) == "No"
    assert resolve_text_question("Have you worked in / applied to Deloitte earlier?...", personals, skills_exp) == "No"
    assert resolve_text_question("Have you worked for deloitte before", personals, skills_exp) == "No"
    assert resolve_text_question("Have you applied to Deloitte earlier?", personals, skills_exp) == "No"

    # Skill Affirmative & Quantitative Questions (DBT)
    assert resolve_text_question("Do you have experince with DBT", personals, skills_exp) == "Yes"
    assert resolve_text_question("Do you have experience with DBT?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Have you worked with DBT?", personals, skills_exp) == "Yes"
    assert resolve_text_question("How many years of experience do you have with DBT?", personals, skills_exp) == "2"

    # Affirmative
    assert resolve_text_question("Are you comfortable working in Gurugram?", personals, skills_exp) == "Yes"

    # Quantitative questions with "do you have" must return experience years, NEVER "Yes"!
    assert resolve_text_question("How many years of hands-on experience do you have in Snowflake?", personals, skills_exp) == "3.5"
    assert resolve_text_question("How many years of hands-on experience do you have in Healthcare?", personals, skills_exp) == "3.5"
    assert resolve_text_question("How many years of eperience do you have in Real world projects?", personals, skills_exp) == "3.5"

    # Rating / Proficiency questions
    assert resolve_text_question("How strong is your Python experience?", personals, skills_exp) == "Advanced (3+ years)"
    assert resolve_text_question("Rate your Python experience (0-99)", personals, skills_exp, whole_number=True) == "8"

    # DOB & Timing & LWD
    assert resolve_text_question("What is your DOB?", personals, skills_exp) == "01/01/1998"
    assert resolve_text_question("Date of Birth...", personals, skills_exp) == "01/01/1998"
    assert resolve_text_question("Available timing...", personals, skills_exp) == "1:30 PM"
    assert resolve_text_question("what is Your LWD?...", personals, skills_exp) == "30 Days"

    # Fixed Annual CTC
    assert resolve_text_question("Current/Last Drawn Fixed (Annual)...", personals, skills_exp) == "20"

    # Documents (PF & Form 16)
    assert resolve_text_question("Do have PF & Form 16?(if Yes Please share the result)", personals, skills_exp) == "Yes"

    # Gaps & Educational percentage
    assert resolve_text_question("Do you have any gaps in education/career? If having please mention", personals, skills_exp) == "No"
    assert resolve_text_question("Whether your educational % is above 50 in the 10th...", personals, skills_exp) == "Yes"

    # Prior company affiliation: only candidate's worked companies return Yes, others return No/NA
    assert resolve_text_question("Have you worked with cognizant before?", personals, skills_exp) == "No"
    assert resolve_text_question("Are you an ex-Infosys employee? If Yes: Please provide your Infosys Employee ID, If No: Mention NA", personals, skills_exp) == "NA"
    assert resolve_text_question("Have you worked for TCS earlier?", personals, skills_exp) == "No"
    assert resolve_text_question("Have you worked with Acme Tech Limited before?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Have you worked with Zalon Tech earlier?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Have you ever served in the military?", personals, skills_exp) == "No"
    assert resolve_text_question("Have you been employed by Happiest Minds before?", personals, skills_exp) == "No"

    # Payroll questions must return current company, NEVER 'No'
    assert resolve_text_question("Which is your Payroll Company?", personals, skills_exp) == "Acme Tech Limited"
    assert resolve_text_question("Current Payroll Organization", personals, skills_exp) == "Acme Tech Limited"

    # On-site / Virtual interview questions
    assert resolve_text_question("Are you available for a face-to-face interview in Hyderabad on Saturday 31 Oct?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Are you available for on-site interview?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Preferred mode of interview: On-site or Virtual?", personals, skills_exp) == "Virtual"

    # Education composite Year + Percentage questions
    assert resolve_text_question('10th - SSLC (Year of Passing, Percentage/CGPA)" For Example: 10th - 2004 to 2005, 75%', personals, skills_exp) == "2016, 75%"
    assert resolve_text_question('12th - HSC or Diploma? (Year of Passing, Percentage/CGPA)"', personals, skills_exp) == "2018, 75%"
    assert resolve_text_question('Graduation (Year of Passing, Percentage/CGPA)"', personals, skills_exp) == "2023, 75%"

    # Links & Offers
    assert resolve_text_question("LinkedIn Profile", personals, skills_exp) == "https://www.linkedin.com/in/test-candidate"
    assert resolve_text_question("Website", personals, skills_exp) == "https://test-candidate.example.com"
    assert resolve_text_question("Are you holding any Offer? If Yes, Please mention the Offered CTC", personals, skills_exp) == "No"
    assert resolve_text_question("Have applied jobs direct or any other vendors for Tata Elxsi: - Yes/No", personals, skills_exp) == "No"


def test_resolve_chip_choices():
    class DummyChip:
        def __init__(self, text):
            self.text = text

        def get_attribute(self, name):
            return self.text

    personals = {
        "total_experience_years": 3.5,
        "current_company": "Acme Tech Limited",
        "worked_companies": ["Acme Tech Limited"],
        "class_10_year": "2016",
        "class_12_year": "2018",
        "graduation_year": "2023",
        "preferred_interview_time": "1:30 PM",
    }

    # TCS Virtual Interview Radio Button Widget
    tcs_chips = [
        DummyChip("No - Not sure"),
        DummyChip("Yes will attend the virtual interview on 24th March (Tuesday)")
    ]
    chosen_tcs = resolve_chip_choice(
        "Surely will u attend virtual interview on 24th March (Tuesday)",
        tcs_chips,
        personals
    )
    assert chosen_tcs is not None
    assert chosen_tcs.text == "Yes will attend the virtual interview on 24th March (Tuesday)"

    # Notice period chips vs interview availability distinction
    chosen_avail = resolve_chip_choice(
        "Are you available upcoming Saturday for first round?",
        tcs_chips,
        personals
    )
    assert chosen_avail.text == "Yes will attend the virtual interview on 24th March (Tuesday)"

    # Notice period chips
    notice_chips = [DummyChip("3 Months"), DummyChip("2 Months"), DummyChip("1 Month"), DummyChip("Serving Notice")]
    chosen = resolve_chip_choice("what is your notice period?", notice_chips, personals)
    assert chosen.text == "1 Month"

    # Work preference / commute
    location_chips = [DummyChip("No"), DummyChip("Yes")]
    chosen_loc = resolve_chip_choice("Are you comfortable working from office in Gurugram?", location_chips, personals)
    assert chosen_loc.text == "Yes"

    # Education chips
    grad_chips = [DummyChip("2021"), DummyChip("2022"), DummyChip("2023"), DummyChip("2024")]
    chosen_grad = resolve_chip_choice("Which year did you complete your graduation / UG?", grad_chips, personals)
    assert chosen_grad.text == "2023"

    # CRITICAL: Empty chips must be completely ignored and never selected!
    chips_with_empty = [DummyChip(""), DummyChip("   "), DummyChip("Yes"), DummyChip("No")]
    chosen_non_empty = resolve_chip_choice("Are you willing to relocate?", chips_with_empty, personals)
    assert chosen_non_empty.text == "Yes"

    # All empty chips should return None
    all_empty = [DummyChip(""), DummyChip("   ")]
    assert resolve_chip_choice("Any question?", all_empty, personals) is None

    # CRITICAL: Skip options must be filtered out and never selected
    chips_with_skip = [DummyChip("Skip this question"), DummyChip("3-5 years"), DummyChip("<4 years")]
    chosen_skip = resolve_chip_choice("How many years of experience do you have in Snowflake?", chips_with_skip, personals)
    assert chosen_skip is not None
    assert chosen_skip.text == "3-5 years"

    # If only skip option is present, resolve_chip_choice must return None so text input can be filled
    only_skip = [DummyChip("Skip this question"), DummyChip("Skip")]
    assert resolve_chip_choice("Describe your past projects", only_skip, personals) is None

    # Prior company chip choices: Yes ONLY for worked companies, No for others
    yn_chips = [DummyChip("No"), DummyChip("Yes")]
    chosen_cog = resolve_chip_choice("Have you worked with cognizant before?", yn_chips, personals)
    assert chosen_cog is not None
    assert chosen_cog.text == "No"
    chosen_wipro = resolve_chip_choice("Are you Wipro Ex Employee?", yn_chips, personals)
    assert chosen_wipro is not None
    assert chosen_wipro.text == "No"
    chosen_lt = resolve_chip_choice("Have you worked with Acme Tech Limited before?", yn_chips, personals)
    assert chosen_lt is not None
    assert chosen_lt.text == "Yes"
    # Military service chip choice: Must select "Never served"
    mil_chips = [DummyChip("Currently serving"), DummyChip("Previously served"), DummyChip("Never served")]
    chosen_mil = resolve_chip_choice("Have you ever served in the military?", mil_chips, personals)
    assert chosen_mil is not None
    assert chosen_mil.text == "Never served"

    # Interview mode chips: Prefers Virtual
    mode_chips = [DummyChip("On-site"), DummyChip("Virtual")]
    chosen_mode = resolve_chip_choice("Preferred mode of interview: Virtual or On-site", mode_chips, personals)
    assert chosen_mode is not None
    assert chosen_mode.text == "Virtual"

    # Proficiency & Rating Chips: Candidate must NEVER self-downgrade to Beginner for core stack
    rating_chips = [DummyChip("Beginner"), DummyChip("Intermediate"), DummyChip("Expert")]
    chosen_pyspark = resolve_chip_choice("How would you rate yourself in pyspark?", rating_chips, personals)
    assert chosen_pyspark is not None
    assert chosen_pyspark.text == "Expert"

    # Rating with Basic / Intermediate / Advanced
    advanced_chips = [DummyChip("Basic"), DummyChip("Intermediate"), DummyChip("Advanced")]
    chosen_sql = resolve_chip_choice("Rate your skill in SQL", advanced_chips, personals)
    assert chosen_sql is not None
    assert chosen_sql.text == "Advanced"

    # Numeric rating chips (1 to 5 scale)
    num_chips = [DummyChip("1"), DummyChip("2"), DummyChip("3"), DummyChip("4"), DummyChip("5")]
    chosen_num = resolve_chip_choice("Rate yourself on Python on scale 1-5", num_chips, personals)
    assert chosen_num is not None
    assert chosen_num.text == "5"

    # English communication level
    comm_chips = [DummyChip("Average"), DummyChip("Excellent")]
    chosen_comm = resolve_chip_choice("English communication level (Average/Excellent)", comm_chips, personals)
    assert chosen_comm is not None
    assert chosen_comm.text == "Excellent"

    # Foreign skill: Cobol (candidate does not possess) -> should pick Beginner
    chosen_foreign = resolve_chip_choice("How would you rate your knowledge in COBOL?", rating_chips, personals)
    assert chosen_foreign is not None
    assert chosen_foreign.text == "Beginner"


def test_find_naukri_apply_button_excludes_save():
    class DummyButton:
        def __init__(self, text, cls="", btn_id=""):
            self.text = text
            self.cls = cls
            self.btn_id = btn_id

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            if name == "class":
                return self.cls
            if name == "id":
                return self.btn_id
            return None

    class DummyDriver:
        def __init__(self, buttons):
            self.buttons = buttons

        def find_element(self, by, val):
            raise Exception("No ID")

        def find_elements(self, by, val):
            return self.buttons

    # Scenario: Container has both Save and Apply buttons
    save_btn = DummyButton(text="Save", cls="styles_save-job-button")
    apply_btn = DummyButton(text="Apply", cls="styles_apply-button")

    driver = DummyDriver([save_btn, apply_btn])
    result = find_naukri_apply_button(driver)

    assert result is not None
    assert result.text == "Apply"


def test_is_location_match():
    targets = ["Gurgaon", "Noida", "Delhi / NCR"]

    # Matching locations
    assert is_location_match("Gurugram", targets) is True
    assert is_location_match("Gurgaon, Haryana", targets) is True
    assert is_location_match("Noida, Uttar Pradesh", targets) is True
    assert is_location_match("Delhi / NCR", targets) is True
    assert is_location_match("Hybrid - Gurugram, Noida", targets) is True
    assert is_location_match("Remote", targets) is True
    assert is_location_match("Work from home", targets) is True

    # Non-matching locations for Delhi NCR
    assert is_location_match("Pune", targets) is False
    assert is_location_match("Bengaluru / Bangalore", targets) is False
    assert is_location_match("Hyderabad", targets) is False
    assert is_location_match("Mumbai", targets) is False

    # Secondary Tech Hub targets
    fallback_targets = ["Bengaluru", "Hyderabad", "Pune", "Mumbai"]
    assert is_location_match("Bengaluru", fallback_targets) is True
    assert is_location_match("Bangalore", fallback_targets) is True
    assert is_location_match("Hyderabad, Telangana", fallback_targets) is True
    assert is_location_match("Secunderabad", fallback_targets) is True
    assert is_location_match("Pune, Maharashtra", fallback_targets) is True
    assert is_location_match("Navi Mumbai", fallback_targets) is True
    assert is_location_match("Thane", fallback_targets) is True
    assert is_location_match("Remote", fallback_targets) is True
    assert is_location_match("Noida", fallback_targets) is False

    # Pan-India targets
    assert is_location_match("Kolkata", ["All India"]) is True
    assert is_location_match("Ahmedabad", ["Pan India"]) is True


def test_handle_drawer_resume_prompt():
    from chatbot_handler import handle_drawer_resume_prompt

    class DummyElem:
        def __init__(self, text=""):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def click(self):
            self.clicked = True

    class DummyDrawer:
        def __init__(self, prompt_text="Upload Resume\nI'll do it later", later_text="I'll do it later"):
            self.prompt_elem = DummyElem(prompt_text)
            self.later_elem = DummyElem(later_text)

        def find_elements(self, by, val):
            if "later" in val:
                return [self.later_elem]
            if "upload resume" in val:
                return [self.prompt_elem]
            return []

    class DummyDriver:
        def __init__(self):
            self.script_clicked = []

        def find_elements(self, by, val):
            return []

        def execute_script(self, script, elem):
            self.script_clicked.append(elem)

    drawer = DummyDrawer()
    driver = DummyDriver()
    config = {"personals": {"default_resume_path": ""}}

    handled = handle_drawer_resume_prompt(driver, drawer, config)
    assert handled is True
    assert drawer.later_elem in driver.script_clicked


def test_check_apply_success_redirect_and_elements():
    class DummyElem:
        def __init__(self, text="", cls=""):
            self.text = text
            self.cls = cls

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            if name == "class":
                return self.cls
            return ""

    class DummyDriver:
        def __init__(self, url="https://www.naukri.com/job-listings", elements=None, page_source=""):
            self.current_url = url
            self.elements = elements or []
            self.page_source = page_source

        def find_elements(self, by, val):
            return self.elements

    # Scenario 1: URL redirected to myapply/saveApply
    driver_url = DummyDriver(url="https://www.naukri.com/myapply/saveApply?multiApplyResp=%7B%22123%22%3A200%7D")
    assert check_apply_success(driver_url) is True

    # Scenario 2: Span with already-applied class and Applied text
    span_applied = DummyElem(text="Applied", cls="styles_already-applied__4KDhw already-applied")
    driver_span = DummyDriver(elements=[span_applied])
    assert check_apply_success(driver_span) is True

    # Scenario 3: Div with applied-job-content
    div_applied = DummyElem(text='Applied to "Data Engineer"', cls="applied-job-content")
    driver_div = DummyDriver(elements=[div_applied])
    assert check_apply_success(driver_div) is True

    # Scenario 4: Neo agent URL must never return True globally even if page_source or elements have 'applied to'
    driver_neo = DummyDriver(url="https://www.naukri.com/job-apply-agent", elements=[div_applied], page_source="Applied to Data Engineer. Application sent today.")
    assert check_apply_success(driver_neo) is False


def test_check_drawer_completed():
    from chatbot_handler import check_drawer_completed

    class DummyDrawerMsg:
        def __init__(self, text=""):
            self.text = text

    class DummyDrawer:
        def __init__(self, msgs=None):
            self.msgs = [DummyDrawerMsg(t) for t in (msgs or [])]

        def find_elements(self, by, val):
            if "botMsg" in val or "msg-text" in val:
                return self.msgs
            return []

    # Greeting message should not mark completed
    greeting_drawer = DummyDrawer(["Hi Candidate, thank you for showing interest. Kindly answer all the recruiter's questions"])
    assert check_drawer_completed(greeting_drawer) is False

    # Completion message inside drawer should return True
    completed_drawer = DummyDrawer([
        "Hi Candidate, thank you for showing interest.",
        "Thank you for your responses! Your application has been submitted to Capgemini.",
    ])
    assert check_drawer_completed(completed_drawer) is True


def test_get_valid_chips_radios():
    from chatbot_handler import get_valid_chips

    class DummyChipElem:
        def __init__(self, text="", cls="", child_radios=0):
            self.text = text
            self.cls = cls
            self.child_radios = child_radios

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            if name == "class":
                return self.cls
            if name == "innerText":
                return self.text
            return ""

        def find_elements(self, by, val):
            if "botMsg" in val:
                return []
            if "input[@type='radio']" in val:
                return [1] * self.child_radios
            return []

    class DummyDrawer:
        def __init__(self, chips):
            self.chips = chips

        def find_elements(self, by, val):
            return self.chips

    # Container that wraps multiple radios (should be excluded)
    wrapper = DummyChipElem(
        text="No - Not sure Yes will attend",
        cls="singleselect-radiobutton-container",
        child_radios=2
    )
    # Individual options (should be included)
    radio_no = DummyChipElem(text="No - Not sure", cls="ssrc__label", child_radios=0)
    radio_yes = DummyChipElem(
        text="Yes will attend the virtual interview on 24th March (Tuesday)",
        cls="ssrc__label",
        child_radios=0
    )

    # Skip options (should be excluded)
    chip_skip1 = DummyChipElem(text="Skip this question", cls="chip", child_radios=0)
    chip_skip2 = DummyChipElem(text="Skip", cls="chip", child_radios=0)

    drawer = DummyDrawer([wrapper, radio_no, radio_yes, chip_skip1, chip_skip2])
    valid = get_valid_chips(drawer)

    assert len(valid) == 2
    assert valid[0].text == "No - Not sure"
    assert valid[1].text == "Yes will attend the virtual interview on 24th March (Tuesday)"


def test_check_apply_error():
    from chatbot_handler import check_apply_error

    class DummyElem:
        def __init__(self, text=""):
            self.text = text

        def is_displayed(self):
            return True

    class DummyDriverWithError:
        def __init__(self, err_text="", page_source=""):
            self._err_text = err_text
            self.page_source = page_source

        def find_elements(self, by, val):
            if self._err_text:
                return [DummyElem(self._err_text)]
            return []

    # Scenario 1: Visible error element with Naukri rate limit text
    d1 = DummyDriverWithError(err_text="There was an error while processing your request, please try again later")
    has_err, msg = check_apply_error(d1)
    assert has_err is True
    assert "error while processing your request" in msg

    # Scenario 2: Page source contains daily limit phrase
    d2 = DummyDriverWithError(page_source="<div>Daily application limit reached for your account.</div>")
    has_err, msg = check_apply_error(d2)
    assert has_err is True
    assert "Daily application limit" in msg

    # Scenario 3: Clean page with no errors
    d3 = DummyDriverWithError(page_source="<div>Application submitted successfully</div>")
    has_err, msg = check_apply_error(d3)
    assert has_err is False


def test_handle_drawer_checkboxes():
    from chatbot_handler import handle_drawer_checkboxes

    class DummyCheckbox:
        def __init__(self, selected=False):
            self._selected = selected
            self.clicked = False

        def is_displayed(self):
            return True

        def is_selected(self):
            return self._selected

        def find_elements(self, by, val):
            return []

        def get_attribute(self, name):
            if name == "type":
                return "checkbox"
            return ""

    class DummyButton:
        def __init__(self, text="Save"):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            return ""

        def click(self):
            self.clicked = True

    class DummyDrawerWithCheckboxes:
        def __init__(self, checkboxes, send_btn=None):
            self.checkboxes = checkboxes
            self.send_btn = send_btn

        def find_elements(self, by, val):
            if "checkbox" in val and "input" in val:
                return self.checkboxes
            if "send" in val or "button" in val:
                return [self.send_btn] if self.send_btn else []
            return []

    class DummyDriver:
        def execute_script(self, script, *args):
            if "click" in script and args:
                args[0].clicked = True

        def find_elements(self, by, xpath):
            return []

    cb1 = DummyCheckbox(selected=False)
    cb2 = DummyCheckbox(selected=False)
    save_btn = DummyButton(text="Save")
    drawer = DummyDrawerWithCheckboxes([cb1, cb2], send_btn=save_btn)
    driver = DummyDriver()

    result = handle_drawer_checkboxes(driver, drawer, "Pick available location with multiple locations", {})
    assert result is True
    assert cb1.clicked is True
    assert cb2.clicked is True
    assert save_btn.clicked is True


def test_engage_header_notifications():
    from profile_booster import engage_header_notifications

    class DummyNotifElem:
        def __init__(self, text="Application viewed", is_unread=True):
            self.text = text
            self.is_unread = is_unread
            self.classes = "nI-gNb-ncr__menu-item nI-gNb-ncr__menu-item-unread" if is_unread else "nI-gNb-ncr__menu-item"

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            if name == "class":
                return self.classes
            return ""

        def find_elements(self, by, val):
            return []

    class DummyUl:
        def __init__(self, items):
            self.items = items

        def is_displayed(self):
            return True

        def find_elements(self, by, val):
            if "./li" in val or "li" in val:
                return self.items
            return []

    class DummyDriver:
        def __init__(self):
            self.current_url = "https://www.naukri.com/mnjuser/homepage"
            self.visited_urls = []
            self.script_calls = []
            self.items = [
                DummyNotifElem("Your resume was viewed by Accenture", is_unread=True),
                DummyNotifElem("Your application was shortlisted by Microsoft", is_unread=False),
            ]

        def get(self, url):
            self.visited_urls.append(url)
            self.current_url = url

        def find_elements(self, by, val):
            if "icon-wrapper" in val or "Notifications" in val or "div[4]/button" in val:
                return [DummyNotifElem("BellButton")]
            if "naukri-drawer" in val or "div[4]/div" in val or "notif" in val:
                return [DummyUl(self.items)]
            if "close" in val or "cross" in val:
                return [DummyNotifElem("CloseBtn")]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = DummyDriver()
    count = engage_header_notifications(driver, max_taps=2)
    assert count == 2
    assert any("mouseover" in call for call in driver.script_calls)
    assert any("scrollIntoView" in call for call in driver.script_calls)
    assert any("click" in call for call in driver.script_calls)


def test_open_recruiter_menu_and_click_link():
    from profile_booster import open_recruiter_menu_and_click_link

    class DummyElem:
        def __init__(self, text=""):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def find_elements(self, by, val):
            if "badge" in val:
                return [DummyElem("2")]
            return []

    class DummyDriver:
        def __init__(self, has_button=True):
            self.has_button = has_button
            self.visited_urls = []
            self.script_calls = []

        def get(self, url):
            self.visited_urls.append(url)

        def find_elements(self, by, val):
            if self.has_button and ("div[5]/button" in val or "drawer__icon" in val):
                return [DummyElem("MenuBtn")]
            if self.has_button and ("div[1]/a" in val or "performance" in val):
                return [DummyElem("Link21")]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    # When menu button and link are present in header
    driver_with_drawer = DummyDriver(has_button=True)
    clicked = open_recruiter_menu_and_click_link(
        driver_with_drawer,
        link_xpath="/html/body/div[3]/div[2]/div[5]/div/div[2]/div/div[3]/div[2]/div[1]/a",
        fallback_url="https://www.naukri.com/mnjuser/performance",
        link_label="Search Appearances (2.1)"
    )
    assert clicked is True
    assert len(driver_with_drawer.script_calls) == 2  # Clicked button 2, then link 2.1

    # When menu button is absent, gracefully falls back to direct URL
    driver_fallback = DummyDriver(has_button=False)
    clicked_fallback = open_recruiter_menu_and_click_link(
        driver_fallback,
        link_xpath="/html/body/div[3]/div[2]/div[5]/div/div[2]/div/div[3]/div[2]/div[1]/a",
        fallback_url="https://www.naukri.com/mnjuser/performance",
        link_label="Search Appearances (2.1)"
    )
    assert clicked_fallback is False
    assert "https://www.naukri.com/mnjuser/performance" in driver_fallback.visited_urls


def test_engage_performance_and_search_appearances():
    from profile_booster import engage_performance_and_search_appearances

    class DummyElem:
        def __init__(self, text=""):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            return ""

        def find_elements(self, by, val):
            return []

    class DummyDriver:
        def __init__(self):
            self.current_url = "https://www.naukri.com/mnjuser/homepage"
            self.visited_urls = []
            self.script_calls = []

        def get(self, url):
            self.visited_urls.append(url)
            self.current_url = url

        def find_elements(self, by, val):
            if "DownArrow" in val:
                return [DummyElem("Dropdown")]
            if "summary-card" in val or "search-appearances-card" in val:
                return [DummyElem("77 Search appearances | Top keywords: Python, Data Engineer")]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = DummyDriver()
    stats = engage_performance_and_search_appearances(driver)
    assert "https://www.naukri.com/mnjuser/performance" in driver.visited_urls
    assert "77 Search appearances" in stats.get("summary", "")


def test_engage_recruiter_actions():
    from profile_booster import engage_recruiter_actions

    class DummyElem:
        def __init__(self, text="Load more"):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            return "load-more-button"

        def find_elements(self, by, val):
            return []

    class DummyDriver:
        def __init__(self):
            self.current_url = "https://www.naukri.com/mnjuser/homepage"
            self.visited_urls = []
            self.script_calls = []

        def get(self, url):
            self.visited_urls.append(url)
            self.current_url = url

        def find_elements(self, by, val):
            if "load-more-button" in val or "LOAD MORE" in val:
                return [DummyElem()]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = DummyDriver()
    engage_recruiter_actions(driver)
    assert "https://www.naukri.com/mnjuser/performance#recruiterActions" in driver.visited_urls


def test_share_interest_early_access_roles():
    from profile_booster import share_interest_early_access_roles

    class DummyCard:
        def __init__(self, text="Data Engineer at Microsoft"):
            self.text = text

    class DummyButton:
        def __init__(self, text="Share Interest"):
            self.text = text

        def is_displayed(self):
            return True

        def find_element(self, by, val):
            return DummyCard("Data Engineer | Microsoft")

    class DummyDriver:
        def __init__(self):
            self.visited_urls = []
            self.script_calls = []
            self.call_count = 0

        def get(self, url):
            self.visited_urls.append(url)

        def find_elements(self, by, val):
            self.call_count += 1
            if "SHARE INTEREST" in val or "recommended" in val or "ear-jobs" in val or "section" in val:
                if self.call_count <= 4:
                    return [DummyButton("Share Interest")]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = DummyDriver()
    shared = share_interest_early_access_roles(driver, max_shares=2)
    assert "https://www.naukri.com/mnjuser/recommended-earjobs" in driver.visited_urls
    assert shared == 2


def test_sanitize_whole_number():
    assert sanitize_whole_number("3.5") == "3"
    assert sanitize_whole_number(3.5) == "3"
    assert sanitize_whole_number("30 Days") == "30"
    assert sanitize_whole_number("1 Month") == "1"
    assert sanitize_whole_number("13 LPA") == "13"
    assert sanitize_whole_number("0") == "0"
    assert sanitize_whole_number("99") == "99"
    assert sanitize_whole_number("150") == "99"
    assert sanitize_whole_number("-5") == "0"
    assert sanitize_whole_number("") == "3"
    assert sanitize_whole_number(None) == "3"


def test_is_whole_number_required():
    class DummyElem:
        def __init__(self, elem_type="text", step=None, placeholder="", name="", class_name=""):
            self.elem_type = elem_type
            self.step = step
            self.placeholder = placeholder
            self.name = name
            self.class_name = class_name

        def get_attribute(self, name):
            if name == "type":
                return self.elem_type
            if name == "step":
                return self.step
            if name == "placeholder":
                return self.placeholder
            if name == "name":
                return self.name
            if name == "class":
                return self.class_name
            return ""

    num_inp = DummyElem(elem_type="number")
    assert is_whole_number_required(input_elem=num_inp) is True

    step_inp = DummyElem(elem_type="text", step="1")
    assert is_whole_number_required(input_elem=step_inp) is True

    text_inp = DummyElem(elem_type="text", placeholder="Enter whole number between 0 and 99")
    assert is_whole_number_required(input_elem=text_inp) is True

    # Question text checking
    assert is_whole_number_required(question="Enter a whole number between 0 and 99") is True
    assert is_whole_number_required(question="Total years of experience in Python (0-99)") is True

    # Exclusions: DOB and date questions must NEVER be forced to whole numbers 0-99
    assert is_whole_number_required(question="Date of Birth") is False
    assert is_whole_number_required(question="Please select your date of birth") is False
    assert is_whole_number_required(question="What is your DOB?") is False
    assert is_whole_number_required(input_elem=DummyElem(elem_type="number", name="day", placeholder="DD")) is False
    assert is_whole_number_required(input_elem=DummyElem(elem_type="number", name="month", placeholder="MM")) is False
    assert is_whole_number_required(input_elem=DummyElem(elem_type="number", name="year", placeholder="YYYY")) is False
    assert is_whole_number_required(input_elem=DummyElem(elem_type="date")) is False


def test_parse_dob_string():
    res = parse_dob_string("15/08/1999")
    assert res["day"] == "15"
    assert res["month"] == "08"
    assert res["year"] == "1999"
    assert res["slash"] == "15/08/1999"
    assert res["iso"] == "1999-08-15"

    res_dash = parse_dob_string("15-08-1999")
    assert res_dash["day"] == "15"
    assert res_dash["month"] == "08"
    assert res_dash["year"] == "1999"

    res_iso = parse_dob_string("1999-08-15")
    assert res_iso["day"] == "15"
    assert res_iso["month"] == "08"
    assert res_iso["year"] == "1999"

    res_single = parse_dob_string("5/8/1999")
    assert res_single["day"] == "05"
    assert res_single["month"] == "08"
    assert res_single["year"] == "1999"


def test_handle_drawer_dob_picker():
    class MockElem:
        def __init__(self, tag="input", name="", class_name="", elem_type="number", placeholder=""):
            self.tag_name = tag
            self.name = name
            self.class_name = class_name
            self.elem_type = elem_type
            self.placeholder = placeholder
            self.value = ""
            self.keys_sent = []
            self.clicked = False

        def get_attribute(self, name):
            if name == "name":
                return self.name
            if name == "class":
                return self.class_name
            if name == "type":
                return self.elem_type
            if name == "placeholder":
                return self.placeholder
            if name == "value":
                return self.value
            return ""

        def is_displayed(self):
            return True

        def send_keys(self, *keys):
            self.keys_sent.extend(keys)

        def click(self):
            self.clicked = True

    class MockDrawer:
        def __init__(self, day_inp, month_inp, year_inp, send_btn):
            self.day_inp = day_inp
            self.month_inp = month_inp
            self.year_inp = year_inp
            self.send_btn = send_btn

        def find_elements(self, by, xpath):
            if "name='day'" in xpath:
                return [self.day_inp]
            if "name='month'" in xpath:
                return [self.month_inp]
            if "name='year'" in xpath:
                return [self.year_inp]
            if "save" in xpath.lower() or "button" in xpath.lower() or "send" in xpath.lower():
                return [self.send_btn]
            return []

    class MockDriver:
        def __init__(self):
            self.executed_scripts = []

        def execute_script(self, script, *args):
            self.executed_scripts.append(script)
            # Emulate JS setting values
            if "setAndDispatch" in script and len(args) >= 6:
                args[0].value = args[3]
                args[1].value = args[4]
                args[2].value = args[5]

    d_inp = MockElem(name="day", class_name="dob__input day", placeholder="DD")
    m_inp = MockElem(name="month", class_name="dob__input month", placeholder="MM")
    y_inp = MockElem(name="year", class_name="dob__input year", placeholder="YYYY")
    save_btn = MockElem(tag="button", class_name="send", placeholder="")
    save_btn.text = "Save"

    drawer = MockDrawer(d_inp, m_inp, y_inp, save_btn)
    driver = MockDriver()
    personals = {"dob": "15/08/1999"}

    success = handle_drawer_dob_picker(driver, drawer, personals, current_question="Date of Birth")
    assert success is True
    assert d_inp.value == "15"
    assert m_inp.value == "08"
    assert y_inp.value == "1999"


def test_resolve_text_question_whole_number_mode():
    personals = {
        "total_experience_years": 3.5,
        "current_ctc_lpa": 20,
        "expected_ctc_lpa": 24,
        "notice_period_days": 30,
    }
    skills_exp = {"python": 3, "spark": 3}

    # When whole_number is required or requested in prompt
    assert resolve_text_question("Total years of experience", personals, skills_exp, whole_number=True) == "3"
    assert resolve_text_question("Enter a whole number between 0 and 99 for experience", personals, skills_exp) == "3"
    assert resolve_text_question("Notice period in days (0-99)", personals, skills_exp) == "30"
    assert resolve_text_question("Current CTC (whole number between 0 and 99)", personals, skills_exp) == "20"


def test_fill_text_input_whole_number_autocorrect():
    class DummyInput:
        def __init__(self, elem_type="text"):
            self.elem_type = elem_type
            self.value = ""
            self.keys_sent = []

        def get_attribute(self, name):
            if name == "type":
                return self.elem_type
            if name == "contenteditable":
                return "false"
            if name == "value":
                return self.value
            return ""

        def click(self):
            pass

        def send_keys(self, *keys):
            for k in keys:
                self.keys_sent.append(str(k))
            self.value = "".join([k for k in self.keys_sent if len(k) == 1 or k.isdigit() or "." in k])

        def clear(self):
            self.value = ""

    class DummyError:
        def __init__(self, text):
            self.text = text

        def is_displayed(self):
            return True

    class DummyDrawerWithValidationError:
        def __init__(self, err_text=""):
            self.err_text = err_text

        def find_elements(self, by, val):
            if "err" in val or "error" in val:
                if self.err_text:
                    return [DummyError(self.err_text)]
            return []

    class DummyDriver:
        def execute_script(self, script, *args):
            pass

    # Scenario: Number input receives "3.5", should automatically sanitize to "3"
    driver = DummyDriver()
    drawer = DummyDrawerWithValidationError()
    input_elem = DummyInput(elem_type="number")

    success = fill_text_input(driver, drawer, input_elem, answer_text="3.5", question="Total experience")
    assert success is True
    assert "3" in input_elem.keys_sent


def test_record_screening_question(tmp_path):
    import json
    from chatbot_handler import record_screening_question

    test_file = str(tmp_path / "test_questions.json")

    record_screening_question(
        job_title="Snowflake Data Engineer",
        company="skills bridge",
        question="How many years of experience do you have in Snowflake?",
        field_type="text",
        answer="3.5",
        options=[],
        status="answered",
        filepath=test_file
    )

    record_screening_question(
        job_title="Snowflake Data Engineer",
        company="skills bridge",
        question="Do you have strong hands-on experience in KPI cataloging?",
        field_type="chip_choice",
        answer="Yes",
        options=["Yes", "No"],
        status="answered",
        filepath=test_file
    )

    with open(test_file, "r", encoding="utf-8") as f:
        records = json.load(f)

    assert len(records) == 2
    assert records[0]["job_title"] == "Snowflake Data Engineer"
    assert records[0]["answer"] == "3.5"
    assert records[1]["answer"] == "Yes"
    assert records[1]["options"] == ["Yes", "No"]


def test_get_question_for_chip():
    from chatbot_handler import get_question_for_chip

    class DummyElem:
        def __init__(self, text=""):
            self.text = text

        def get_attribute(self, name):
            return self.text

    class DummyContainer:
        def __init__(self, text=""):
            self.text = text

        def find_elements(self, by, val):
            return [DummyElem(text=self.text)]

    class DummyChipTarget:
        def __init__(self, container_text=""):
            self.container_text = container_text

        def find_elements(self, by, val):
            if "ancestor" in val:
                return [DummyContainer(self.container_text)]
            return []

    chip = DummyChipTarget("How many years of experience do you have in Data Quality?")
    q = get_question_for_chip(chip)
    assert q == "How many years of experience do you have in Data Quality?"


def test_format_and_log_run_summary(tmp_path):
    from job_applier import format_and_log_run_summary

    test_summary_file = str(tmp_path / "test_run_summary.md")
    jobs = [
        {
            "title": "Data Engineer",
            "company": "Siemens Healthcare",
            "location": "Bengaluru",
            "url": "https://www.naukri.com/job-listings-siemens-12345",
        },
        {
            "title": "GCP Data Engineer",
            "company": "Dentsu Webchutney",
            "location": "Pune, Mumbai, New Delhi",
            "url": "https://www.naukri.com/job-listings-dentsu-67890",
        },
    ]

    md_content = format_and_log_run_summary(jobs, summary_file=test_summary_file)

    assert "# 🚀 Naukri Auto Apply - Run Summary" in md_content
    assert "Total Applications in this Run**: `2`" in md_content
    assert "| 1 | Data Engineer | Siemens Healthcare | Bengaluru | [Open on Naukri](https://www.naukri.com/job-listings-siemens-12345) |" in md_content
    assert "| 2 | GCP Data Engineer | Dentsu Webchutney | Pune, Mumbai, New Delhi | [Open on Naukri](https://www.naukri.com/job-listings-dentsu-67890) |" in md_content

    # Verify file was written
    assert os.path.exists(test_summary_file)
    with open(test_summary_file, "r", encoding="utf-8") as f:
        file_text = f.read()
    assert file_text == md_content

    # Test empty list scenario
    empty_file = str(tmp_path / "empty_summary.md")
    empty_content = format_and_log_run_summary([], summary_file=empty_file)
    assert "Total Applications in this Run**: `0`" in empty_content
    assert "No jobs were applied to in this run" in empty_content


def test_hide_and_submit_recommendation_reason():
    from profile_booster import hide_and_submit_recommendation_reason

    class DummyElem:
        def __init__(self, text=""):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def find_elements(self, by, val):
            if "Tell Us Why" in val:
                return [DummyElem("Tell Us Why")]
            if "check-item" in val and "Experience" in val:
                return [DummyElem("Experience")]
            if "submit-feedback" in val or "Submit" in val:
                return [DummyElem("Submit")]
            return []

    class DummyCard:
        def __init__(self):
            self.text = "Data Engineer 8-15 Yrs"

        def find_elements(self, by, val):
            if "Hide" in val:
                return [DummyElem("Hide")]
            if "Tell Us Why" in val:
                return [DummyElem("Tell Us Why")]
            if "check-item" in val and "Experience" in val:
                return [DummyElem("Experience")]
            if "submit-feedback" in val or "Submit" in val:
                return [DummyElem("Submit")]
            return []

    class DummyDriver:
        def __init__(self):
            self.script_calls = []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = DummyDriver()
    card = DummyCard()
    success = hide_and_submit_recommendation_reason(driver, card, reason="Experience")
    assert success is True
    assert any("scrollIntoView" in call for call in driver.script_calls)
    assert any("click" in call for call in driver.script_calls)


def test_optimize_and_apply_recommended_jobs():
    from profile_booster import optimize_and_apply_recommended_jobs

    class DummyCardElem:
        def __init__(self, text=""):
            self.text = text

        def get_attribute(self, name):
            if name == "data-job-id":
                return "12345"
            return ""

        def find_elements(self, by, val):
            if "title" in val:
                return [DummyCardElem("Senior QA Automation Lead")]  # Bad title: fails is_title_relevant
            if "subTitle" in val or "company" in val:
                return [DummyCardElem("SomeCorp")]
            if "ellipsis" in val and "valignM" in val:
                return [DummyCardElem("3-5 Yrs"), DummyCardElem("Gurgaon")]
            if "Hide" in val:
                return [DummyCardElem("Hide")]
            if "Tell Us Why" in val:
                return [DummyCardElem("Tell Us Why")]
            if "check-item" in val and "Job role" in val:
                return [DummyCardElem("Job role")]
            if "submit-feedback" in val:
                return [DummyCardElem("Submit")]
            return []

    class DummyDriver:
        def __init__(self):
            self.visited_urls = []
            self.script_calls = []
            self.card = DummyCardElem()

        def get(self, url):
            self.visited_urls.append(url)

        def find_elements(self, by, val):
            if "tab-wrapper" in val or "tab-list-item" in val:
                return [DummyCardElem("Top Candidate")]
            if "jobTuple" in val:
                return [self.card]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    dummy_config = {
        "search": {
            "title_bad_words": ["QA", "Lead"],
            "title_mandatory_words": ["Engineer"],
            "min_experience": 1,
            "max_experience": 6,
            "max_experience_stretch": 1.5,
            "locations": ["Gurgaon"],
        },
        "personals": {
            "total_experience_years": 3.5,
        },
        "settings": {},
    }

    driver = DummyDriver()
    summary = optimize_and_apply_recommended_jobs(driver, dummy_config, max_cards_per_tab=1)
    assert "https://www.naukri.com/mnjuser/recommendedjobs" in driver.visited_urls
    assert summary["hidden"] >= 1
    assert summary["reasons"]["Job role"] >= 1


def test_recommended_jobs_safe_hiding_data_domain():
    from profile_booster import optimize_and_apply_recommended_jobs

    class DummyDataCardElem:
        def __init__(self, title="Databricks Architect + Genie", exp="10-15 Yrs", loc="Chennai"):
            self.title = title
            self.exp = exp
            self.loc = loc
            self.hidden_clicked = False
            self.text = title

        def get_attribute(self, name):
            if name == "data-job-id":
                return "test_data_job_5555"
            return ""

        def find_elements(self, by, val):
            if "title" in val:
                return [DummyDataCardElem(self.title)]
            if "subTitle" in val or "company" in val:
                return [DummyDataCardElem("SomeCorp")]
            if "ellipsis" in val and "valignM" in val:
                return [DummyDataCardElem(self.exp), DummyDataCardElem(self.loc)]
            if "Hide" in val:
                self.hidden_clicked = True
                return [DummyDataCardElem("Hide")]
            return []

    class DummyDriver:
        def __init__(self, card):
            self.visited_urls = []
            self.card = card

        def get(self, url):
            self.visited_urls.append(url)

        def find_elements(self, by, val):
            if "tab-wrapper" in val or "tab-list-item" in val or "chip" in val:
                return [DummyDataCardElem("Top Candidate")]
            if "jobTuple" in val:
                return [self.card]
            return []

        def execute_script(self, script, *args):
            pass

    dummy_config = {
        "search": {
            "title_bad_words": ["QA", "Lead", "Architect"],
            "title_mandatory_words": ["Data Engineer"],
            "min_experience": 1,
            "max_experience": 6,
            "max_experience_stretch": 1.5,
            "locations": ["Gurgaon"],
        },
        "personals": {
            "total_experience_years": 3.5,
        },
        "settings": {},
    }

    # Role is in Data domain ("Databricks Architect + Genie") with mismatched location and exp
    card = DummyDataCardElem(title="Databricks Architect + Genie", exp="10-15 Yrs", loc="Chennai")
    driver = DummyDriver(card)
    summary = optimize_and_apply_recommended_jobs(driver, dummy_config, max_cards_per_tab=1)
    # MUST NOT be hidden or receive negative feedback!
    assert summary["hidden"] == 0
    assert card.hidden_clicked is False


def test_handle_drawer_checkboxes_dbt_and_deloitte():
    class MockElement:
        def __init__(self, text="", tag="div", elem_type=None, elem_id=""):
            self.text = text
            self.tag_name = tag
            self._type = elem_type
            self._id = elem_id
            self.checked = False
            self.clicked = False

        def get_attribute(self, name):
            if name == "type":
                return self._type
            if name == "id":
                return self._id
            if name in ["innerText", "aria-label", "value"]:
                return self.text
            return None

        def is_displayed(self):
            return True

        def find_elements(self, by, xpath):
            return []

    class MockCheckbox(MockElement):
        def __init__(self, text, elem_id=""):
            super().__init__(text=text, tag="input", elem_type="checkbox", elem_id=elem_id)

    class MockDrawer:
        def __init__(self, checkboxes, send_btn=None):
            self.checkboxes = checkboxes
            self.send_btn = send_btn or MockElement(text="Save")

        def find_elements(self, by, xpath):
            if "input[@type='checkbox']" in xpath:
                return self.checkboxes
            return []

    class MockDriver:
        def __init__(self):
            self.executed_scripts = []

        def execute_script(self, script, *args):
            self.executed_scripts.append(script)
            if "arguments[0].checked = true" in script and args:
                args[0].checked = True
            elif "arguments[0].checked = false" in script and args:
                args[0].checked = False
            elif "arguments[0].click()" in script and args:
                args[0].clicked = True

        def find_elements(self, by, xpath):
            return []

    personals = {
        "target_locations": ["Gurugram", "Noida", "Delhi / NCR"],
        "current_company": "Acme Tech Limited",
        "worked_companies": ["Acme Tech Limited"],
    }

    # Test 1: DBT question with 3 checkboxes: "Yes", "No", "Skip this question"
    # Must check "Yes" ONLY and leave "Skip this question" and "No" UNCHECKED!
    cb_yes = MockCheckbox("Yes", "cb_yes")
    cb_no = MockCheckbox("No", "cb_no")
    cb_skip = MockCheckbox("Skip this question", "cb_skip")
    drawer = MockDrawer([cb_yes, cb_no, cb_skip])
    driver = MockDriver()

    res = handle_drawer_checkboxes(driver, drawer, "Have you worked in DBT (Data Build Tool)?", personals)
    assert res is True
    assert cb_yes.checked is True
    assert cb_no.checked is False
    assert cb_skip.checked is False

    # Test 2: Deloitte prior employment question with "Yes", "No", "Skip this question"
    # Must check "No" ONLY and leave "Yes" and "Skip this question" UNCHECKED!
    cb_yes2 = MockCheckbox("Yes", "cb_yes2")
    cb_no2 = MockCheckbox("No", "cb_no2")
    cb_skip2 = MockCheckbox("Skip this question", "cb_skip2")
    drawer2 = MockDrawer([cb_yes2, cb_no2, cb_skip2])
    driver2 = MockDriver()

    res2 = handle_drawer_checkboxes(driver2, drawer2, "Have you worked in / applied to Deloitte earlier?", personals)
    assert res2 is True
    assert cb_yes2.checked is False
    assert cb_no2.checked is True
    assert cb_skip2.checked is False

    # Test 3: Acme Tech Limited (worked company) -> Must check "Yes" ONLY!
    cb_yes3 = MockCheckbox("Yes", "cb_yes3")
    cb_no3 = MockCheckbox("No", "cb_no3")
    drawer3 = MockDrawer([cb_yes3, cb_no3])
    driver3 = MockDriver()
    res3 = handle_drawer_checkboxes(driver3, drawer3, "Have you worked with Acme Tech Limited before?", personals)
    assert res3 is True
    assert cb_yes3.checked is True
    assert cb_no3.checked is False

    # Test 4: Cognizant (not worked company) -> Must check "No" ONLY!
    cb_yes4 = MockCheckbox("Yes", "cb_yes4")
    cb_no4 = MockCheckbox("No", "cb_no4")
    drawer4 = MockDrawer([cb_yes4, cb_no4])
    driver4 = MockDriver()
    res4 = handle_drawer_checkboxes(driver4, drawer4, "Have you worked with cognizant before?", personals)
    assert res4 is True
    assert cb_yes4.checked is False
    assert cb_no4.checked is True


def test_company_priority_classification():
    from external_job_tracker import get_company_priority

    # Tier 1 checks
    assert get_company_priority("Google")[0] == 1
    assert get_company_priority("Boston Consulting Group")[0] == 1
    assert get_company_priority("BCG")[0] == 1
    assert get_company_priority("Databricks India")[0] == 1
    assert get_company_priority("Apple India Pvt Ltd")[0] == 1
    assert get_company_priority("JPMorgan Chase Bank")[0] == 1

    # Tier 2 checks
    assert get_company_priority("Accenture Solutions Pvt Ltd")[0] == 2
    assert get_company_priority("EY")[0] == 2
    assert get_company_priority("Ernst & Young LLP")[0] == 2
    assert get_company_priority("PwC Service Delivery Center")[0] == 2
    assert get_company_priority("Fractal Analytics")[0] == 2
    assert get_company_priority("Barclays")[0] == 2
    assert get_company_priority("Infosys")[0] == 2

    # Tier 3 (unlisted) checks
    assert get_company_priority("Unknown Startup LLP")[0] == 3
    assert get_company_priority("Random Consultancy Services")[0] == 3

    # Word boundary checks to avoid false positives
    # e.g., 'EY' should not match 'Keyence' or 'Survey'
    assert get_company_priority("Keyence Corporation")[0] == 3
    assert get_company_priority("SurveySparrow")[0] == 3
    # 'BCG' should not match 'Abcgroup'
    assert get_company_priority("Abcgroup Technologies")[0] == 3


def test_record_external_job_and_deduplication(tmp_path):
    from external_job_tracker import record_external_job, load_external_jobs

    csv_file = str(tmp_path / "test_external_jobs.csv")
    md_file = str(tmp_path / "test_external_jobs.md")
    cfg = {"company_priority": {"tier_1_companies": ["Google", "BCG"], "tier_2_companies": ["Accenture"]}}

    # Record first job
    res1 = record_external_job(
        config=cfg,
        job_id="job_001",
        title="Senior Data Engineer",
        company="Google",
        location="Gurugram",
        experience="3-6 Yrs",
        external_url="https://careers.google.com/jobs/1",
        naukri_url="https://naukri.com/job-1",
        status="Pending",
        csv_path=csv_file,
        md_path=md_file,
    )
    assert res1["Priority Tier"] == "Tier 1 (High)"
    assert res1["Priority Score"] == "1"

    # Deduplication test: recording with same job_id should return {} and not add a new row
    res_dup = record_external_job(
        config=cfg,
        job_id="job_001",
        title="Senior Data Engineer",
        company="Google",
        location="Gurugram",
        experience="3-6 Yrs",
        external_url="https://careers.google.com/jobs/1",
        naukri_url="https://naukri.com/job-1",
        status="Pending",
        csv_path=csv_file,
        md_path=md_file,
    )
    assert res_dup == {}

    jobs = load_external_jobs(csv_file)
    assert len(jobs) == 1

    # Record second job (Tier 2)
    res2 = record_external_job(
        config=cfg,
        job_id="job_002",
        title="Data Platform Engineer",
        company="Accenture",
        location="Noida",
        experience="2-5 Yrs",
        external_url="https://accenture.com/job-2",
        naukri_url="https://naukri.com/job-2",
        status="Pending",
        csv_path=csv_file,
        md_path=md_file,
    )
    assert res2["Priority Tier"] == "Tier 2 (Medium)"

    jobs = load_external_jobs(csv_file)
    assert len(jobs) == 2


def test_external_jobs_markdown_sorting(tmp_path):
    from external_job_tracker import record_external_job

    csv_file = str(tmp_path / "test_sort_jobs.csv")
    md_file = str(tmp_path / "test_sort_jobs.md")
    cfg = {"company_priority": {"tier_1_companies": ["Google"], "tier_2_companies": ["Accenture"]}}

    # Insert Tier 3 first
    record_external_job(
        config=cfg,
        job_id="job_t3",
        title="Data Engineer",
        company="Random Corp",
        location="Delhi",
        experience="3 Yrs",
        external_url="https://random.com/apply",
        naukri_url="https://naukri.com/job-t3",
        status="Pending",
        csv_path=csv_file,
        md_path=md_file,
    )

    # Insert Tier 1
    record_external_job(
        config=cfg,
        job_id="job_t1",
        title="Lead Big Data Engineer",
        company="Google",
        location="Gurugram",
        experience="5 Yrs",
        external_url="https://google.com/apply",
        naukri_url="https://naukri.com/job-t1",
        status="Pending",
        csv_path=csv_file,
        md_path=md_file,
    )

    with open(md_file, "r", encoding="utf-8") as f:
        md_content = f.read()

    # Tier 1 section must appear before Tier 3 in markdown!
    t1_pos = md_content.find("Tier 1: High Priority")
    t3_pos = md_content.find("Tier 3: Standard Priority")
    assert t1_pos != -1
    assert t3_pos != -1
    assert t1_pos < t3_pos
    assert "Google" in md_content
    assert "Random Corp" in md_content


def test_resolve_external_url_direct_href():
    from external_job_tracker import resolve_external_url

    class MockButton:
        def __init__(self, href=None, data_href=None):
            self.href = href
            self.data_href = data_href

        def get_attribute(self, attr):
            if attr == "href":
                return self.href
            if attr == "data-href":
                return self.data_href
            return None

    btn1 = MockButton(href="https://careers.google.com/jobs/results/12345")
    assert resolve_external_url(None, btn1, "https://naukri.com/fallback") == "https://careers.google.com/jobs/results/12345"

    # Button with naukri href should fallback if no driver
    btn2 = MockButton(href="https://www.naukri.com/company-site-redirect")
    assert resolve_external_url(None, btn2, "https://naukri.com/fallback") == "https://naukri.com/fallback"


def test_resolve_external_url_tab_redirection():
    from external_job_tracker import resolve_external_url

    class MockElement:
        def get_attribute(self, attr):
            return None

    class MockDriver:
        def __init__(self):
            self.window_handles = ["win1"]
            self.current_window_handle = "win1"
            self.current_url = "https://www.naukri.com/job-123"

        def execute_script(self, script, elem):
            # Simulate click opening a new tab
            self.window_handles.append("win2")

        def switch_to_window(self, win):
            self.current_window_handle = win
            if win == "win2":
                self.current_url = "https://ey.wd3.myworkdayjobs.com/en-US/EY_Careers/job/123"

        @property
        def switch_to(self):
            class SwitchTo:
                def __init__(self, d):
                    self.d = d
                def window(self, win):
                    self.d.switch_to_window(win)
            return SwitchTo(self)

        def close(self):
            if self.current_window_handle in self.window_handles:
                self.window_handles.remove(self.current_window_handle)

    driver = MockDriver()
    elem = MockElement()
    resolved = resolve_external_url(driver, elem, "https://www.naukri.com/fallback")
    assert resolved == "https://ey.wd3.myworkdayjobs.com/en-US/EY_Careers/job/123"
    assert driver.current_window_handle == "win1"
    assert len(driver.window_handles) == 1


def test_backfill_external_jobs(tmp_path):
    import csv
    from external_job_tracker import backfill_external_jobs_from_applied_csv, load_external_jobs

    src_csv = str(tmp_path / "mock_applied_jobs.csv")
    dest_csv = str(tmp_path / "mock_external_jobs.csv")
    dest_md = str(tmp_path / "mock_external_jobs.md")

    with open(src_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
        writer.writerow(["2026-10-01 10:00:00", "app_01", "Data Engineer", "Infosys", "Noida", "Applied (Naukri)", "https://naukri.com/j1"])
        writer.writerow(["2026-10-01 11:00:00", "app_02", "Big Data Engineer", "Boston Consulting Group", "Gurugram", "External Skipped", "https://naukri.com/j2-3-to-6-years-app02"])
        writer.writerow(["2026-10-01 12:00:00", "app_03", "Data Architect", "Random Org", "Delhi", "External Skipped", "https://naukri.com/j3"])

    cfg = {"company_priority": {"tier_1_companies": ["Boston Consulting Group"]}}
    count = backfill_external_jobs_from_applied_csv(config=cfg, applied_csv=src_csv, target_csv=dest_csv, md_path=dest_md)
    assert count == 2

    jobs = load_external_jobs(dest_csv)
    assert len(jobs) == 2
    bcg_job = next(j for j in jobs if "Boston Consulting Group" in j["Company"])
    assert bcg_job["Priority Tier"] == "Tier 1 (High)"
    assert bcg_job["Experience"] == "3-6 Yrs"


def test_resolve_resume_path(tmp_path):
    from resume_resolver import resolve_resume_path

    # Scenario 1: Configured path exists
    real_pdf = tmp_path / "custom_resume.pdf"
    real_pdf.write_text("%PDF-1.4 dummy")
    cfg = {"personals": {"default_resume_path": str(real_pdf)}}
    assert resolve_resume_path(cfg, base_dir=str(tmp_path)) == str(real_pdf)

    # Scenario 2: Configured path does not exist, but root PDF exists
    cfg_invalid = {"personals": {"default_resume_path": "/nonexistent/resume.pdf"}}
    root_pdf = tmp_path / "auto_found.pdf"
    root_pdf.write_text("%PDF-1.4 dummy")
    assert resolve_resume_path(cfg_invalid, base_dir=str(tmp_path)) == str(root_pdf)

    # Scenario 3: Configured path empty, subdirectory resumes/ contains PDF
    root_pdf.unlink()
    real_pdf.unlink()
    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir()
    sub_pdf = resumes_dir / "candidate_cv.pdf"
    sub_pdf.write_text("%PDF-1.4 dummy")
    cfg_empty = {"personals": {"default_resume_path": ""}}
    assert resolve_resume_path(cfg_empty, base_dir=str(tmp_path)) == str(sub_pdf)

    # Scenario 4: No PDF anywhere returns None
    sub_pdf.unlink()
    assert resolve_resume_path(cfg_empty, base_dir=str(tmp_path)) is None


def test_generate_insights_html(tmp_path):
    import json
    import csv
    from insights_generator import generate_insights_html

    csv_file = str(tmp_path / "applied.csv")
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
        w.writerow(["2026-10-06 20:00:00", "12345", "Data Engineer", "Google", "Gurugram", "Applied", "https://naukri.com/12345"])

    ext_csv = str(tmp_path / "external.csv")
    with open(ext_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date Discovered", "Job ID", "Company", "Priority Tier", "Priority Score", "Title", "Location", "Experience", "Direct Apply URL", "Naukri URL", "Status", "Notes"])
        w.writerow(["2026-10-06 20:05:00", "67890", "Microsoft", "Tier 1 (High)", "1", "Azure Data Engineer", "Noida", "3-5 Yrs", "https://careers.microsoft.com/job/67890", "https://naukri.com/67890", "Pending", "Direct portal available"])

    json_file = str(tmp_path / "insights.json")
    with open(json_file, "w", encoding="utf-8") as f:
        json.dump([
            {
                "job_title": "Data Engineer",
                "company": "Google",
                "criteria": {"Keyskills": True, "Location": True}
            }
        ], f)

    out_html = str(tmp_path / "insights.html")
    res = generate_insights_html(output_path=out_html)
    assert os.path.isfile(res)
    with open(out_html, "r", encoding="utf-8") as f:
        content = f.read()
    assert "chart.js" in content.lower()
    assert "Career Intelligence" in content


def test_dynamic_headline_rotation():
    from profile_booster import (
        select_next_resume_headline,
        normalize_headline_for_comparison,
        DEFAULT_RESUME_HEADLINES,
    )

    config = {
        "personals": {
            "resume_headlines": DEFAULT_RESUME_HEADLINES
        }
    }

    # Case 1: When current headline is the first variant, next should be the second variant
    current = DEFAULT_RESUME_HEADLINES[0]
    next_headline = select_next_resume_headline(current, config)
    assert next_headline == DEFAULT_RESUME_HEADLINES[1]
    assert next_headline != current

    # Case 2: Normalized matching with trailing punctuation or extra spaces
    current_with_dot = current + "   ."
    next_from_dot = select_next_resume_headline(current_with_dot, config)
    assert next_from_dot == DEFAULT_RESUME_HEADLINES[1]

    # Case 3: When at the last variant in the list, cycle back to the first
    last_variant = DEFAULT_RESUME_HEADLINES[-1]
    next_from_last = select_next_resume_headline(last_variant, config)
    assert next_from_last == DEFAULT_RESUME_HEADLINES[0]

    # Case 4: When current headline is completely unlisted / custom
    unknown_headline = "Something totally different on profile"
    next_from_unknown = select_next_resume_headline(unknown_headline, config)
    assert next_from_unknown in DEFAULT_RESUME_HEADLINES
    assert next_from_unknown != unknown_headline

    # Case 5: Single headline fallback
    single_cfg = {
        "personals": {
            "resume_headline": "Data Engineer with 3+ years experience in Python and AWS"
        }
    }
    next_from_single = select_next_resume_headline("Data Engineer with 3+ years experience in Python and AWS", single_cfg)
    assert next_from_single != "Data Engineer with 3+ years experience in Python and AWS"


def test_count_applied_in_last_24_hours(tmp_path, monkeypatch):
    import csv
    from datetime import datetime, timedelta
    import job_applier
    from job_applier import count_applied_in_last_24_hours

    test_csv = str(tmp_path / "test_applied.csv")
    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", test_csv)

    now = datetime.now()
    t_2h_ago = (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    t_12h_ago = (now - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")
    t_26h_ago = (now - timedelta(hours=26)).strftime("%Y-%m-%d %H:%M:%S")
    t_3d_ago = (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")

    with open(test_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
        # Applied within 24 hours (should be counted)
        w.writerow([t_2h_ago, "101", "Data Engineer", "Meta", "Gurugram", "Applied (Naukri)", "http://naukri.com/101"])
        w.writerow([t_12h_ago, "102", "Senior Data Engineer", "Amazon", "Noida", "Applied (Naukri)", "http://naukri.com/102"])
        # Older than 24 hours (should NOT be counted)
        w.writerow([t_26h_ago, "103", "Data Engineer", "Google", "Gurugram", "Applied (Naukri)", "http://naukri.com/103"])
        w.writerow([t_3d_ago, "104", "Data Engineer", "Apple", "Noida", "Applied (Naukri)", "http://naukri.com/104"])
        # Within 24 hours but skipped/external (should NOT be counted)
        w.writerow([t_2h_ago, "105", "Data Engineer", "Microsoft", "Noida", "External Skipped", "http://naukri.com/105"])
        w.writerow([t_2h_ago, "106", "Data Engineer", "Netflix", "Gurugram", "Already Applied", "http://naukri.com/106"])

    count_24h = count_applied_in_last_24_hours()
    assert count_24h == 2


def test_booster_state_persistence(tmp_path):
    from profile_booster import load_booster_state, save_booster_state

    state_file = str(tmp_path / "test_state.json")
    state = load_booster_state(state_file=state_file)
    assert state["last_boost_time"] is None
    assert state["current_headline"] == ""

    state["current_headline"] = "Data Engineer | 3.5 YOE"
    state["last_boost_time"] = "2026-10-12T22:00:00"
    state["last_resume_upload_time"] = "2026-10-12T22:01:00"
    save_booster_state(state, state_file=state_file)

    loaded = load_booster_state(state_file=state_file)
    assert loaded["current_headline"] == "Data Engineer | 3.5 YOE"
    assert loaded["last_boost_time"] == "2026-10-12T22:00:00"
    assert loaded["last_resume_upload_time"] == "2026-10-12T22:01:00"


def test_human_click_and_dwell():
    from browser import human_click, human_dwell, human_scroll, human_type_into_element

    class MockElem:
        def __init__(self, val=""):
            self.val = val
            self.clicked = False

        def click(self):
            self.clicked = True

        def send_keys(self, text):
            self.val += text

        def clear(self):
            self.val = ""

    class MockDriver:
        def __init__(self):
            self.script_calls = []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = MockDriver()
    elem = MockElem("Old text")

    # Test human_scroll
    human_scroll(driver, distance=300)
    assert any("scrollBy" in call for call in driver.script_calls)

    # Test human_dwell
    human_dwell(0.01, 0.02)

    # Test human_click
    clicked = human_click(driver, elem)
    assert clicked is True
    assert elem.clicked is True
    assert any("scrollIntoView" in call for call in driver.script_calls)

    # Test human_type_into_element
    typed = human_type_into_element(driver, elem, "New Data Engineer Headline")
    assert typed is True
    assert "New Data Engineer Headline" in elem.val


def test_keyword_optimizer_quality_evaluation():
    from keyword_optimizer import (
        OPTIMIZED_KEYWORD_CLUSTERS,
        evaluate_headline_quality,
        MAX_HEADLINE_LENGTH,
    )

    # 1. All default optimized clusters must achieve 100/100 and length <= 250
    for cluster in OPTIMIZED_KEYWORD_CLUSTERS:
        res = evaluate_headline_quality(cluster["headline"])
        assert res["score"] == 100, f"Cluster {cluster['id']} did not score 100: {res['feedback']}"
        assert res["is_valid"] is True
        assert res["length"] <= MAX_HEADLINE_LENGTH
        assert "30 Days Notice" in cluster["headline"]
        # Verify front-loaded 70 chars contains role + YOE
        assert any(r in res["front_loaded_chars"].lower() for r in ["data engineer", "platform engineer"])
        assert "3.5 yoe" in res["front_loaded_chars"].lower()

    # 2. Headline exceeding 250 characters should fail length validation
    too_long = "Data Engineer | " * 20
    assert len(too_long) > 250
    res_long = evaluate_headline_quality(too_long)
    assert res_long["is_valid"] is False
    assert res_long["score"] == 0

    # 3. Fluffy headline missing front-loading and notice period
    fluffy = "Experienced professional working on various IT and software projects across multiple domains."
    res_fluffy = evaluate_headline_quality(fluffy)
    assert res_fluffy["score"] < 50
    assert any("Notice" in f for f in res_fluffy["feedback"])


def test_keyword_optimizer_select_best_dynamic_headline():
    from keyword_optimizer import (
        select_best_dynamic_headline,
        OPTIMIZED_KEYWORD_CLUSTERS,
    )

    current = OPTIMIZED_KEYWORD_CLUSTERS[0]["headline"]

    # When recruiter search terms highlight Snowflake, select cluster matching Snowflake
    selected = select_best_dynamic_headline(
        current_headline=current,
        recruiter_keywords=["snowflake", "data warehouse"],
    )
    assert "Snowflake" in selected or selected != current


def test_recruiter_search_keywords_persistence(tmp_path):
    from keyword_optimizer import save_recruiter_search_keywords, load_recruiter_search_keywords

    test_file = str(tmp_path / "test_keywords.json")
    data = load_recruiter_search_keywords(filepath=test_file)
    assert data["search_terms"] == []

    data["search_terms"] = ["PySpark", "AWS Data Engineer", "Databricks"]
    data["last_updated"] = "2026-10-15T22:30:00"
    save_recruiter_search_keywords(data, filepath=test_file)

    loaded = load_recruiter_search_keywords(filepath=test_file)
    assert "PySpark" in loaded["search_terms"]
    assert "AWS Data Engineer" in loaded["search_terms"]
    assert loaded["last_updated"] == "2026-10-15T22:30:00"


def test_update_profile_summary_and_quick_boost(tmp_path, monkeypatch):
    import profile_booster
    from profile_booster import update_profile_summary, quick_boost_profile

    state_file = str(tmp_path / "test_booster_state.json")
    monkeypatch.setattr(profile_booster, "BOOSTER_STATE_FILE", state_file)

    class MockElem:
        def __init__(self, val=""):
            self.val = val
            self.clicked = False

        def click(self):
            self.clicked = True

        def send_keys(self, text):
            self.val += text

        def clear(self):
            self.val = ""

        def get_attribute(self, attr):
            if attr == "value":
                return self.val
            return ""

        def is_displayed(self):
            return True

    class MockDriver:
        def __init__(self):
            self.urls = []
            self.script_calls = []
            self.ta = MockElem("Old Summary")
            self.save_btn = MockElem("Save")

        def get(self, url):
            self.urls.append(url)

        def find_elements(self, by, val):
            if "profileSummary" in val and "edit" in val:
                return [MockElem("Edit")]
            if "profileSummaryTxt" in val or "profileSummary" in val:
                return [self.ta]
            if "Save" in val:
                return [self.save_btn]
            if "resumeHeadline" in val and "edit" in val:
                return [MockElem("Edit")]
            if "resumeHeadlineTxt" in val:
                return [self.ta]
            return []

        def execute_script(self, script, *args):
            self.script_calls.append(script)

    driver = MockDriver()
    config = {
        "personals": {
            "profile_summary": "Results-driven Data Engineer with 3.5+ years experience in PySpark, AWS, and Databricks.",
            "resume_headlines": ["Data Engineer | PySpark | 30 Days Notice", "AWS Data Engineer | 30 Days Notice"]
        }
    }

    # Test update_profile_summary
    success = update_profile_summary(driver, config, force=True)
    assert success is True
    assert "Results-driven Data Engineer" in driver.ta.val

    # Test quick_boost_profile
    quick_success = quick_boost_profile(driver, config)
    assert quick_success is True
    assert "https://www.naukri.com/mnjuser/profile" in driver.urls


def test_engage_header_notifications_nvite_priority_and_apply(tmp_path, monkeypatch):
    import profile_booster
    import job_applier
    from profile_booster import engage_header_notifications

    test_csv = str(tmp_path / "test_applied.csv")
    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", test_csv)
    monkeypatch.setattr(profile_booster.time, "sleep", lambda x: None)

    class MockItem:
        def __init__(self, text):
            self.text = text
            self.classes = "unread"
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "class":
                return self.classes
            return ""

        def find_elements(self, by, val):
            return [self]

        def click(self):
            self.clicked = True
            if "apply" in self.text.lower():
                self.text = "Applied"

    class MockDriver:
        def __init__(self):
            self.current_url = "https://www.naukri.com/mnjuser/homepage"
            self.script_calls = []
            self.current_window_handle = "main"
            self.window_handles = ["main"]
            self.apply_btn = MockItem("Apply")
            # Notification items with NVite placed at index 3 (would be skipped by max_taps=2 if not prioritized)
            self.items = [
                MockItem("Your resume was viewed by TechCorp"),
                MockItem("Fresh jobs where you're still early"),
                MockItem("Check out interview questions for Company X"),
                MockItem("Recruiter has invited you for AI Data Engineer role Bengaluru. Apply now Job NVite"),
            ]

        def get(self, url):
            self.current_url = url

        def find_elements(self, by, val):
            if "icon-wrapper" in val or "Notifications" in val or "div[4]/button" in val:
                return [MockItem("Bell")]
            if "naukri-drawer" in val or "div[4]/div" in val or "notif" in val:
                class MockUl:
                    def __init__(self, items):
                        self.items = items
                    def find_elements(self, b, v):
                        return self.items
                return [MockUl(self.items)]
            if "title" in val or "jd-header-title" in val or "h1" in val:
                return [MockItem("AI Data Engineer")]
            if "company-name" in val or "jd-header-comp-name" in val:
                return [MockItem("DeepMind Tech")]
            if "apply" in val.lower() or "apply-button" in val:
                return [self.apply_btn]
            return []

        def find_element(self, by, val):
            elems = self.find_elements(by, val)
            if elems:
                return elems[0]
            raise Exception(f"Element not found for {val}")

        def execute_script(self, script, *args):
            self.script_calls.append(script)
            if args and "click" in script.lower():
                elem = args[0]
                if hasattr(elem, "click"):
                    elem.click()

    driver = MockDriver()
    config = {
        "personals": {
            "full_name": "Test Candidate",
        }
    }

    # Run with max_taps=1 for regular notifications, but ensure NVite at index 3 is prioritized and processed!
    count = engage_header_notifications(driver, config=config, max_taps=1)
    assert count == 4
    # The NVite item (index 3) must have been tapped
    assert driver.items[3].clicked is True
    # And the apply button must have been clicked
    assert driver.apply_btn.clicked is True


def test_data_analyst_and_modular_profile_resolution():
    from chatbot_handler import resolve_text_question, resolve_chip_choice

    personals = {
        "job_title": "Data Analyst",
        "highest_qualification": "Bachelor of Science (Statistics)",
        "education_stream": "Statistics & Data Science",
        "current_ctc_lpa": 11,
        "expected_ctc_lpa": 15,
        "notice_period_days": 15,
        "notice_period_months": 1,
        "serving_notice": True,
        "total_experience_years": 3.0,
        "current_company": "Insight Analytics Ltd",
        "worked_companies": ["Insight Analytics Ltd"],
        "current_city": "Bengaluru",
        "target_locations": ["Bengaluru", "Hyderabad"],
        "class_10_year": "2016",
        "class_12_year": "2018",
        "graduation_year": "2022",
        "graduation_years": "2018 - 2022",
        "preferred_interview_time": "2:30 PM",
        "phone": "9876543210",
        "email": "analyst@example.com",
        "dob": "01/01/1998",
        "skills_experience": {
            "sql": 3,
            "power bi": 3,
            "tableau": 2,
            "excel": 4,
            "python": 2
        }
    }
    skills_exp = personals["skills_experience"]

    # Role / Designation question
    assert resolve_text_question("What is your current designation / job title?", personals, skills_exp) == "Data Analyst"
    assert resolve_text_question("Current role", personals, skills_exp) == "Data Analyst"

    # Qualification & Stream questions
    assert resolve_text_question("Highest qualification / degree", personals, skills_exp) == "Bachelor of Science (Statistics)"
    assert resolve_text_question("Graduation stream / branch / specialization", personals, skills_exp) == "Statistics & Data Science"

    # Notice Period
    assert resolve_text_question("What is your Notice Period?", personals, skills_exp) == "15 Days"
    assert resolve_text_question("How many days to join?", personals, skills_exp) == "15"

    # CTC
    assert resolve_text_question("Current CTC & Expected CTC", personals, skills_exp) == "11 LPA / 15 LPA"
    assert resolve_text_question("Please share your current CTC in LPA", personals, skills_exp) == "11"
    assert resolve_text_question("What is your expected salary", personals, skills_exp) == "15"

    # Chip resolution: Notice period with serving notice preference
    class MockChip:
        def __init__(self, text):
            self.text = text

    chips_notice = [MockChip("60 Days"), MockChip("15 days or less"), MockChip("90 Days")]
    picked = resolve_chip_choice("Notice period to join", chips_notice, personals)
    assert picked.text == "15 days or less"

    # Chip resolution: Candidate skills (Power BI match)
    chips_tech = [MockChip("Java"), MockChip("Ruby on Rails"), MockChip("Power BI")]
    picked_tech = resolve_chip_choice("Select your core expertise", chips_tech, personals)
    assert picked_tech.text == "Power BI"

    # Chip resolution: Highest qualification match
    chips_edu = [MockChip("High School"), MockChip("Bachelor of Science (Statistics)"), MockChip("Diploma")]
    picked_edu = resolve_chip_choice("Select your highest degree", chips_edu, personals)
    assert picked_edu.text == "Bachelor of Science (Statistics)"


def test_dynamic_headline_generation_for_any_role():
    from keyword_optimizer import (
        generate_dynamic_headlines_for_candidate,
        evaluate_headline_quality,
        get_curated_headlines,
        MAX_HEADLINE_LENGTH,
    )

    da_config = {
        "personals": {
            "job_title": "Data Analyst",
            "total_experience_years": 3,
            "notice_period_days": 30,
            "skills_experience": {
                "SQL": 3,
                "Power BI": 3,
                "Tableau": 2,
                "Python": 2,
                "Excel": 4
            }
        }
    }

    headlines = generate_dynamic_headlines_for_candidate(da_config)
    assert len(headlines) >= 4
    for h in headlines:
        assert len(h) <= MAX_HEADLINE_LENGTH
        assert "Data Analyst" in h
        assert "3 YOE" in h or "3 Yrs" in h
        assert "30 Days Notice" in h
        # Must evaluate cleanly with high score
        eval_res = evaluate_headline_quality(h, config=da_config)
        assert eval_res["is_valid"] is True
        assert eval_res["score"] == 100, f"Expected 100 score for '{h}', got: {eval_res['feedback']}"

    # get_curated_headlines should return the candidate's dynamic headlines, not the default Data Engineer clusters
    curated = get_curated_headlines(da_config)
    assert len(curated) >= 4
    assert all("Data Analyst" in h for h in curated)
    assert not any("PySpark, Databricks, AWS" in h for h in curated)


def test_dynamic_profile_summary_generation():
    from keyword_optimizer import generate_dynamic_profile_summary

    config = {
        "personals": {
            "job_title": "Business Intelligence Analyst",
            "total_experience_years": 4,
            "notice_period_days": 15,
            "skills_experience": {
                "Power BI": 4,
                "SQL": 4,
                "Tableau": 3,
                "DAX": 3
            }
        }
    }

    summary = generate_dynamic_profile_summary(config)
    assert "Business Intelligence Analyst" in summary
    assert "4+ years" in summary
    assert "Power BI" in summary
    assert "SQL" in summary
    assert "15 Days Notice" in summary


def test_recommended_jobs_safe_hiding_data_analyst_domain():
    from profile_booster import optimize_and_apply_recommended_jobs

    class MockAnalystCard:
        def __init__(self, title="Power BI Lead", exp="8-12 Yrs", loc="Bengaluru"):
            self.title = title
            self.exp = exp
            self.loc = loc
            self.hidden_clicked = False
            self.text = title

        def get_attribute(self, name):
            if name == "data-job-id":
                return "test_analyst_job_9999"
            return ""

        def find_elements(self, by, val):
            if "title" in val:
                return [MockAnalystCard(self.title)]
            if "subTitle" in val or "company" in val:
                return [MockAnalystCard("Global Corp")]
            if "ellipsis" in val and "valignM" in val:
                return [MockAnalystCard(self.exp), MockAnalystCard(self.loc)]
            if "Hide" in val:
                self.hidden_clicked = True
                return [MockAnalystCard("Hide")]
            return []

    class MockDriver:
        def __init__(self, card):
            self.visited_urls = []
            self.card = card

        def get(self, url):
            self.visited_urls.append(url)

        def find_elements(self, by, val):
            if "tab-wrapper" in val or "tab-list-item" in val or "chip" in val:
                return [MockAnalystCard("Top Candidate")]
            if "jobTuple" in val:
                return [self.card]
            return []

        def execute_script(self, script, *args):
            pass

    card = MockAnalystCard(title="Power BI Lead", exp="8-12 Yrs", loc="Bengaluru")
    driver = MockDriver(card)
    analyst_config = {
        "personals": {
            "job_title": "Data Analyst",
            "skills_experience": {"Power BI": 3, "SQL": 3}
        },
        "search": {
            "title_mandatory_words": ["data analyst", "power bi"],
            "title_bad_words": ["Lead", "Architect"],
            "min_experience": 1,
            "max_experience": 5,
        },
        "settings": {
            "max_hides_per_session": 3
        }
    }

    summary = optimize_and_apply_recommended_jobs(driver, analyst_config)
    # The job failed title ("Lead"), but because it contains "power bi", it should NOT be hidden!
    assert card.hidden_clicked is False
    assert summary["hidden"] == 0


def test_screening_questions_relocation_and_technical_audit():
    from chatbot_handler import resolve_text_question, resolve_chip_choice

    personals = {
        "current_ctc_lpa": 20,
        "expected_ctc_lpa": 24,
        "notice_period_days": 30,
        "notice_period_months": "1 Month",
        "total_experience_years": 3.5,
        "current_company": "Lemon Tree Hotels Limited",
        "current_city": "Gurugram",
        "target_locations": ["Gurugram", "Noida", "Delhi / NCR", "Bengaluru", "Hyderabad", "Pune", "Mumbai"],
        "dob": "15/08/1999",
        "holding_offer": False,
        "college": "Lovely Professional University",
        "resume_headline": "Data Engineer | PySpark, Databricks, AWS, SQL",
    }
    skills_exp = {"pyspark": 3, "databricks": 3, "sql": 3, "python": 3, "aws": 3, "linux": 3.5}

    # 1. Relocation & Location Text Questions
    assert resolve_text_question("Are you located at Hyderabad or willing to relocate to Hyderabad?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Are you located in Bengaluru or willing to relocate to Bengaluru?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Willing to relocate Bangalore/Chennai location is mandatory", personals, skills_exp) == "Yes"
    assert "relocation" in resolve_text_question("Apply only if current Location is Bangalore", personals, skills_exp).lower()
    assert resolve_text_question("Work Location : Noida Working Mode : Hybrid, Are you comfortable?", personals, skills_exp) == "Yes"
    assert "Bengaluru" in resolve_text_question("Which of these locations are you willing to relocate to?", personals, skills_exp)
    assert "Bengaluru" in resolve_text_question("Please select the city you are currently residing or willing to relocate to", personals, skills_exp)
    assert resolve_text_question("Current Location", personals, skills_exp) == "Gurugram"

    # 2. Conceptual / Technical Questions
    assert "INNER JOIN" in resolve_text_question("What is the difference between INNER JOIN and LEFT JOIN?", personals, skills_exp)
    assert "Databricks" in resolve_text_question("What is Databricks used for in Data Engineering?", personals, skills_exp)
    assert "monitoring" in resolve_text_question("What would you do if an ADF pipeline failed during execution?", personals, skills_exp)
    assert "Delta" in resolve_text_question("What is the difference between a Fabric Lakehouse and a Warehouse?", personals, skills_exp)
    assert "calculated column" in resolve_text_question("What is the difference between a measure and a calculated column in Power BI?", personals, skills_exp).lower()
    assert "GROUP BY" in resolve_text_question("If a table contains duplicate records, how would you identify and remove them?", personals, skills_exp)
    assert "PySpark" in resolve_text_question("Briefly describe any two recent projects you have worked on, including the project details.", personals, skills_exp)
    assert resolve_text_question("English communication level (Average/Excellent)", personals, skills_exp) == "Excellent"
    assert resolve_text_question("We've rotational shift ---- Are you okay with it ?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Fine for 3rd party payroll?", personals, skills_exp) == "Yes"

    # 3. LWD, Offer, and Age
    assert resolve_text_question("What is your Last Working Day ? Write Served if completed and NA if pending.", personals, skills_exp) == "NA"
    assert "no active offer" in resolve_text_question("Do you have offer? If yes, please give Offer Amount and Last Working Day in current company", personals, skills_exp).lower()
    assert resolve_text_question("What is your Age?", personals, skills_exp) == "27"

    # 4. Chips Resolution for Relocation & Age
    class DummyChip:
        def __init__(self, text):
            self.text = text
        def get_attribute(self, attr):
            return self.text

    yn_chips = [DummyChip("No"), DummyChip("Yes")]
    chosen_loc = resolve_chip_choice("Are you located at Hyderabad or willing to relocate to Hyderabad?", yn_chips, personals)
    assert chosen_loc.text == "Yes"

    reloc_chips = [DummyChip("Currently residing in Hyderabad"), DummyChip("No, but willing to relocate"), DummyChip("Not willing to relocate")]
    chosen_reloc = resolve_chip_choice("Are you currently residing in Hyderabad or willing to relocate to Hyderabad?", reloc_chips, personals)
    assert chosen_reloc.text == "No, but willing to relocate"

    age_chips = [DummyChip("Less than 25"), DummyChip("25 to 32 Years"), DummyChip("32 to 42 Years"), DummyChip("More than 42 Years")]
    chosen_age = resolve_chip_choice("What is your Age?", age_chips, personals)
    assert chosen_age.text == "25 to 32 Years"

    # 5. Deep Exploration Screening Blunder Tests
    assert resolve_text_question("This role is for 3-4 Months Contract. It can be extendable as per business neeeds. Please mention if you are okay with contract role?", personals, skills_exp) == "Yes"
    assert resolve_text_question("Only below location - choose It will be 5 days of office. No WFH or No Hybrid. Laptop is Mandatory for tomorrow interview & any government id proof", personals, skills_exp) == "Yes"
    assert resolve_text_question("this position will be on the payroll of eGlobal HR Solutions and will be deployed at client Location at Gurgaon or Pune", personals, skills_exp) == "Yes"
    assert resolve_text_question("Country Code (For Mobile Number Pre-fix)", personals, skills_exp) == "+91"
    assert resolve_text_question("Are you ok for 2pm t0 11pm Ist Timing ?", personals, skills_exp) == "Yes"
    assert resolve_text_question("This is a remote opportunity. Are you comfortable with a salary package of 8 LPA?", personals, skills_exp) == "Yes"
    assert "Current CTC: 20 LPA" in resolve_text_question("Mention CCTC, ECTC and NP. If serving NP mention LWD", personals, skills_exp)
    assert "reconcile" in resolve_text_question("Suppose data is loaded from a source into a target, but some records are missing. How would you investigate?", personals, skills_exp).lower()
    assert resolve_text_question("What is your full name?", personals, skills_exp) == "Ankit Kumar"
    assert resolve_text_question("Do you have any backlogs / arrears?", personals, skills_exp) == "No"
    assert resolve_text_question("How many years of experience do you have in C/C++?", personals, skills_exp) == "0"
    assert resolve_text_question("How many years of experience do you have in Celonis?", personals, skills_exp) == "0"
    assert resolve_text_question("Which university or college did you attend for B.Tech in Computer Science?", personals, skills_exp) == "Lovely Professional University"
    assert resolve_text_question("How many years of experience do you have in Linux Platform?", personals, skills_exp) == "3.5"
    assert resolve_text_question("How many years of experience do you have in Linux?", personals, skills_exp) == "3.5"
    assert resolve_text_question("Do you have any career gap?", personals, skills_exp) == "No"
    assert resolve_text_question("How many months of career gap do you have?", personals, skills_exp) == "0"
    assert resolve_text_question("Is there any gap in between 10th,12th,Graduation,Employment?if Yes, Please Specify the reason", personals, skills_exp) == "NA (No career gap)"

    # Chip choices for offers, career gaps, roles, salutation, college
    offer_chips = [DummyChip("Yes"), DummyChip("No")]
    assert resolve_chip_choice("Are you holding any other offer?", offer_chips, personals).text == "No"

    gap_chips = [DummyChip("In one of the jump have more than 6 months gap"), DummyChip("During education have 1 year gap"), DummyChip("None of the above and not much gap")]
    assert resolve_chip_choice("you should not have much gaps. What are your gap?", gap_chips, personals).text == "None of the above and not much gap"

    role_chips = [DummyChip("Data Scientist"), DummyChip("Data Engineer"), DummyChip("AI/ML Engineer")]
    assert resolve_chip_choice("Data scientist/Data Engineer/Ai/ML /ML ops/Gen Ai Engineer", role_chips, personals).text == "Data Engineer"

    sal_chips = [DummyChip("Mr."), DummyChip("Ms."), DummyChip("Mrs.")]
    assert resolve_chip_choice("Salutation", sal_chips, personals).text == "Mr."

    backlog_chips = [DummyChip("Yes"), DummyChip("No")]
    assert resolve_chip_choice("Do you have any active backlogs?", backlog_chips, personals).text == "No"

    col_chips = [DummyChip("IIT Delhi"), DummyChip("Lovely Professional University"), DummyChip("Other")]
    assert resolve_chip_choice("Which university or college did you attend?", col_chips, personals).text == "Lovely Professional University"


def test_browser_stale_lock_cleanup_and_driver_detection(tmp_path):
    from browser import cleanup_stale_profile_locks, find_best_chromedriver, get_installed_chrome_major_version

    profile_dir = tmp_path / "test_profile"
    profile_dir.mkdir()

    # 1. Non-existent lock returns False
    assert cleanup_stale_profile_locks(str(profile_dir)) is False

    # 2. Stale lock with dead PID (9999999) gets cleaned up
    lock_file = profile_dir / "SingletonLock"
    lock_file.symlink_to("testhost-9999999")
    cookie_file = profile_dir / "SingletonCookie"
    cookie_file.touch()

    assert cleanup_stale_profile_locks(str(profile_dir)) is True
    assert not lock_file.exists()
    assert not cookie_file.exists()

    # 3. Driver finder runs cleanly
    path, ver = find_best_chromedriver()
    if path is not None:
        assert os.path.exists(path)
        assert ver is not None


def test_profile_booster_modern_naukri_aria_selectors(tmp_path, monkeypatch):
    import profile_booster
    from profile_booster import update_resume_headline, update_profile_summary

    state_file = str(tmp_path / "test_booster_state_modern.json")
    monkeypatch.setattr(profile_booster, "BOOSTER_STATE_FILE", state_file)

    class MockElem:
        def __init__(self, val=""):
            self.val = val
            self.clicked = False

        def click(self):
            self.clicked = True

        def send_keys(self, text):
            self.val += text

        def clear(self):
            self.val = ""

        def get_attribute(self, attr):
            return self.val if attr == "value" else ""

        def is_displayed(self):
            return True

    class ModernNaukriDriver:
        def __init__(self):
            self.ta = MockElem("Old value")
            self.save_btn = MockElem("Save")

        def find_elements(self, by, val):
            if "aria-label='Edit Resume headline'" in val:
                return [MockElem("Edit Resume headline")]
            if "aria-label='Edit Profile summary'" in val:
                return [MockElem("Edit Profile summary")]
            if "FIELD_GPT_TEXTAREA_EDIT" in val:
                return [self.ta]
            if "@type='submit'" in val and "Save" in val:
                return [self.save_btn]
            return []

        def execute_script(self, script, *args):
            pass

    driver = ModernNaukriDriver()
    config = {
        "personals": {
            "profile_summary": "Results-driven Data Engineer with 3.5+ years experience in PySpark, AWS, and Databricks.",
            "resume_headlines": [
                "Data Engineer (3.5 YOE) | PySpark, Databricks, AWS, SQL | Scalable ETL/ELT & Lakehouse Pipelines | 30 Days Notice"
            ],
        }
    }

    assert update_resume_headline(driver, config) is True
    assert "Data Engineer (3.5 YOE)" in driver.ta.val
    assert update_profile_summary(driver, config, force=True) is True
    assert "Results-driven Data Engineer" in driver.ta.val


def test_process_nvite_inbox_filters_and_bypasses_experience(tmp_path, monkeypatch):
    import job_applier
    import profile_booster
    from profile_booster import process_nvite_inbox, is_nvite_notification

    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", str(tmp_path / "applied_jobs.csv"))
    monkeypatch.setattr(profile_booster.time, "sleep", lambda *_: None)

    assert is_nvite_notification("Recruiter considers you a good fit for AI Engineer - Claude") is True
    assert is_nvite_notification("View message", "https://www.naukri.com/mnjuser/inbox?id=1") is True
    assert is_nvite_notification("Your resume was viewed by Accenture") is False

    class MockButton:
        def __init__(self, text="Apply"):
            self.text = text
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            return ""

        def click(self):
            self.clicked = True
            self.text = "Applied"

    class MockEl:
        def __init__(self, text="", href="", cls=""):
            self.text = text
            self.href = href
            self.cls = cls

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "href":
                return self.href
            if attr == "class":
                return self.cls
            return ""

    class MockInviteCard:
        def __init__(self, job_id, title, company, exp, loc):
            self.job_id = job_id
            self.title = title
            self.company = company
            self.exp = exp
            self.loc = loc
            self.text = f"{title}\n{company}\n{exp}\n{loc}"
            self.btn = MockButton("Apply")

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "data-job-id":
                return self.job_id
            return ""

        def find_elements(self, by, val):
            if "job-listings" in val:
                return []
            if "title" in val or "jobTitle" in val:
                return [MockEl(self.title)]
            if "comp-name" in val or "company" in val or "subTitle" in val:
                return [MockEl(self.company)]
            if "loc" in val:
                return [MockEl(self.loc)]
            if "button" in val or "apply" in val.lower() or "interested" in val.lower():
                return [self.btn]
            return []

    class MockInboxDriver:
        def __init__(self, cards):
            self.current_url = "https://www.naukri.com/mnjuser/inbox"
            self.current_window_handle = "main"
            self.window_handles = ["main"]
            self.cards = cards
            self.page_source = ""

        def get(self, url):
            self.current_url = url

        def find_elements(self, by, val):
            if "jobTuple" in val:
                return self.cards
            return []

        def execute_script(self, script, *args):
            if args and "click" in script.lower() and hasattr(args[0], "click"):
                args[0].click()

    c_diggibyte = MockInviteCard("1001", "Databricks Data Engineer", "Diggibyte Technologies", "3 - 5 Years", "Bengaluru")
    c_hcl = MockInviteCard("1002", "Data Engineer", "HCLTech", "6 - 11 Years", "Hyderabad")
    c_ai = MockInviteCard("1003", "AI Engineer - Claude", "Datazymes Analytics", "2 - 4 Years", "Bengaluru")

    driver = MockInboxDriver([c_diggibyte, c_hcl, c_ai])
    config = {
        "personals": {"total_experience_years": 3.5},
        "search": {
            "min_experience": 1,
            "max_experience": 5,
            "max_experience_stretch": 1.0,
            "title_mandatory_words": ["data engineer", "databricks"],
            "title_bad_words": ["QA", "Lead", "Data Scientist"],
            "locations": ["Gurgaon", "Noida"],
        },
        "settings": {"pause_between_applications_sec": 0},
    }

    applied_list = []
    count = process_nvite_inbox(driver, config=config, applied_in_run=applied_list)
    assert count == 2
    assert c_diggibyte.btn.clicked is True
    assert c_hcl.btn.clicked is True  # Experience 6-11 Yrs bypassed for recruiter invite
    assert c_ai.btn.clicked is False  # Non-DE role skipped
    assert {j["company"] for j in applied_list} == {"Diggibyte Technologies", "HCLTech"}


def test_recommended_jobs_ignores_company_name_in_location(tmp_path, monkeypatch):
    import job_applier
    import profile_booster
    from profile_booster import optimize_and_apply_recommended_jobs

    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", str(tmp_path / "applied_jobs.csv"))
    monkeypatch.setattr(profile_booster.time, "sleep", lambda *_: None)
    monkeypatch.setattr(profile_booster, "backfill_external_jobs_from_applied_csv", lambda *a, **k: 0)

    class DummySpan:
        def __init__(self, text, cls=""):
            self.text = text
            self.cls = cls

        def get_attribute(self, attr):
            return self.cls if attr == "class" else ""

    class DummyCard:
        def __init__(self):
            self.text = "Data Engineer\nYork Solutions, Llc\n3-6 Yrs\nBengaluru"
            self.title_clicked = False

        def get_attribute(self, name):
            return "271126011337" if name == "data-job-id" else ""

        def find_elements(self, by, val):
            if "title" in val:
                el = DummySpan("Data Engineer", cls="title")
                el.get_attribute = lambda a: "https://www.naukri.com/job-listings-data-engineer-york-271126011337" if a == "href" else ("title" if a == "class" else "")
                return [el]
            if "subTitle" in val or "company" in val:
                return [DummySpan("York Solutions, Llc")]
            if "loc" in val:
                return []
            if "ellipsis" in val and "valignM" in val:
                # Reproduces Naukri DOM where company name span appears before location span
                return [
                    DummySpan("3-6 Yrs"),
                    DummySpan("York Solutions, Llc"),
                    DummySpan("Bengaluru"),
                ]
            return []

    class DummyApplyBtn:
        def __init__(self):
            self.text = "Apply"
            self.clicked = False

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            return ""

        def click(self):
            self.clicked = True
            self.text = "Applied"

    class DummyDriver:
        def __init__(self):
            self.current_window_handle = "main"
            self.window_handles = ["main"]
            self.current_url = "https://www.naukri.com/mnjuser/recommendedjobs"
            self.card = DummyCard()
            self.apply_btn = DummyApplyBtn()
            self.page_source = ""
            self.switch_to = type("Switch", (), {"window": lambda *a: None})()

        def get(self, url):
            self.current_url = url

        def find_elements(self, by, val):
            if "tab-wrapper" in val or "tab-list-item" in val:
                return [DummySpan("Top Candidate")]
            if "jobTuple" in val:
                return [self.card]
            if "apply" in val.lower():
                return [self.apply_btn]
            return []

        def find_element(self, by, val):
            if "apply-button" in val:
                return self.apply_btn
            raise Exception("not found")

        def execute_script(self, script, *args):
            if "window.open" in script or (args and isinstance(args[0], DummySpan) and args[0].cls == "title"):
                self.window_handles = ["main", "tab2"]
            if args and "click" in script.lower() and hasattr(args[0], "click"):
                args[0].click()

        def close(self):
            self.window_handles = ["main"]

    driver = DummyDriver()
    config = {
        "personals": {"total_experience_years": 3.5},
        "search": {
            "min_experience": 1,
            "max_experience": 5,
            "max_experience_stretch": 1.0,
            "title_mandatory_words": ["data engineer"],
            "title_bad_words": ["QA", "Lead"],
            "locations": ["Gurgaon"],
            "fallback_locations": ["Bengaluru"],
        },
        "settings": {"pause_between_applications_sec": 0},
    }

    summary = optimize_and_apply_recommended_jobs(driver, config, max_cards_per_tab=1)
    assert summary["applied"] >= 1
    assert driver.apply_btn.clicked is True


def test_chatbot_find_drawer_button_prefers_enabled_last_and_native_chip_click():
    from chatbot_handler import find_drawer_button

    class MockBtn:
        def __init__(self, text, cls="", disabled=False):
            self.text = text
            self.cls = cls
            self.disabled = disabled

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "class":
                return self.cls
            if attr == "disabled":
                return "true" if self.disabled else None
            return ""

    class MockDrawer:
        def find_elements(self, by, val):
            return [
                MockBtn("Save", cls="sendMsg disabled", disabled=True),
                MockBtn("Save", cls="sendMsg", disabled=False),
            ]

    chosen = find_drawer_button(MockDrawer(), ["save", "send"])
    assert chosen is not None
    assert chosen.disabled is False


def test_process_nvite_inbox_real_split_pane_dom(tmp_path, monkeypatch):
    import job_applier
    import profile_booster
    from profile_booster import process_nvite_inbox

    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", str(tmp_path / "applied_jobs.csv"))
    monkeypatch.setattr(profile_booster.time, "sleep", lambda *_: None)

    class MockNode:
        def __init__(self, text="", cls=""):
            self.text = text
            self.cls = cls

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            return self.cls if attr == "class" else ""

    class MockActionBtn:
        def __init__(self, text="Apply", cls="", card_ref=None):
            self.text = text
            self.cls = cls
            self.clicked = False
            self.card_ref = card_ref

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            return self.cls if attr == "class" else ""

        def click(self):
            self.clicked = True
            self.text = "Applied"
            self.cls = "applied-btn"
            if self.card_ref is not None:
                self.card_ref.applied = True

    class MockSplitInboxCard:
        def __init__(self, mailid, title, company, exp, loc, applied=False, driver_ref=None):
            self.mailid = mailid
            self.title = title
            self.company = company
            self.exp = exp
            self.loc = loc
            self.applied = applied
            self.driver_ref = driver_ref
            self.action_btn = MockActionBtn(
                text="Applied" if applied else "Apply",
                cls="applied-btn" if applied else "apply-btn",
                card_ref=self,
            )

        @property
        def text(self):
            parts = [self.title, self.loc, self.exp, self.company]
            if self.applied:
                parts.append("Applied")
            return "\n".join(parts)

        def is_displayed(self):
            return True

        def get_attribute(self, attr):
            if attr == "data-mailid":
                return self.mailid
            if attr == "class":
                return "card inbox-company-card"
            return ""

        def click(self):
            if self.driver_ref is not None:
                self.driver_ref.selected_card = self

        def find_elements(self, by, val):
            if "tags-wrap" in val:
                return [MockNode("Applied")] if self.applied else []
            if "comp-name" in val:
                return [MockNode(self.company)]
            if "title" in val:
                return [MockNode(self.title)]
            if "loc" in val:
                return [MockNode(self.loc)]
            return []

    class MockSplitPaneDriver:
        def __init__(self):
            self.current_url = "https://www.naukri.com/mnjuser/inbox"
            self.current_window_handle = "main"
            self.window_handles = ["main"]
            self.page_source = ""
            self.cards = [
                MockSplitInboxCard("mail_shl", "Senior Data Engineer", "SHL", "4 - 7 Years", "Gurugram", applied=True, driver_ref=self),
                MockSplitInboxCard("mail_dig", "Databricks Data Engineer", "Diggibyte Technologies", "3 - 5 Years", "Bengaluru", applied=False, driver_ref=self),
                MockSplitInboxCard("mail_hcl", "Data Engineer", "HCLTech", "6 - 11 Years", "Hyderabad", applied=False, driver_ref=self),
                MockSplitInboxCard("mail_ai", "AI Engineer - Claude", "Datazymes Analytics", "2 - 4 Years", "Bengaluru", applied=False, driver_ref=self),
            ]
            self.selected_card = self.cards[0]

        def get(self, url):
            self.current_url = url

        def find_elements(self, by, val):
            if "inbox-company-card" in val:
                return self.cards
            if "job-head-section" in val and "action-buttons" in val:
                return [self.selected_card.action_btn]
            if "job-head-section" in val and "title" in val:
                return [MockNode(self.selected_card.title)]
            if "job-head-section" in val and "company-name" in val:
                return [MockNode(self.selected_card.company)]
            if "apply" in val.lower() and not self.selected_card.applied:
                return [self.selected_card.action_btn]
            return []

        def find_element(self, by, val):
            raise Exception("no id")

        def execute_script(self, script, *args):
            if args and "click" in script.lower() and hasattr(args[0], "click"):
                args[0].click()

    driver = MockSplitPaneDriver()
    config = {
        "personals": {"total_experience_years": 3.5},
        "search": {
            "min_experience": 1,
            "max_experience": 5,
            "max_experience_stretch": 1.0,
            "title_mandatory_words": ["data engineer", "databricks"],
            "title_bad_words": ["QA", "Lead", "Data Scientist"],
            "locations": ["Gurgaon", "Noida"],
        },
        "settings": {"pause_between_applications_sec": 0},
    }

    applied_list = []
    count = process_nvite_inbox(driver, config=config, applied_in_run=applied_list)
    assert count == 2
    assert driver.cards[0].action_btn.clicked is False  # Already applied SHL skipped
    assert driver.cards[1].action_btn.clicked is True   # Diggibyte applied
    assert driver.cards[2].action_btn.clicked is True   # HCLTech 6-11 Yrs applied (exp exception)
    assert driver.cards[3].action_btn.clicked is False  # AI Engineer - Claude skipped
    assert {j["company"] for j in applied_list} == {"Diggibyte Technologies", "HCLTech"}












