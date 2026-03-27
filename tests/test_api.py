"""
Backend API tests for Pana South Paws
Tests: auth, products, services, blog, cart, orders, admin dashboard
"""
import pytest
import requests
import os

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")

# ── Fixtures ────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def api():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s

@pytest.fixture(scope="session")
def admin_token(api):
    r = api.post(f"{BASE_URL}/api/auth/login", json={"email": "admin@panasouthpaws.com", "password": "Admin@123"})
    if r.status_code == 200:
        return r.json()["token"]
    pytest.skip("Admin login failed")

@pytest.fixture(scope="session")
def admin_client(api, admin_token):
    api.headers.update({"Authorization": f"Bearer {admin_token}"})
    return api

# ── Health ───────────────────────────────────────────────────────────────────────

def test_health(api):
    r = api.get(f"{BASE_URL}/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

# ── Auth ─────────────────────────────────────────────────────────────────────────

def test_admin_login(api):
    r = api.post(f"{BASE_URL}/api/auth/login", json={"email": "admin@panasouthpaws.com", "password": "Admin@123"})
    assert r.status_code == 200
    data = r.json()
    assert "token" in data
    assert data["user"]["role"] == "admin"

def test_login_invalid(api):
    r = api.post(f"{BASE_URL}/api/auth/login", json={"email": "bad@test.com", "password": "wrong"})
    assert r.status_code == 401

def test_get_me(admin_client):
    r = admin_client.get(f"{BASE_URL}/api/auth/me")
    assert r.status_code == 200
    assert "email" in r.json()

# ── Home ─────────────────────────────────────────────────────────────────────────

def test_home_data(api):
    r = api.get(f"{BASE_URL}/api/home")
    assert r.status_code == 200
    data = r.json()
    assert "featuredServices" in data
    assert "featuredProducts" in data
    assert "reviews" in data
    assert "latestBlogs" in data

# ── Products ─────────────────────────────────────────────────────────────────────

def test_get_products(api):
    r = api.get(f"{BASE_URL}/api/products")
    assert r.status_code == 200
    data = r.json()
    assert "products" in data
    assert data["total"] > 0

def test_get_products_filtered(api):
    r = api.get(f"{BASE_URL}/api/products?category=Pet+Food")
    assert r.status_code == 200

def test_get_product_categories(api):
    r = api.get(f"{BASE_URL}/api/products/categories")
    assert r.status_code == 200
    assert "categories" in r.json()

def test_get_product_by_id(api):
    # Get a product first
    products = api.get(f"{BASE_URL}/api/products").json()["products"]
    if not products:
        pytest.skip("No products")
    pid = products[0]["id"]
    r = api.get(f"{BASE_URL}/api/products/{pid}")
    assert r.status_code == 200
    assert r.json()["id"] == pid

# ── Services ─────────────────────────────────────────────────────────────────────

def test_get_services(api):
    r = api.get(f"{BASE_URL}/api/services")
    assert r.status_code == 200
    data = r.json()
    assert "services" in data
    assert len(data["services"]) >= 6

# ── Blog ─────────────────────────────────────────────────────────────────────────

def test_get_blogs(api):
    r = api.get(f"{BASE_URL}/api/blog")
    assert r.status_code == 200
    data = r.json()
    assert "blogs" in data
    assert len(data["blogs"]) >= 3

def test_get_blog_by_slug(api):
    r = api.get(f"{BASE_URL}/api/blog/top-5-tips-grooming-dog-home")
    assert r.status_code == 200

# ── Reviews ─────────────────────────────────────────────────────────────────────

def test_get_reviews(api):
    r = api.get(f"{BASE_URL}/api/reviews")
    assert r.status_code == 200
    assert "reviews" in r.json()

# ── Admin Dashboard ──────────────────────────────────────────────────────────────

def test_admin_dashboard(admin_client):
    r = admin_client.get(f"{BASE_URL}/api/admin/dashboard")
    assert r.status_code == 200
    data = r.json()
    assert "stats" in data
    assert "totalProducts" in data["stats"]
    assert "totalOrders" in data["stats"]

def test_admin_products_list(admin_client):
    r = admin_client.get(f"{BASE_URL}/api/products")
    assert r.status_code == 200
    assert r.json()["total"] > 0

def test_admin_customers(admin_client):
    r = admin_client.get(f"{BASE_URL}/api/admin/customers")
    assert r.status_code == 200
    assert "customers" in r.json()

# ── Cart (requires auth) ──────────────────────────────────────────────────────────

def test_get_cart(admin_client):
    r = admin_client.get(f"{BASE_URL}/api/cart")
    assert r.status_code == 200
    assert "items" in r.json()

def test_add_to_cart(admin_client):
    products = admin_client.get(f"{BASE_URL}/api/products").json()["products"]
    if not products:
        pytest.skip("No products")
    pid = products[0]["id"]
    r = admin_client.post(f"{BASE_URL}/api/cart", json={"productId": pid, "quantity": 1})
    assert r.status_code == 200

# ── Payment Mock ─────────────────────────────────────────────────────────────────

def test_create_payment_order(admin_client):
    r = admin_client.post(f"{BASE_URL}/api/payment/create-order", json={"amount": 100, "currency": "INR"})
    assert r.status_code == 200
    data = r.json()
    assert "orderId" in data
    assert data["orderId"].startswith("order_")

# ── Settings ──────────────────────────────────────────────────────────────────────

def test_get_contact_settings(api):
    r = api.get(f"{BASE_URL}/api/settings/contact")
    assert r.status_code == 200
    data = r.json()
    assert "phones" in data
    assert "email" in data
