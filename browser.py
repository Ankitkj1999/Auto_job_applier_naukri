import os
import sys
import time
import random
import logging
import glob
import shutil
import subprocess
import re
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

logger = logging.getLogger("NaukriBot")


def cleanup_stale_profile_locks(profile_dir: str) -> bool:
    """
    Cleans up stale Chrome singleton lock files (SingletonLock, SingletonSocket, SingletonCookie)
    if the owning process is no longer running. This prevents Chrome from hanging on startup
    after a previous unexpected termination (e.g. SIGINT / power off / kill).
    """
    expanded = os.path.expanduser(profile_dir)
    lock_file = os.path.join(expanded, "SingletonLock")
    if not (os.path.exists(lock_file) or os.path.islink(lock_file)):
        return False

    is_stale = False
    try:
        if os.path.islink(lock_file):
            target = os.readlink(lock_file)
            parts = target.rsplit("-", 1)
            if len(parts) == 2 and parts[1].isdigit():
                pid = int(parts[1])
                try:
                    os.kill(pid, 0)
                    # Check if the process is actually Chrome
                    cmdline_path = f"/proc/{pid}/cmdline"
                    if os.path.exists(cmdline_path):
                        with open(cmdline_path, "rb") as f:
                            cmd = f.read().decode("utf-8", errors="ignore").lower()
                            if "chrome" not in cmd:
                                is_stale = True
                    else:
                        is_stale = True
                except ProcessLookupError:
                    is_stale = True
            else:
                is_stale = True
        else:
            is_stale = True
    except Exception as e:
        logger.debug(f"Error checking SingletonLock: {e}")
        is_stale = True

    if is_stale:
        # Also clean dead domain socket if linked
        socket_file = os.path.join(expanded, "SingletonSocket")
        if os.path.islink(socket_file):
            try:
                sock_target = os.readlink(socket_file)
                if os.path.exists(sock_target) or os.path.islink(sock_target):
                    os.unlink(sock_target)
            except Exception:
                pass
        for fname in ["SingletonLock", "SingletonSocket", "SingletonCookie", "lockfile"]:
            fpath = os.path.join(expanded, fname)
            try:
                if os.path.islink(fpath) or os.path.exists(fpath):
                    os.unlink(fpath)
            except OSError:
                pass
        return True
    return False


def cleanup_stale_selenium_locks() -> None:
    """
    Checks for stale or abandoned sm.lock files created by Selenium Manager
    in ~/.cache/selenium/chromedriver/linux64/*/sm.lock.
    If a lock is held by a dead process or a stopped process (e.g. paused with Ctrl+Z),
    it unblocks or removes it.
    """
    try:
        lock_pattern = os.path.expanduser("~/.cache/selenium/chromedriver/linux64/*/sm.lock")
        for lock_path in glob.glob(lock_pattern):
            res = subprocess.run(["pgrep", "-f", "selenium-manager"], capture_output=True, text=True, timeout=2)
            running_pids = [int(p) for p in res.stdout.strip().split() if p.isdigit()]
            if not running_pids:
                try:
                    os.unlink(lock_path)
                    logger.info(f"Removed abandoned Selenium Manager lock: {lock_path}")
                except OSError:
                    pass
            else:
                for spid in running_pids:
                    stat_file = f"/proc/{spid}/stat"
                    if os.path.exists(stat_file):
                        try:
                            with open(stat_file, "r") as f:
                                state = f.read().split()[2]
                            if state == "T":
                                logger.warning(
                                    f"Detected stopped background process (PID {spid}) holding Selenium lock. "
                                    f"Sending SIGCONT to unblock..."
                                )
                                os.kill(spid, 18)  # signal.SIGCONT
                        except Exception:
                            pass
    except Exception:
        pass


def get_installed_chrome_major_version() -> tuple[str | None, str | None]:
    """Detects the installed Google Chrome or Chromium major version."""
    chrome_bins = [
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "/opt/google/chrome/google-chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
    ]
    for cmd in chrome_bins:
        bin_path = shutil.which(cmd) if not os.path.isabs(cmd) else cmd
        if bin_path and os.path.isfile(bin_path) and os.access(bin_path, os.X_OK):
            try:
                res = subprocess.run([bin_path, "--version"], capture_output=True, text=True, timeout=2)
                if res.returncode == 0:
                    match = re.search(r"(\d+)\.\d+\.\d+", res.stdout)
                    if match:
                        return match.group(1), res.stdout.strip()
            except Exception:
                pass
    return None, None


def find_best_chromedriver() -> tuple[str | None, str | None]:
    """
    Finds a local, matching ChromeDriver binary from PATH, Selenium cache,
    or WebDriverManager cache. This allows instant (<0.5s) launch without
    relying on Selenium Manager network calls or sm.lock locks.
    """
    major_ver, full_ver = get_installed_chrome_major_version()

    candidates = []
    which_driver = shutil.which("chromedriver")
    if which_driver:
        candidates.append(which_driver)

    cache_pattern = os.path.expanduser("~/.cache/selenium/chromedriver/linux64/*/chromedriver")
    candidates.extend(glob.glob(cache_pattern))

    wdm_pattern = os.path.expanduser("~/.wdm/drivers/chromedriver/linux64/*/chromedriver-linux64/chromedriver")
    candidates.extend(glob.glob(wdm_pattern))

    def sort_key(p: str):
        has_major = bool(major_ver and major_ver in p)
        mtime = os.path.getmtime(p) if os.path.exists(p) else 0
        return (1 if has_major else 0, mtime)

    candidates.sort(key=sort_key, reverse=True)

    for c in candidates:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            try:
                res = subprocess.run([c, "--version"], capture_output=True, text=True, timeout=2)
                if res.returncode == 0:
                    return c, res.stdout.strip()
            except Exception:
                pass
    return None, None


def get_chrome_driver(profile_dir: str = "~/.naukri-bot-profile", headless: bool = False) -> webdriver.Chrome:
    """
    Initializes a Chrome browser instance with a dedicated user data directory
    and anti-detection settings.
    """
    expanded_profile = os.path.expanduser(profile_dir)
    os.makedirs(expanded_profile, exist_ok=True)

    # 1. Clean up stale profile locks from previous crashes/interrupts
    if cleanup_stale_profile_locks(expanded_profile):
        logger.info("Cleaned up stale Chrome profile lock from previous session.")

    # 2. Clean up any stale or blocked Selenium Manager locks
    cleanup_stale_selenium_locks()

    options = Options()
    options.add_argument(f"--user-data-dir={expanded_profile}")
    options.add_argument("--profile-directory=Default")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-notifications")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    user_agent = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )
    options.add_argument(f"user-agent={user_agent}")

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
    else:
        options.add_argument("--start-maximized")

    # Set page load strategy to 'eager' so navigation returns as soon as DOMContentLoaded fires
    # instead of hanging indefinitely on slow analytics, trackers, or ad scripts
    options.page_load_strategy = "eager"
    # Auto-dismiss unexpected JavaScript prompts/alerts to prevent automation freezes
    options.set_capability("unhandledPromptBehavior", "dismiss")

    # Fast Launch Strategy:
    # First attempt: Use local cached driver directly to bypass selenium-manager entirely (<0.5s launch)
    driver = None
    local_driver_path, driver_ver = find_best_chromedriver()
    if local_driver_path:
        try:
            logger.info(f"Launching Chrome via local ChromeDriver: {local_driver_path} ({driver_ver})...")
            service = Service(executable_path=local_driver_path)
            driver = webdriver.Chrome(service=service, options=options)
        except Exception as e:
            logger.warning(f"Direct launch with local driver failed ({e}), falling back...")
            driver = None

    if driver is None:
        # Fallback 1: Native Selenium Chrome launch with SE_OFFLINE
        try:
            os.environ.setdefault("SE_OFFLINE", "true")
            driver = webdriver.Chrome(options=options)
        except Exception:
            os.environ.pop("SE_OFFLINE", None)
            try:
                driver = webdriver.Chrome(options=options)
            except Exception as e:
                logger.warning(f"Native Chrome launch failed ({e}), falling back to ChromeDriverManager...")
                service = Service(ChromeDriverManager().install())
                driver = webdriver.Chrome(service=service, options=options)

    # Set explicit page load timeout to prevent indefinite hangs
    driver.set_page_load_timeout(45)

    # Remove navigator.webdriver flag
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
    )

    return driver


def wait_for_cloudflare(driver: webdriver.Chrome, timeout: int = 120) -> bool:
    """
    Detects Cloudflare Turnstile / verification challenge.
    Pauses, alerts the user, and waits until the challenge is solved or disappears.
    """
    def is_cf_active():
        try:
            title = (driver.title or "").lower()
            if any(t in title for t in ["just a moment", "attention required", "security check", "challenge"]):
                return True
            cf_elements = driver.find_elements(
                By.XPATH,
                "//iframe[contains(@src, 'cloudflare') or contains(@src, 'turnstile') or contains(@src, 'challenge')] | "
                "//div[@id='challenge-stage' or @id='challenge-running'] | "
                "//div[contains(@class, 'cf-turnstile')] | "
                "//div[@id='turnstile-wrapper'] | "
                "//span[contains(text(), 'Verify you are human')]"
            )
            if cf_elements and any(e.is_displayed() for e in cf_elements):
                return True
        except Exception:
            pass
        return False

    if not is_cf_active():
        return True

    logger.warning("\n" + "=" * 70)
    logger.warning(">>> SECURITY VERIFICATION / CLOUDFLARE DETECTED <<<")
    logger.warning("Please check the Chrome window and complete verification ('Verify you are human').")
    logger.warning(f"The bot is waiting up to {timeout} seconds for the challenge to pass...")
    logger.warning("=" * 70 + "\n")

    start = time.time()
    while time.time() - start < timeout:
        time.sleep(2)
        if not is_cf_active():
            time.sleep(2)
            logger.info("✓ Verification passed! Resuming...")
            return True

    logger.error("Security verification timed out.")
    return False


def is_logged_in(driver: webdriver.Chrome) -> bool:
    """Checks whether the browser currently has an active Naukri session."""
    driver.get("https://www.naukri.com/mnjuser/profile")
    wait_for_cloudflare(driver)
    time.sleep(2)
    current_url = driver.current_url.lower()
    if "nlogin" in current_url or "login" in current_url:
        return False
    # Check for profile elements
    try:
        driver.find_element(By.XPATH, "//div[contains(@class, 'user-profile') or contains(@class, 'profile-layer') or contains(@class, 'fullname')]")
        return True
    except Exception:
        # Check if URL stayed on profile or homepage
        return "mnjuser" in current_url or "mynaukri" in current_url


def ensure_login(driver: webdriver.Chrome) -> None:
    """
    Checks login status; if not logged in, opens the login page and
    waits for the user to complete OTP/password login once.
    """
    if is_logged_in(driver):
        logger.info("✓ Already logged in to Naukri!")
        return

    logger.warning("! Not logged in to Naukri.")
    logger.info("Opening Naukri login page. Please log in (with OTP, Password, or Google)...")
    driver.get("https://www.naukri.com/nlogin/login")
    wait_for_cloudflare(driver)

    # Wait up to 300 seconds for the user to complete manual login
    print("\n" + "=" * 70)
    print(">>> PLEASE LOG IN TO NAUKRI IN THE BROWSER WINDOW <<<")
    print("Complete your login (Password / OTP / Google).")
    print("Once logged in, your session is saved in ~/.naukri-bot-profile permanently!")
    print("=" * 70 + "\n")

    max_wait = 300
    start_time = time.time()
    while time.time() - start_time < max_wait:
        time.sleep(3)
        current = driver.current_url.lower()
        if "mnjuser" in current or ("nlogin" not in current and "login" not in current and "naukri.com" in current):
            try:
                driver.get("https://www.naukri.com/mnjuser/profile")
                time.sleep(3)
                if is_logged_in(driver):
                    logger.info("✓ Login successfully detected and verified!")
                    return
            except Exception:
                pass

    raise TimeoutError("Login wait timed out. Please run the script again and complete login.")


def human_dwell(min_sec: float = 2.0, max_sec: float = 5.0, message: str = ""):
    """Simulates realistic human reading or thinking pauses."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    delay = round(random.uniform(min_sec, max_sec), 2)
    if message:
        logger.debug(f"{message} (dwelling {delay}s)")
    time.sleep(delay)


def human_scroll(driver, distance: int = 300, steps: int = 3):
    """Smoothly scrolls page in fractional steps to simulate human trackpad or mouse wheel."""
    if not driver:
        return
    if os.environ.get("PYTEST_CURRENT_TEST"):
        try:
            driver.execute_script(f"window.scrollBy(0, {distance});")
        except Exception:
            pass
        return

    step_dist = distance / max(1, steps)
    for _ in range(steps):
        try:
            driver.execute_script(f"window.scrollBy({{top: {step_dist}, behavior: 'smooth'}});")
            time.sleep(random.uniform(0.15, 0.35))
        except Exception:
            break


def human_click(driver, element, pause_before: float = None, pause_after: float = None) -> bool:
    """
    Simulates a human-like mouse interaction:
    1. Smoothly scrolls the element into view.
    2. Pauses naturally as a user aiming their cursor.
    3. Uses native ActionChains to hover and click (trusted pointer event).
    4. Falls back to element.click() and driver.execute_script if obstructed.
    5. Pauses after clicking to simulate user observing the action's result.
    """
    is_test = bool(os.environ.get("PYTEST_CURRENT_TEST"))
    if pause_before is None:
        pause_before = 0.01 if is_test else random.uniform(0.5, 1.2)
    if pause_after is None:
        pause_after = 0.01 if is_test else random.uniform(0.8, 1.8)

    try:
        driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'smooth'});", element)
    except Exception:
        pass

    if pause_before > 0:
        time.sleep(pause_before)

    clicked = False
    try:
        from selenium.webdriver.common.action_chains import ActionChains
        ActionChains(driver).move_to_element(element).pause(0.01 if is_test else random.uniform(0.2, 0.4)).click().perform()
        clicked = True
    except Exception:
        try:
            element.click()
            clicked = True
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", element)
                clicked = True
            except Exception:
                pass

    if pause_after > 0:
        time.sleep(pause_after)

    return clicked


def human_type_into_element(driver, element, text: str, clear_first: bool = True) -> bool:
    """
    Types text into an input or textarea element with human-like typing cadence,
    natural inter-key latencies, pauses at spaces and punctuation, and dispatches
    appropriate browser events to ensure React / form state recognition without instant pasting.
    """
    is_test = bool(os.environ.get("PYTEST_CURRENT_TEST"))
    from selenium.webdriver.common.keys import Keys

    # Focus element
    try:
        from selenium.webdriver.common.action_chains import ActionChains
        ActionChains(driver).move_to_element(element).click().perform()
    except Exception:
        try:
            element.click()
        except Exception:
            pass

    if not is_test:
        time.sleep(random.uniform(0.3, 0.7))

    # Clear existing content if requested
    if clear_first:
        try:
            element.send_keys(Keys.CONTROL + "a")
            if not is_test:
                time.sleep(random.uniform(0.15, 0.3))
            element.send_keys(Keys.BACKSPACE)
            if not is_test:
                time.sleep(random.uniform(0.2, 0.4))
        except Exception:
            pass
        # Ensure React controlled inputs/textareas are truly empty before typing
        try:
            element.clear()
        except Exception:
            pass
        try:
            driver.execute_script("""
                var el = arguments[0];
                if (el && el.value) {
                    var proto = el.tagName === 'TEXTAREA'
                        ? window.HTMLTextAreaElement.prototype
                        : window.HTMLInputElement.prototype;
                    var desc = Object.getOwnPropertyDescriptor(proto, 'value');
                    if (desc && desc.set) { desc.set.call(el, ''); } else { el.value = ''; }
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }
            """, element)
        except Exception:
            pass

    if is_test:
        try:
            element.send_keys(text)
        except Exception:
            pass
    else:
        # Realistic human typing cadence
        for idx, char in enumerate(text):
            try:
                element.send_keys(char)
            except Exception:
                break

            delay = random.uniform(0.025, 0.075)
            if char in " \t":
                delay = random.uniform(0.08, 0.18)
            elif char in ",.;:-/|":
                delay = random.uniform(0.18, 0.38)

            # Micro-hesitation every ~35-45 characters
            if idx > 0 and idx % random.randint(32, 48) == 0:
                delay += random.uniform(0.25, 0.50)

            time.sleep(delay)

    # Dispatch React / Vue synthetic change events to ensure state sync
    try:
        driver.execute_script("""
            var el = arguments[0];
            var val = arguments[1];
            if (el && el.value !== val) {
                var proto = el.tagName === 'TEXTAREA'
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                var desc = Object.getOwnPropertyDescriptor(proto, 'value');
                if (desc && desc.set) { desc.set.call(el, val); } else { el.value = val; }
            }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        """, element, text)
    except Exception:
        pass

    # Human proofreading pause after typing
    if not is_test:
        time.sleep(random.uniform(2.0, 3.8))

    return True

