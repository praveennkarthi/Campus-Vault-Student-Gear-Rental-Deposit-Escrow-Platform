import os
import unittest
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from accounts.models import StudentProfile
from catalog.models import Item
from ledger.services import get_or_create_student_wallet, topup_student_wallet

User = get_user_model()


@unittest.skipUnless(
    os.environ.get("RUN_SELENIUM") == "1",
    "Set RUN_SELENIUM=1 to execute Selenium WebDriver E2E browser tests.",
)
class CampusVaultSeleniumE2ETest(StaticLiveServerTestCase):
    """End-to-end Chrome test verifying catalog, JS quote preview, booking, and audit UI."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        cls.driver = webdriver.Chrome(options=options)
        cls.driver.implicitly_wait(5)

    @classmethod
    def tearDownClass(cls):
        cls.driver.quit()
        super().tearDownClass()

    def test_student_books_item_and_verifies_ledger_audit(self):
        owner = User.objects.create_user(username="e2e_owner", password="Password@123")
        renter = User.objects.create_user(username="e2e_renter", password="Password@123")
        StudentProfile.objects.create(user=owner, college_id="24CSE001")
        StudentProfile.objects.create(user=renter, college_id="24CSE002")
        get_or_create_student_wallet(owner)
        topup_student_wallet(
            user=renter,
            amount=Decimal("2000.00"),
            idempotency_key="e2e-topup-renter",
        )
        item = Item.objects.create(
            owner=owner,
            title="Selenium Test DSLR Camera",
            category=Item.Category.CAMERA,
            department=Item.Department.ALL,
            description="E2E test camera listing",
            daily_rate=Decimal("150.00"),
            security_deposit=Decimal("500.00"),
            pickup_location="Main Block",
        )

        self.driver.get(f"{self.live_server_url}/accounts/login/")
        self.driver.find_element(By.ID, "id_username").send_keys("e2e_renter")
        self.driver.find_element(By.ID, "id_password").send_keys("Password@123")
        self.driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()

        self.driver.get(f"{self.live_server_url}/items/{item.pk}/")
        today = timezone.localdate()
        self.driver.find_element(By.ID, "id_start_date").send_keys(today.isoformat())
        self.driver.find_element(By.ID, "id_end_date").send_keys(
            (today + timedelta(days=1)).isoformat()
        )
        WebDriverWait(self.driver, 5).until(
            EC.text_to_be_present_in_element((By.ID, "booking-preview-box"), "₹800.00")
        )
        self.driver.find_element(By.ID, "booking-submit-btn").click()

        WebDriverWait(self.driver, 5).until(
            EC.presence_of_element_located((By.CLASS_NAME, "otp-box"))
        )
        self.driver.get(f"{self.live_server_url}/ledger/audit/")
        self.assertIn("ALL INVARIANTS VERIFIED", self.driver.page_source)
