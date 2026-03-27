import os
import time
import json
import hashlib
import random
import string
import certifi
import razorpay
import hmac
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Any, Dict
from bson import ObjectId

import cloudinary
import cloudinary.uploader
import cloudinary.utils

from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Query, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, BeforeValidator, EmailStr
from typing import Annotated
import pymongo
from pymongo import MongoClient
import jwt
import bcrypt
from dotenv import load_dotenv

load_dotenv()

# ─── Config ────────────────────────────────────────────────────────────────────
MONGO_URL = os.environ.get("MONGO_URL")
DB_NAME = os.environ.get("DB_NAME", "pana_south_paws")
JWT_SECRET = os.environ.get("JWT_SECRET", "pana_south_paws_secret")
JWT_EXPIRE_HOURS = 24 * 7  # 7 days

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)

# Razorpay configuration
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
razorpay_client = None
if RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
    razorpay_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))

# Simple in-memory cache (fallback for Redis)
_cache: Dict[str, Any] = {}
_cache_ttl: Dict[str, float] = {}

def cache_get(key: str):
    if key in _cache and _cache_ttl.get(key, 0) > time.time():
        return _cache[key]
    return None

def cache_set(key: str, value: Any, ttl: int = 300):
    _cache[key] = value
    _cache_ttl[key] = time.time() + ttl

def cache_delete_pattern(pattern: str):
    keys = [k for k in _cache if pattern in k]
    for k in keys:
        _cache.pop(k, None)
        _cache_ttl.pop(k, None)

# ─── MongoDB ────────────────────────────────────────────────────────────────────
# Use certifi for SSL certificate verification with MongoDB Atlas
if MONGO_URL and "mongodb+srv" in MONGO_URL:
    client = MongoClient(MONGO_URL, tlsCAFile=certifi.where())
else:
    client = MongoClient(MONGO_URL)
db = client[DB_NAME]

users_col = db["users"]
products_col = db["products"]
services_col = db["services"]
bookings_col = db["bookings"]
orders_col = db["orders"]
carts_col = db["carts"]
blogs_col = db["blogs"]
reviews_col = db["reviews"]
hero_col = db["hero_banners"]
categories_col = db["categories"]
wishlists_col = db["wishlists"]
settings_col = db["settings"]

# Indexes
users_col.create_index("email", unique=True)
products_col.create_index([("title", "text"), ("description", "text"), ("brand", "text")])
products_col.create_index("slug", unique=True, sparse=True)
blogs_col.create_index("slug", unique=True, sparse=True)

# ─── Pydantic Models ────────────────────────────────────────────────────────────
PyObjectId = Annotated[str, BeforeValidator(str)]

def doc_to_dict(doc):
    if doc is None:
        return None
    d = dict(doc)
    if "_id" in d:
        d["id"] = str(d.pop("_id"))
    for k, v in d.items():
        if isinstance(v, ObjectId):
            d[k] = str(v)
        elif isinstance(v, datetime):
            d[k] = v.isoformat()
        elif isinstance(v, list):
            d[k] = [str(i) if isinstance(i, ObjectId) else i for i in v]
    return d

def docs_to_list(docs):
    return [doc_to_dict(d) for d in docs]

# ─── JWT Utilities ──────────────────────────────────────────────────────────────
security = HTTPBearer(auto_error=False)

def create_token(user_id: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def verify_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = verify_token(credentials.credentials)
    user = users_col.find_one({"_id": ObjectId(payload["sub"])})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return doc_to_dict(user)

def get_optional_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials:
        return None
    try:
        payload = verify_token(credentials.credentials)
        user = users_col.find_one({"_id": ObjectId(payload["sub"])})
        return doc_to_dict(user) if user else None
    except Exception:
        return None

def require_admin(user = Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

def check_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())

def generate_slug(text: str) -> str:
    return "-".join(text.lower().split())

def generate_order_number() -> str:
    return "PSP" + "".join(random.choices(string.digits, k=8))

def generate_product_code() -> str:
    return "P" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))

# ─── FastAPI App ─────────────────────────────────────────────────────────────────
app = FastAPI(title="Pana South Paws API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Auth Routes ─────────────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    phone: Optional[str] = None

class LoginRequest(BaseModel):
    email: str
    password: str

class UpdateProfileRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None

class AddressModel(BaseModel):
    label: Optional[str] = "Home"
    name: str
    phone: str
    addressLine1: str
    addressLine2: Optional[str] = None
    city: str
    state: str
    pincode: str
    isDefault: Optional[bool] = False

@app.post("/api/auth/register")
def register(req: RegisterRequest):
    if users_col.find_one({"email": req.email.lower()}):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = {
        "name": req.name,
        "email": req.email.lower(),
        "password": hash_password(req.password),
        "phone": req.phone,
        "role": "user",
        "addresses": [],
        "createdAt": datetime.now(timezone.utc)
    }
    result = users_col.insert_one(user)
    token = create_token(str(result.inserted_id), "user")
    user["id"] = str(result.inserted_id)
    user.pop("password", None)
    return {"token": token, "user": doc_to_dict(user)}

@app.post("/api/auth/login")
def login(req: LoginRequest):
    user = users_col.find_one({"email": req.email.lower()})
    if not user or not check_password(req.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_token(str(user["_id"]), user.get("role", "user"))
    u = doc_to_dict(user)
    u.pop("password", None)
    return {"token": token, "user": u}

@app.get("/api/auth/me")
def get_me(user = Depends(get_current_user)):
    u = dict(user)
    u.pop("password", None)
    return u

@app.put("/api/auth/profile")
def update_profile(req: UpdateProfileRequest, user = Depends(get_current_user)):
    update = {}
    if req.name: update["name"] = req.name
    if req.phone: update["phone"] = req.phone
    users_col.update_one({"_id": ObjectId(user["id"])}, {"$set": update})
    u = doc_to_dict(users_col.find_one({"_id": ObjectId(user["id"])}))
    u.pop("password", None)
    return u

@app.post("/api/auth/address")
def add_address(addr: AddressModel, user = Depends(get_current_user)):
    address = addr.dict()
    address["id"] = str(ObjectId())
    if addr.isDefault:
        users_col.update_one({"_id": ObjectId(user["id"])}, {"$set": {"addresses.$[].isDefault": False}})
    users_col.update_one({"_id": ObjectId(user["id"])}, {"$push": {"addresses": address}})
    u = doc_to_dict(users_col.find_one({"_id": ObjectId(user["id"])}))
    u.pop("password", None)
    return u

@app.delete("/api/auth/address/{address_id}")
def delete_address(address_id: str, user = Depends(get_current_user)):
    users_col.update_one({"_id": ObjectId(user["id"])}, {"$pull": {"addresses": {"id": address_id}}})
    u = doc_to_dict(users_col.find_one({"_id": ObjectId(user["id"])}))
    u.pop("password", None)
    return u

# ─── Products Routes ─────────────────────────────────────────────────────────────
class ProductCreate(BaseModel):
    title: str
    description: str
    category: str
    subcategory: Optional[str] = None
    brand: str
    petType: List[str] = []
    price: float
    discountPrice: Optional[float] = None
    stock: int = 0
    images: List[str] = []
    ingredients: Optional[str] = None
    benefits: Optional[str] = None
    usage: Optional[str] = None
    isFeatured: Optional[bool] = False
    ageGroup: Optional[str] = None
    healthConcern: Optional[str] = None
    weight: Optional[str] = None
    isActive: Optional[bool] = True

@app.get("/api/products")
def get_products(
    page: int = 1, limit: int = 12,
    search: Optional[str] = None,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    petType: Optional[str] = None,
    minPrice: Optional[float] = None,
    maxPrice: Optional[float] = None,
    sortBy: Optional[str] = "createdAt",
    sortOrder: Optional[str] = "desc",
    featured: Optional[bool] = None,
    ageGroup: Optional[str] = None,
    healthConcern: Optional[str] = None,
):
    cache_key = f"products:{page}:{limit}:{search}:{category}:{brand}:{petType}:{minPrice}:{maxPrice}:{sortBy}:{sortOrder}:{featured}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    query = {"isActive": True}
    if search:
        query["$text"] = {"$search": search}
    if category:
        query["category"] = category
    if brand:
        query["brand"] = brand
    if petType:
        query["petType"] = {"$in": [petType]}
    if minPrice is not None or maxPrice is not None:
        query["price"] = {}
        if minPrice is not None: query["price"]["$gte"] = minPrice
        if maxPrice is not None: query["price"]["$lte"] = maxPrice
    if featured is not None:
        query["isFeatured"] = featured
    if ageGroup:
        query["ageGroup"] = ageGroup
    if healthConcern:
        query["healthConcern"] = healthConcern

    sort_dir = pymongo.DESCENDING if sortOrder == "desc" else pymongo.ASCENDING
    sort_field = sortBy if sortBy in ["price", "createdAt", "title"] else "createdAt"

    total = products_col.count_documents(query)
    products = list(products_col.find(query).sort(sort_field, sort_dir).skip((page-1)*limit).limit(limit))
    result = {
        "products": docs_to_list(products),
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit
    }
    cache_set(cache_key, result, 300)
    return result

@app.get("/api/products/categories")
def get_product_categories():
    cats = products_col.distinct("category", {"isActive": True})
    return {"categories": cats}

@app.get("/api/products/brands")
def get_brands():
    brands = products_col.distinct("brand", {"isActive": True})
    return {"brands": brands}

@app.get("/api/products/{product_id}")
def get_product(product_id: str):
    try:
        product = products_col.find_one({"_id": ObjectId(product_id)})
    except Exception:
        product = products_col.find_one({"slug": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    p = doc_to_dict(product)
    reviews = list(reviews_col.find({"productId": product_id, "isApproved": True}).limit(20))
    p["reviews"] = docs_to_list(reviews)
    related = list(products_col.find({"category": product.get("category"), "_id": {"$ne": product["_id"]}, "isActive": True}).limit(6))
    p["relatedProducts"] = docs_to_list(related)
    return p

@app.post("/api/admin/products")
def create_product(product: ProductCreate, admin = Depends(require_admin)):
    p = product.dict()
    p["slug"] = generate_slug(product.title) + "-" + generate_product_code().lower()
    p["productCode"] = generate_product_code()
    p["createdAt"] = datetime.now(timezone.utc)
    result = products_col.insert_one(p)
    cache_delete_pattern("products:")
    return doc_to_dict(products_col.find_one({"_id": result.inserted_id}))

@app.put("/api/admin/products/{product_id}")
def update_product(product_id: str, product: ProductCreate, admin = Depends(require_admin)):
    p = product.dict()
    p["updatedAt"] = datetime.now(timezone.utc)
    products_col.update_one({"_id": ObjectId(product_id)}, {"$set": p})
    cache_delete_pattern("products:")
    return doc_to_dict(products_col.find_one({"_id": ObjectId(product_id)}))

@app.delete("/api/admin/products/{product_id}")
def delete_product(product_id: str, admin = Depends(require_admin)):
    products_col.update_one({"_id": ObjectId(product_id)}, {"$set": {"isActive": False}})
    cache_delete_pattern("products:")
    return {"message": "Product deleted"}

# ─── Services Routes ─────────────────────────────────────────────────────────────
class ServiceCreate(BaseModel):
    title: str
    description: str
    price: float
    image: Optional[str] = None
    serviceType: str
    duration: Optional[int] = 60
    petTypes: List[str] = ["Dog", "Cat"]
    features: Optional[List[str]] = []
    isFeatured: Optional[bool] = False
    isActive: Optional[bool] = True

@app.get("/api/services")
def get_services(featured: Optional[bool] = None):
    query = {"isActive": True}
    if featured is not None:
        query["isFeatured"] = featured
    services = list(services_col.find(query).sort("createdAt", pymongo.ASCENDING))
    return {"services": docs_to_list(services)}

@app.get("/api/services/{service_id}")
def get_service(service_id: str):
    try:
        service = services_col.find_one({"_id": ObjectId(service_id)})
    except Exception:
        service = services_col.find_one({"serviceType": service_id})
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    return doc_to_dict(service)

@app.post("/api/admin/services")
def create_service(service: ServiceCreate, admin = Depends(require_admin)):
    s = service.dict()
    s["createdAt"] = datetime.now(timezone.utc)
    result = services_col.insert_one(s)
    return doc_to_dict(services_col.find_one({"_id": result.inserted_id}))

@app.put("/api/admin/services/{service_id}")
def update_service(service_id: str, service: ServiceCreate, admin = Depends(require_admin)):
    s = service.dict()
    s["updatedAt"] = datetime.now(timezone.utc)
    services_col.update_one({"_id": ObjectId(service_id)}, {"$set": s})
    return doc_to_dict(services_col.find_one({"_id": ObjectId(service_id)}))

@app.delete("/api/admin/services/{service_id}")
def delete_service(service_id: str, admin = Depends(require_admin)):
    services_col.update_one({"_id": ObjectId(service_id)}, {"$set": {"isActive": False}})
    return {"message": "Service deleted"}

# ─── Bookings Routes ─────────────────────────────────────────────────────────────
class BookingCreate(BaseModel):
    serviceId: str
    serviceName: str
    petType: str
    petName: Optional[str] = None
    petBreed: Optional[str] = None
    petAge: Optional[str] = None
    date: str
    timeSlot: str
    address: dict
    amount: float
    notes: Optional[str] = None
    paymentMethod: Optional[str] = "cash"

@app.post("/api/bookings")
def create_booking(booking: BookingCreate, user = Depends(get_current_user)):
    b = booking.dict()
    b["userId"] = user["id"]
    b["userName"] = user.get("name", "")
    b["userEmail"] = user.get("email", "")
    b["status"] = "pending"
    b["bookingNumber"] = "BK" + "".join(random.choices(string.digits, k=8))
    b["createdAt"] = datetime.now(timezone.utc)
    result = bookings_col.insert_one(b)
    return doc_to_dict(bookings_col.find_one({"_id": result.inserted_id}))

@app.get("/api/bookings/my")
def get_my_bookings(user = Depends(get_current_user)):
    bookings = list(bookings_col.find({"userId": user["id"]}).sort("createdAt", pymongo.DESCENDING))
    return {"bookings": docs_to_list(bookings)}

@app.get("/api/admin/bookings")
def get_all_bookings(
    page: int = 1, limit: int = 20,
    status: Optional[str] = None,
    admin = Depends(require_admin)
):
    query = {}
    if status:
        query["status"] = status
    total = bookings_col.count_documents(query)
    bookings = list(bookings_col.find(query).sort("createdAt", pymongo.DESCENDING).skip((page-1)*limit).limit(limit))
    return {"bookings": docs_to_list(bookings), "total": total}

@app.put("/api/admin/bookings/{booking_id}")
def update_booking_status(booking_id: str, data: dict, admin = Depends(require_admin)):
    bookings_col.update_one({"_id": ObjectId(booking_id)}, {"$set": {"status": data.get("status"), "updatedAt": datetime.now(timezone.utc)}})
    return doc_to_dict(bookings_col.find_one({"_id": ObjectId(booking_id)}))

# ─── Cart Routes ─────────────────────────────────────────────────────────────────
class CartItem(BaseModel):
    productId: str
    quantity: int = 1

@app.get("/api/cart")
def get_cart(user = Depends(get_current_user)):
    cart = carts_col.find_one({"userId": user["id"]})
    if not cart:
        return {"items": [], "total": 0}
    items = cart.get("items", [])
    enriched = []
    total = 0
    for item in items:
        try:
            product = products_col.find_one({"_id": ObjectId(item["productId"])})
            if product:
                p = doc_to_dict(product)
                price = p.get("discountPrice") or p.get("price", 0)
                enriched.append({
                    "productId": item["productId"],
                    "quantity": item["quantity"],
                    "product": p,
                    "subtotal": price * item["quantity"]
                })
                total += price * item["quantity"]
        except Exception:
            pass
    return {"items": enriched, "total": total}

@app.post("/api/cart")
def add_to_cart(item: CartItem, user = Depends(get_current_user)):
    cart = carts_col.find_one({"userId": user["id"]})
    if not cart:
        carts_col.insert_one({"userId": user["id"], "items": [{"productId": item.productId, "quantity": item.quantity}]})
    else:
        items = cart.get("items", [])
        found = False
        for i in items:
            if i["productId"] == item.productId:
                i["quantity"] += item.quantity
                found = True
                break
        if not found:
            items.append({"productId": item.productId, "quantity": item.quantity})
        carts_col.update_one({"userId": user["id"]}, {"$set": {"items": items, "updatedAt": datetime.now(timezone.utc)}})
    return {"message": "Added to cart"}

@app.put("/api/cart/{product_id}")
def update_cart_item(product_id: str, data: dict, user = Depends(get_current_user)):
    cart = carts_col.find_one({"userId": user["id"]})
    if not cart:
        raise HTTPException(status_code=404, detail="Cart not found")
    items = cart.get("items", [])
    qty = data.get("quantity", 1)
    if qty <= 0:
        items = [i for i in items if i["productId"] != product_id]
    else:
        for i in items:
            if i["productId"] == product_id:
                i["quantity"] = qty
                break
    carts_col.update_one({"userId": user["id"]}, {"$set": {"items": items}})
    return {"message": "Cart updated"}

@app.delete("/api/cart/{product_id}")
def remove_from_cart(product_id: str, user = Depends(get_current_user)):
    cart = carts_col.find_one({"userId": user["id"]})
    if not cart:
        return {"message": "Cart not found"}
    items = [i for i in cart.get("items", []) if i["productId"] != product_id]
    carts_col.update_one({"userId": user["id"]}, {"$set": {"items": items}})
    return {"message": "Removed from cart"}

@app.delete("/api/cart")
def clear_cart(user = Depends(get_current_user)):
    carts_col.update_one({"userId": user["id"]}, {"$set": {"items": []}})
    return {"message": "Cart cleared"}

# ─── Wishlist Routes ─────────────────────────────────────────────────────────────
@app.get("/api/wishlist")
def get_wishlist(user = Depends(get_current_user)):
    wishlist = wishlists_col.find_one({"userId": user["id"]})
    if not wishlist:
        return {"items": []}
    items = []
    for pid in wishlist.get("productIds", []):
        try:
            product = products_col.find_one({"_id": ObjectId(pid)})
            if product:
                items.append(doc_to_dict(product))
        except Exception:
            pass
    return {"items": items}

@app.post("/api/wishlist/{product_id}")
def toggle_wishlist(product_id: str, user = Depends(get_current_user)):
    wishlist = wishlists_col.find_one({"userId": user["id"]})
    if not wishlist:
        wishlists_col.insert_one({"userId": user["id"], "productIds": [product_id]})
        return {"added": True}
    pids = wishlist.get("productIds", [])
    if product_id in pids:
        pids.remove(product_id)
        wishlists_col.update_one({"userId": user["id"]}, {"$set": {"productIds": pids}})
        return {"added": False}
    else:
        wishlists_col.update_one({"userId": user["id"]}, {"$push": {"productIds": product_id}})
        return {"added": True}

# ─── Razorpay Payment Routes ────────────────────────────────────────────────────────
class RazorpayOrderCreate(BaseModel):
    amount: float  # Amount in INR (will be converted to paise)
    currency: str = "INR"
    receipt: Optional[str] = None

@app.get("/api/payment/config")
def get_payment_config():
    """Return Razorpay key ID for frontend"""
    return {"keyId": RAZORPAY_KEY_ID, "enabled": bool(razorpay_client)}

@app.post("/api/payment/create-order")
def create_razorpay_order(data: RazorpayOrderCreate, user = Depends(get_current_user)):
    """Create a Razorpay order for payment"""
    if not razorpay_client:
        raise HTTPException(status_code=500, detail="Payment gateway not configured")
    
    try:
        # Convert INR to paise (multiply by 100)
        amount_paise = int(data.amount * 100)
        
        # Generate receipt (max 40 chars)
        receipt = data.receipt or f"rcpt_{user['id'][:8]}_{int(time.time())}"
        if len(receipt) > 40:
            receipt = receipt[:40]
        
        order_data = {
            "amount": amount_paise,
            "currency": data.currency,
            "receipt": receipt,
            "payment_capture": 1  # Auto capture payment
        }
        
        razorpay_order = razorpay_client.order.create(data=order_data)
        return {
            "orderId": razorpay_order["id"],
            "amount": razorpay_order["amount"],
            "currency": razorpay_order["currency"],
            "keyId": RAZORPAY_KEY_ID
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create payment order: {str(e)}")

class RazorpayVerify(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str

@app.post("/api/payment/verify")
def verify_razorpay_payment(data: RazorpayVerify, user = Depends(get_current_user)):
    """Verify Razorpay payment signature"""
    if not razorpay_client:
        raise HTTPException(status_code=500, detail="Payment gateway not configured")
    
    try:
        # Verify signature
        params_dict = {
            'razorpay_order_id': data.razorpay_order_id,
            'razorpay_payment_id': data.razorpay_payment_id,
            'razorpay_signature': data.razorpay_signature
        }
        
        # Razorpay signature verification
        razorpay_client.utility.verify_payment_signature(params_dict)
        
        return {
            "verified": True,
            "paymentId": data.razorpay_payment_id,
            "orderId": data.razorpay_order_id
        }
    except razorpay.errors.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Payment verification failed")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Verification error: {str(e)}")

# ─── Orders Routes ─────────────────────────────────────────────────────────────────
class OrderCreate(BaseModel):
    items: List[dict]
    address: dict
    totalAmount: float
    paymentMethod: str = "cod"
    razorpayOrderId: Optional[str] = None
    razorpayPaymentId: Optional[str] = None
    razorpaySignature: Optional[str] = None

@app.post("/api/orders")
def create_order(order: OrderCreate, user = Depends(get_current_user)):
    o = order.dict()
    o["userId"] = user["id"]
    o["userName"] = user.get("name", "")
    o["userEmail"] = user.get("email", "")
    o["orderNumber"] = generate_order_number()
    o["orderStatus"] = "placed"
    
    # Handle payment status based on payment method
    if order.paymentMethod == "cod":
        o["paymentStatus"] = "pending"
    elif order.paymentMethod in ["razorpay", "upi", "card"] and order.razorpayPaymentId:
        # Verify Razorpay payment if provided
        if razorpay_client and order.razorpayOrderId and order.razorpaySignature:
            try:
                razorpay_client.utility.verify_payment_signature({
                    'razorpay_order_id': order.razorpayOrderId,
                    'razorpay_payment_id': order.razorpayPaymentId,
                    'razorpay_signature': order.razorpaySignature
                })
                o["paymentStatus"] = "paid"
            except:
                o["paymentStatus"] = "failed"
        else:
            o["paymentStatus"] = "paid"
    else:
        o["paymentStatus"] = "pending"
    
    o["createdAt"] = datetime.now(timezone.utc)
    result = orders_col.insert_one(o)
    # Clear cart after order
    carts_col.update_one({"userId": user["id"]}, {"$set": {"items": []}})
    return doc_to_dict(orders_col.find_one({"_id": result.inserted_id}))

@app.get("/api/orders/my")
def get_my_orders(user = Depends(get_current_user)):
    orders = list(orders_col.find({"userId": user["id"]}).sort("createdAt", pymongo.DESCENDING))
    return {"orders": docs_to_list(orders)}

@app.get("/api/orders/{order_id}")
def get_order(order_id: str, user = Depends(get_current_user)):
    order = orders_col.find_one({"_id": ObjectId(order_id), "userId": user["id"]})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return doc_to_dict(order)

@app.get("/api/admin/orders")
def get_all_orders(page: int = 1, limit: int = 20, status: Optional[str] = None, admin = Depends(require_admin)):
    query = {}
    if status:
        query["orderStatus"] = status
    total = orders_col.count_documents(query)
    orders = list(orders_col.find(query).sort("createdAt", pymongo.DESCENDING).skip((page-1)*limit).limit(limit))
    return {"orders": docs_to_list(orders), "total": total}

@app.put("/api/admin/orders/{order_id}")
def update_order_status(order_id: str, data: dict, admin = Depends(require_admin)):
    orders_col.update_one({"_id": ObjectId(order_id)}, {"$set": {"orderStatus": data.get("orderStatus"), "updatedAt": datetime.now(timezone.utc)}})
    return doc_to_dict(orders_col.find_one({"_id": ObjectId(order_id)}))

# ─── Blog Routes ─────────────────────────────────────────────────────────────────
class BlogCreate(BaseModel):
    title: str
    content: str
    image: Optional[str] = None
    tags: Optional[List[str]] = []
    seoTitle: Optional[str] = None
    seoDescription: Optional[str] = None
    isPublished: Optional[bool] = False

@app.get("/api/blog")
def get_blogs(page: int = 1, limit: int = 9, tag: Optional[str] = None):
    query = {"isPublished": True}
    if tag:
        query["tags"] = tag
    total = blogs_col.count_documents(query)
    blogs = list(blogs_col.find(query).sort("publishedAt", pymongo.DESCENDING).skip((page-1)*limit).limit(limit))
    return {"blogs": docs_to_list(blogs), "total": total, "page": page, "pages": (total + limit - 1) // limit}

@app.get("/api/blog/{slug}")
def get_blog(slug: str):
    blog = blogs_col.find_one({"slug": slug, "isPublished": True})
    if not blog:
        try:
            blog = blogs_col.find_one({"_id": ObjectId(slug)})
        except Exception:
            pass
    if not blog:
        raise HTTPException(status_code=404, detail="Blog not found")
    return doc_to_dict(blog)

@app.post("/api/admin/blog")
def create_blog(blog: BlogCreate, admin = Depends(require_admin)):
    b = blog.dict()
    base_slug = generate_slug(blog.title)
    b["slug"] = base_slug + "-" + "".join(random.choices(string.digits, k=4))
    b["author"] = admin.get("name", "Admin")
    b["publishedAt"] = datetime.now(timezone.utc) if blog.isPublished else None
    b["createdAt"] = datetime.now(timezone.utc)
    result = blogs_col.insert_one(b)
    return doc_to_dict(blogs_col.find_one({"_id": result.inserted_id}))

@app.put("/api/admin/blog/{blog_id}")
def update_blog(blog_id: str, blog: BlogCreate, admin = Depends(require_admin)):
    b = blog.dict()
    b["updatedAt"] = datetime.now(timezone.utc)
    if blog.isPublished:
        existing = blogs_col.find_one({"_id": ObjectId(blog_id)})
        if existing and not existing.get("publishedAt"):
            b["publishedAt"] = datetime.now(timezone.utc)
    blogs_col.update_one({"_id": ObjectId(blog_id)}, {"$set": b})
    return doc_to_dict(blogs_col.find_one({"_id": ObjectId(blog_id)}))

@app.delete("/api/admin/blog/{blog_id}")
def delete_blog(blog_id: str, admin = Depends(require_admin)):
    blogs_col.delete_one({"_id": ObjectId(blog_id)})
    return {"message": "Blog deleted"}

@app.get("/api/admin/blog")
def get_all_blogs(page: int = 1, limit: int = 20, admin = Depends(require_admin)):
    total = blogs_col.count_documents({})
    blogs = list(blogs_col.find({}).sort("createdAt", pymongo.DESCENDING).skip((page-1)*limit).limit(limit))
    return {"blogs": docs_to_list(blogs), "total": total}

# ─── Reviews Routes ─────────────────────────────────────────────────────────────────
class ReviewCreate(BaseModel):
    productId: Optional[str] = None
    serviceId: Optional[str] = None
    rating: int
    comment: str

@app.post("/api/reviews")
def create_review(review: ReviewCreate, user = Depends(get_current_user)):
    r = review.dict()
    r["userId"] = user["id"]
    r["userName"] = user.get("name", "Anonymous")
    r["isApproved"] = False
    r["createdAt"] = datetime.now(timezone.utc)
    result = reviews_col.insert_one(r)
    return doc_to_dict(reviews_col.find_one({"_id": result.inserted_id}))

@app.get("/api/reviews")
def get_reviews(approved: bool = True, limit: int = 20, productId: Optional[str] = None):
    query = {"isApproved": approved}
    if productId:
        query["productId"] = productId
    reviews = list(reviews_col.find(query).sort("createdAt", pymongo.DESCENDING).limit(limit))
    return {"reviews": docs_to_list(reviews)}

@app.get("/api/admin/reviews")
def get_all_reviews(admin = Depends(require_admin)):
    reviews = list(reviews_col.find({}).sort("createdAt", pymongo.DESCENDING).limit(100))
    return {"reviews": docs_to_list(reviews)}

@app.put("/api/admin/reviews/{review_id}/approve")
def approve_review(review_id: str, admin = Depends(require_admin)):
    reviews_col.update_one({"_id": ObjectId(review_id)}, {"$set": {"isApproved": True}})
    return {"message": "Approved"}

@app.delete("/api/admin/reviews/{review_id}")
def delete_review(review_id: str, admin = Depends(require_admin)):
    reviews_col.delete_one({"_id": ObjectId(review_id)})
    return {"message": "Deleted"}

# ─── Home/Hero Routes ─────────────────────────────────────────────────────────────
@app.get("/api/home")
def get_home_data():
    cached = cache_get("home_data")
    if cached:
        return cached

    hero = list(hero_col.find({"isActive": True}).sort("order", 1).limit(3))
    services = list(services_col.find({"isActive": True, "isFeatured": True}).limit(6))
    products = list(products_col.find({"isActive": True, "isFeatured": True}).limit(8))
    reviews = list(reviews_col.find({"isApproved": True}).limit(6))
    blogs = list(blogs_col.find({"isPublished": True}).sort("publishedAt", -1).limit(3))

    result = {
        "hero": docs_to_list(hero),
        "featuredServices": docs_to_list(services),
        "featuredProducts": docs_to_list(products),
        "reviews": docs_to_list(reviews),
        "latestBlogs": docs_to_list(blogs)
    }
    cache_set("home_data", result, 300)
    return result

@app.post("/api/admin/hero")
def create_hero(data: dict, admin = Depends(require_admin)):
    data["isActive"] = True
    data["createdAt"] = datetime.now(timezone.utc)
    result = hero_col.insert_one(data)
    cache_delete_pattern("home_data")
    return doc_to_dict(hero_col.find_one({"_id": result.inserted_id}))

@app.put("/api/admin/hero/{hero_id}")
def update_hero(hero_id: str, data: dict, admin = Depends(require_admin)):
    data["updatedAt"] = datetime.now(timezone.utc)
    hero_col.update_one({"_id": ObjectId(hero_id)}, {"$set": data})
    cache_delete_pattern("home_data")
    return doc_to_dict(hero_col.find_one({"_id": ObjectId(hero_id)}))

@app.get("/api/admin/hero")
def get_hero_banners(admin = Depends(require_admin)):
    heroes = list(hero_col.find({}).sort("order", 1))
    return {"heroes": docs_to_list(heroes)}

# ─── Admin Routes ────────────────────────────────────────────────────────────────
@app.get("/api/admin/dashboard")
def get_dashboard(admin = Depends(require_admin)):
    total_orders = orders_col.count_documents({})
    total_revenue = sum(o.get("totalAmount", 0) for o in orders_col.find({}, {"totalAmount": 1}))
    total_products = products_col.count_documents({"isActive": True})
    total_users = users_col.count_documents({})
    total_bookings = bookings_col.count_documents({})
    pending_bookings = bookings_col.count_documents({"status": "pending"})
    recent_orders = list(orders_col.find({}).sort("createdAt", -1).limit(5))
    recent_bookings = list(bookings_col.find({}).sort("createdAt", -1).limit(5))

    return {
        "stats": {
            "totalOrders": total_orders,
            "totalRevenue": total_revenue,
            "totalProducts": total_products,
            "totalUsers": total_users,
            "totalBookings": total_bookings,
            "pendingBookings": pending_bookings
        },
        "recentOrders": docs_to_list(recent_orders),
        "recentBookings": docs_to_list(recent_bookings)
    }

@app.get("/api/admin/customers")
def get_customers(page: int = 1, limit: int = 20, admin = Depends(require_admin)):
    total = users_col.count_documents({})
    users = list(users_col.find({}, {"password": 0}).sort("createdAt", -1).skip((page-1)*limit).limit(limit))
    return {"customers": docs_to_list(users), "total": total}

# ─── Upload Routes ────────────────────────────────────────────────────────────────
@app.get("/api/cloudinary/signature")
def get_upload_signature(
    resource_type: str = "image",
    folder: str = "pana-south-paws/uploads"
):
    timestamp = int(time.time())
    params = {"timestamp": timestamp, "folder": folder, "resource_type": resource_type}
    signature = cloudinary.utils.api_sign_request(params, os.getenv("CLOUDINARY_API_SECRET"))
    return {
        "signature": signature,
        "timestamp": timestamp,
        "cloud_name": os.getenv("CLOUDINARY_CLOUD_NAME"),
        "api_key": os.getenv("CLOUDINARY_API_KEY"),
        "folder": folder,
        "resource_type": resource_type
    }

@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...), folder: str = Form("pana-south-paws/uploads"), admin = Depends(require_admin)):
    contents = await file.read()
    result = cloudinary.uploader.upload(
        contents,
        folder=folder,
        resource_type="auto"
    )
    return {"url": result["secure_url"], "public_id": result["public_id"]}

# ─── Payment Routes (Mock Razorpay) ─────────────────────────────────────────────────
class RazorpayOrderRequest(BaseModel):
    amount: float
    currency: str = "INR"

@app.post("/api/payment/create-order")
def create_payment_order(req: RazorpayOrderRequest, user = Depends(get_current_user)):
    mock_order_id = "order_" + "".join(random.choices(string.ascii_letters + string.digits, k=14))
    return {
        "orderId": mock_order_id,
        "amount": int(req.amount * 100),
        "currency": req.currency,
        "keyId": "rzp_test_mock_key",
        "status": "created"
    }

@app.post("/api/payment/verify")
def verify_payment(data: dict, user = Depends(get_current_user)):
    return {"verified": True, "paymentId": data.get("razorpayPaymentId", "mock_" + "".join(random.choices(string.digits, k=10)))}

# ─── Settings Routes ─────────────────────────────────────────────────────────────────
@app.get("/api/settings/about")
def get_about():
    setting = settings_col.find_one({"key": "about"})
    if not setting:
        return {"content": "Pana South Paws is a premier pet care service in Bengaluru.", "title": "About Us"}
    return setting.get("value", {})

@app.put("/api/admin/settings/about")
def update_about(data: dict, admin = Depends(require_admin)):
    settings_col.update_one({"key": "about"}, {"$set": {"value": data, "key": "about"}}, upsert=True)
    return {"message": "Updated"}

@app.get("/api/settings/contact")
def get_contact():
    setting = settings_col.find_one({"key": "contact"})
    if not setting:
        return {
            "phones": ["6361750237", "9380205011"],
            "email": "info@panasouthpaws.com",
            "address": "B.K Residency, 38, 3rd Cross, Doddakammanahalli Bannerghatta, Gottigere Main Rd, SOS Post, Doddakammanahalli, Bengaluru, Karnataka 560076",
            "whatsapp": "6361750237"
        }
    return setting.get("value", {})

# ─── Health Check ─────────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok", "service": "Pana South Paws API"}

# ─── Seed Data ────────────────────────────────────────────────────────────────────
@app.post("/api/seed")
def seed_data():
    # Admin user
    if not users_col.find_one({"email": "admin@panasouthpaws.com"}):
        users_col.insert_one({
            "name": "Admin",
            "email": "admin@panasouthpaws.com",
            "password": hash_password("Admin@123"),
            "role": "admin",
            "phone": "6361750237",
            "addresses": [],
            "createdAt": datetime.now(timezone.utc)
        })

    # Hero banner
    if hero_col.count_documents({}) == 0:
        hero_col.insert_many([
            {
                "image": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=1200&q=80",
                "title": "Your Pet Deserves the Best Care",
                "subtitle": "Professional grooming, boarding, training and veterinary services in Bengaluru",
                "buttons": [
                    {"text": "Book a Service", "link": "/services", "variant": "primary"},
                    {"text": "Shop Now", "link": "/shop", "variant": "secondary"}
                ],
                "isActive": True,
                "order": 0,
                "createdAt": datetime.now(timezone.utc)
            }
        ])

    # Services
    if services_col.count_documents({}) == 0:
        service_data = [
            {"title": "Pet Grooming", "serviceType": "grooming", "price": 799, "description": "Professional grooming including bath, haircut, nail trimming, and ear cleaning for your beloved pet.", "image": "https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 90, "features": ["Bath & Dry", "Haircut & Styling", "Nail Trimming", "Ear Cleaning", "Perfume & Bow"], "isFeatured": True},
            {"title": "Pet Vaccination", "serviceType": "vaccination", "price": 499, "description": "Keep your pet healthy with our comprehensive vaccination packages by certified veterinarians.", "image": "https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=600&q=80", "petTypes": ["Dog", "Cat", "Bird"], "duration": 30, "features": ["Core Vaccines", "Health Checkup", "Vaccination Certificate", "Post-vaccine Care Guide"], "isFeatured": True},
            {"title": "Pet Walking", "serviceType": "walking", "price": 299, "description": "Daily walks by trained professionals to keep your pet active and happy.", "image": "https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=600&q=80", "petTypes": ["Dog"], "duration": 45, "features": ["GPS Tracking", "Activity Report", "Trained Handlers", "Group or Solo Walks"], "isFeatured": True},
            {"title": "Pet Training", "serviceType": "training", "price": 1499, "description": "Certified trainers to help your pet learn obedience and social skills.", "image": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 60, "features": ["Obedience Training", "Behaviour Correction", "Socialisation", "Home Visit Available"], "isFeatured": True},
            {"title": "Pet Boarding", "serviceType": "boarding", "price": 899, "description": "Safe, comfortable boarding facility for when you're away. 24/7 care included.", "image": "https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 1440, "features": ["24/7 Supervision", "Play Area", "Meals Included", "Daily Updates", "Vet On Call"], "isFeatured": True},
            {"title": "Pet Sitting", "serviceType": "sitting", "price": 599, "description": "In-home pet sitting so your pet stays in a familiar environment with loving care.", "image": "https://images.unsplash.com/photo-1450778869180-41d0601e046e?w=600&q=80", "petTypes": ["Dog", "Cat", "Bird", "Other"], "duration": 480, "features": ["Home Environment", "Feeding & Medication", "Play & Exercise", "Regular Updates"], "isFeatured": True},
        ]
        for s in service_data:
            s["isActive"] = True
            s["createdAt"] = datetime.now(timezone.utc)
        services_col.insert_many(service_data)

    # Sample products
    if products_col.count_documents({}) == 0:
        product_data = [
            {"title": "Royal Canin Adult Dog Food", "category": "Pet Food", "brand": "Royal Canin", "petType": ["Dog"], "price": 2499, "discountPrice": 2199, "stock": 50, "description": "Complete nutrition for adult dogs. Balanced diet with essential vitamins and minerals.", "images": ["https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=400&q=80"], "isFeatured": True, "ageGroup": "Adult", "isActive": True},
            {"title": "Whiskas Kitten Food", "category": "Pet Food", "brand": "Whiskas", "petType": ["Cat"], "price": 899, "discountPrice": 799, "stock": 30, "description": "Specially formulated for kittens with DHA for brain development.", "images": ["https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=400&q=80"], "isFeatured": True, "ageGroup": "Kitten", "isActive": True},
            {"title": "Dog Grooming Brush", "category": "Grooming", "brand": "FurCare", "petType": ["Dog", "Cat"], "price": 399, "discountPrice": None, "stock": 25, "description": "Premium stainless steel grooming brush to detangle and remove loose fur.", "images": ["https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=400&q=80"], "isFeatured": True, "isActive": True},
            {"title": "Pet Multivitamin Drops", "category": "Medicines", "brand": "VetCare", "petType": ["Dog", "Cat"], "price": 699, "discountPrice": 599, "stock": 40, "description": "Essential vitamins and minerals for overall pet health and immunity.", "images": ["https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=400&q=80"], "isFeatured": True, "isActive": True},
            {"title": "Interactive Dog Toy Set", "category": "Toys", "brand": "PetPlay", "petType": ["Dog"], "price": 599, "discountPrice": 499, "stock": 20, "description": "Set of 5 interactive toys to keep your dog mentally stimulated and entertained.", "images": ["https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=400&q=80"], "isFeatured": True, "isActive": True},
            {"title": "Pedigree Adult Chicken", "category": "Pet Food", "brand": "Pedigree", "petType": ["Dog"], "price": 1599, "discountPrice": 1399, "stock": 45, "description": "Rich in chicken, Pedigree adult food supports strong muscles and healthy coat.", "images": ["https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=400&q=80"], "isFeatured": True, "isActive": True},
            {"title": "Cat Scratching Post", "category": "Accessories", "brand": "KittyWorld", "petType": ["Cat"], "price": 1299, "discountPrice": 999, "stock": 15, "description": "Tall sisal scratching post with hanging toy to keep cats entertained.", "images": ["https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=400&q=80"], "isFeatured": False, "isActive": True},
            {"title": "Pet Hygiene Wipes (50pk)", "category": "Hygiene", "brand": "CleanPaws", "petType": ["Dog", "Cat"], "price": 299, "discountPrice": None, "stock": 60, "description": "Gentle, fragrance-free wipes for quick clean-ups between baths.", "images": ["https://images.unsplash.com/photo-1450778869180-41d0601e046e?w=400&q=80"], "isFeatured": False, "isActive": True},
        ]
        for p in product_data:
            p["slug"] = generate_slug(p["title"]) + "-" + generate_product_code().lower()
            p["productCode"] = generate_product_code()
            p["createdAt"] = datetime.now(timezone.utc)
        products_col.insert_many(product_data)

    # Sample reviews
    if reviews_col.count_documents({}) == 0:
        review_data = [
            {"userName": "Priya Sharma", "rating": 5, "comment": "Excellent grooming service! My golden retriever looks amazing. The staff is so caring and professional.", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
            {"userName": "Rahul Kumar", "rating": 5, "comment": "Best pet boarding in Bengaluru. My dogs were happy and well-cared for during our vacation.", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
            {"userName": "Ananya Reddy", "rating": 4, "comment": "Great training sessions. My Labrador has improved so much with their positive reinforcement methods.", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
            {"userName": "Vikram Singh", "rating": 5, "comment": "Ordered dog food and grooming kit. Arrived in 2 days, excellent quality products at great prices!", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
            {"userName": "Meena Nair", "rating": 5, "comment": "The vaccination service was quick, gentle and very professional. My cat didn't even cry!", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
            {"userName": "Arjun Patel", "rating": 4, "comment": "Pet walking service is amazing. I get daily GPS reports and activity updates. Highly recommend!", "isApproved": True, "createdAt": datetime.now(timezone.utc)},
        ]
        reviews_col.insert_many(review_data)

    # Sample blog posts
    if blogs_col.count_documents({}) == 0:
        blog_data = [
            {
                "title": "Top 5 Tips for Grooming Your Dog at Home",
                "slug": "top-5-tips-grooming-dog-home",
                "content": "Regular grooming is essential for your dog's health. Here are our top tips...",
                "image": "https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=800&q=80",
                "tags": ["grooming", "dog care", "tips"],
                "author": "Admin",
                "isPublished": True,
                "publishedAt": datetime.now(timezone.utc),
                "seoTitle": "Dog Grooming Tips | Pana South Paws",
                "seoDescription": "Expert tips for grooming your dog at home",
                "createdAt": datetime.now(timezone.utc)
            },
            {
                "title": "Essential Vaccines Your Pet Needs in 2025",
                "slug": "essential-pet-vaccines-2025",
                "content": "Vaccination is the most important preventive care for your pet...",
                "image": "https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=800&q=80",
                "tags": ["vaccination", "health", "prevention"],
                "author": "Admin",
                "isPublished": True,
                "publishedAt": datetime.now(timezone.utc),
                "seoTitle": "Pet Vaccination Guide 2025 | Pana South Paws",
                "seoDescription": "Complete guide to pet vaccinations",
                "createdAt": datetime.now(timezone.utc)
            },
            {
                "title": "How to Train Your Dog: A Beginner's Guide",
                "slug": "dog-training-beginners-guide",
                "content": "Training your dog is one of the best investments you can make...",
                "image": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=800&q=80",
                "tags": ["training", "dog", "beginner"],
                "author": "Admin",
                "isPublished": True,
                "publishedAt": datetime.now(timezone.utc),
                "seoTitle": "Dog Training Beginner Guide | Pana South Paws",
                "seoDescription": "Step by step dog training for beginners",
                "createdAt": datetime.now(timezone.utc)
            }
        ]
        blogs_col.insert_many(blog_data)

    cache_delete_pattern("")
    return {"message": "Data seeded successfully"}
