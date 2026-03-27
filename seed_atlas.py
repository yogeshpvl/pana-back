"""
Seed script to populate MongoDB Atlas with initial data.
Run this once after deploying to Render:
  python seed_atlas.py
"""
import os
import asyncio
import certifi
from motor.motor_asyncio import AsyncIOMotorClient
from passlib.context import CryptContext
from datetime import datetime, timezone

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

MONGO_URL = os.environ.get("MONGO_URL", "mongodb+srv://pana:pana@cluster0.uoey6xl.mongodb.net/pana_south_paws?retryWrites=true&w=majority")
DB_NAME = os.environ.get("DB_NAME", "pana_south_paws")

# Initial Data
ADMIN_USER = {
    "name": "Admin",
    "email": "admin@panasouthpaws.com",
    "password": pwd_context.hash("Admin@123"),
    "role": "admin",
    "phone": "6361750237",
    "addresses": [],
    "createdAt": datetime.now(timezone.utc)
}

SERVICES = [
    {"title": "Pet Grooming", "serviceType": "grooming", "price": 799, "description": "Professional grooming including bath, haircut, nail trimming, and ear cleaning for your beloved pet.", "image": "https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 90, "features": ["Bath & Dry", "Haircut & Styling", "Nail Trimming", "Ear Cleaning", "Perfume & Bow"], "isFeatured": True, "isActive": True},
    {"title": "Pet Vaccination", "serviceType": "vaccination", "price": 499, "description": "Keep your pet healthy with our comprehensive vaccination packages by certified veterinarians.", "image": "https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=600&q=80", "petTypes": ["Dog", "Cat", "Bird"], "duration": 30, "features": ["Core Vaccines", "Health Checkup", "Vaccination Certificate", "Post-vaccine Care Guide"], "isFeatured": True, "isActive": True},
    {"title": "Pet Walking", "serviceType": "walking", "price": 299, "description": "Daily walks by trained professionals to keep your pet active and happy.", "image": "https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=600&q=80", "petTypes": ["Dog"], "duration": 45, "features": ["GPS Tracking", "Activity Report", "Trained Handlers", "Group or Solo Walks"], "isFeatured": True, "isActive": True},
    {"title": "Pet Training", "serviceType": "training", "price": 1499, "description": "Certified trainers to help your pet learn obedience and social skills.", "image": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 60, "features": ["Obedience Training", "Behaviour Correction", "Socialisation", "Home Visit Available"], "isFeatured": True, "isActive": True},
    {"title": "Pet Boarding", "serviceType": "boarding", "price": 899, "description": "Safe, comfortable boarding facility for when you're away. 24/7 care included.", "image": "https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=600&q=80", "petTypes": ["Dog", "Cat"], "duration": 1440, "features": ["24/7 Supervision", "Play Area", "Meals Included", "Daily Updates", "Vet On Call"], "isFeatured": True, "isActive": True},
    {"title": "Pet Sitting", "serviceType": "sitting", "price": 599, "description": "In-home pet sitting so your pet stays in a familiar environment with loving care.", "image": "https://images.unsplash.com/photo-1450778869180-41d0601e046e?w=600&q=80", "petTypes": ["Dog", "Cat", "Bird", "Other"], "duration": 480, "features": ["Home Environment", "Feeding & Medication", "Play & Exercise", "Regular Updates"], "isFeatured": True, "isActive": True},
]

PRODUCTS = [
    {"title": "Royal Canin Adult Dog Food", "category": "Pet Food", "brand": "Royal Canin", "petType": ["Dog"], "price": 2499, "discountPrice": 2199, "stock": 50, "description": "Complete nutrition for adult dogs. Balanced diet with essential vitamins and minerals.", "images": ["https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=400&q=80"], "isFeatured": True, "ageGroup": "Adult", "isActive": True, "slug": "royal-canin-adult-dog-food", "productCode": "P5SLBT2"},
    {"title": "Whiskas Kitten Food", "category": "Pet Food", "brand": "Whiskas", "petType": ["Cat"], "price": 899, "discountPrice": 799, "stock": 30, "description": "Specially formulated for kittens with DHA for brain development.", "images": ["https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=400&q=80"], "isFeatured": True, "ageGroup": "Kitten", "isActive": True, "slug": "whiskas-kitten-food", "productCode": "PQSHANF"},
    {"title": "Dog Grooming Brush", "category": "Grooming", "brand": "FurCare", "petType": ["Dog", "Cat"], "price": 399, "discountPrice": None, "stock": 25, "description": "Premium stainless steel grooming brush to detangle and remove loose fur.", "images": ["https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=400&q=80"], "isFeatured": True, "isActive": True, "slug": "dog-grooming-brush", "productCode": "P6ZEHQN"},
    {"title": "Pet Multivitamin Drops", "category": "Medicines", "brand": "VetCare", "petType": ["Dog", "Cat"], "price": 699, "discountPrice": 599, "stock": 40, "description": "Essential vitamins and minerals for overall pet health and immunity.", "images": ["https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=400&q=80"], "isFeatured": True, "isActive": True, "slug": "pet-multivitamin-drops", "productCode": "P8PE89M"},
    {"title": "Interactive Dog Toy Set", "category": "Toys", "brand": "PetPlay", "petType": ["Dog"], "price": 599, "discountPrice": 499, "stock": 20, "description": "Set of 5 interactive toys to keep your dog mentally stimulated and entertained.", "images": ["https://images.unsplash.com/photo-1601758124510-52d02ddb7cbd?w=400&q=80"], "isFeatured": True, "isActive": True, "slug": "interactive-dog-toy-set", "productCode": "P9EVEK3"},
    {"title": "Pedigree Adult Chicken", "category": "Pet Food", "brand": "Pedigree", "petType": ["Dog"], "price": 1599, "discountPrice": 1399, "stock": 45, "description": "Rich in chicken, Pedigree adult food supports strong muscles and healthy coat.", "images": ["https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=400&q=80"], "isFeatured": True, "isActive": True, "slug": "pedigree-adult-chicken", "productCode": "P4BGUPM"},
    {"title": "Cat Scratching Post", "category": "Accessories", "brand": "KittyWorld", "petType": ["Cat"], "price": 1299, "discountPrice": 999, "stock": 15, "description": "Tall sisal scratching post with hanging toy to keep cats entertained.", "images": ["https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=400&q=80"], "isFeatured": False, "isActive": True, "slug": "cat-scratching-post", "productCode": "PO00KCT"},
    {"title": "Pet Hygiene Wipes (50pk)", "category": "Hygiene", "brand": "CleanPaws", "petType": ["Dog", "Cat"], "price": 299, "discountPrice": None, "stock": 60, "description": "Gentle, fragrance-free wipes for quick clean-ups between baths.", "images": ["https://images.unsplash.com/photo-1450778869180-41d0601e046e?w=400&q=80"], "isFeatured": False, "isActive": True, "slug": "pet-hygiene-wipes", "productCode": "PPGJDWZ"},
]

REVIEWS = [
    {"userName": "Priya Sharma", "rating": 5, "comment": "Excellent grooming service! My golden retriever looks amazing. The staff is so caring and professional.", "isApproved": True},
    {"userName": "Rahul Kumar", "rating": 5, "comment": "Best pet boarding in Bengaluru. My dogs were happy and well-cared for during our vacation.", "isApproved": True},
    {"userName": "Ananya Reddy", "rating": 4, "comment": "Great training sessions. My Labrador has improved so much with their positive reinforcement methods.", "isApproved": True},
    {"userName": "Vikram Singh", "rating": 5, "comment": "Ordered dog food and grooming kit. Arrived in 2 days, excellent quality products at great prices!", "isApproved": True},
    {"userName": "Meena Nair", "rating": 5, "comment": "The vaccination service was quick, gentle and very professional. My cat didn't even cry!", "isApproved": True},
    {"userName": "Arjun Patel", "rating": 4, "comment": "Pet walking service is amazing. I get daily GPS reports and activity updates. Highly recommend!", "isApproved": True},
]

BLOGS = [
    {"title": "Top 5 Tips for Grooming Your Dog at Home", "slug": "top-5-tips-grooming-dog-home", "content": "Regular grooming is essential for your dog's health. Here are our top tips...", "image": "https://images.unsplash.com/photo-1548802673-380ab8ebc7b7?w=800&q=80", "tags": ["grooming", "dog care", "tips"], "author": "Admin", "isPublished": True, "seoTitle": "Dog Grooming Tips | Pana South Paws", "seoDescription": "Expert tips for grooming your dog at home"},
    {"title": "Essential Vaccines Your Pet Needs in 2025", "slug": "essential-pet-vaccines-2025", "content": "Vaccination is the most important preventive care for your pet...", "image": "https://images.unsplash.com/photo-1628009368231-7bb7cfcb0def?w=800&q=80", "tags": ["vaccination", "health", "prevention"], "author": "Admin", "isPublished": True, "seoTitle": "Pet Vaccination Guide 2025 | Pana South Paws", "seoDescription": "Complete guide to pet vaccinations"},
    {"title": "How to Train Your Dog: A Beginner's Guide", "slug": "dog-training-beginners-guide", "content": "Training your dog is one of the best investments you can make...", "image": "https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=800&q=80", "tags": ["training", "dog", "beginner"], "author": "Admin", "isPublished": True, "seoTitle": "Dog Training Beginner Guide | Pana South Paws", "seoDescription": "Step by step dog training for beginners"},
]


async def seed_database():
    print(f"Connecting to MongoDB Atlas...")
    # Use certifi for SSL certificate verification
    client = AsyncIOMotorClient(MONGO_URL, tlsCAFile=certifi.where())
    db = client[DB_NAME]
    
    try:
        # Test connection
        await client.admin.command('ping')
        print("Connected to MongoDB Atlas!")
    except Exception as e:
        print(f"Connection failed: {e}")
        return

    # Check if already seeded
    existing_admin = await db.users.find_one({"email": "admin@panasouthpaws.com"})
    if existing_admin:
        print("Database already seeded! Skipping...")
        return

    print("Seeding database...")
    
    # Seed Users
    await db.users.insert_one(ADMIN_USER)
    print("  Admin user created")
    
    # Seed Services
    for s in SERVICES:
        s["createdAt"] = datetime.now(timezone.utc)
    await db.services.insert_many(SERVICES)
    print(f"  {len(SERVICES)} services created")
    
    # Seed Products
    for p in PRODUCTS:
        p["createdAt"] = datetime.now(timezone.utc)
    await db.products.insert_many(PRODUCTS)
    print(f"  {len(PRODUCTS)} products created")
    
    # Seed Reviews
    for r in REVIEWS:
        r["createdAt"] = datetime.now(timezone.utc)
    await db.reviews.insert_many(REVIEWS)
    print(f"  {len(REVIEWS)} reviews created")
    
    # Seed Blogs
    for b in BLOGS:
        b["createdAt"] = datetime.now(timezone.utc)
        b["publishedAt"] = datetime.now(timezone.utc)
    await db.blogs.insert_many(BLOGS)
    print(f"  {len(BLOGS)} blog posts created")
    
    print("\nDatabase seeded successfully!")
    print("\nAdmin Credentials:")
    print("  Email: admin@panasouthpaws.com")
    print("  Password: Admin@123")


if __name__ == "__main__":
    asyncio.run(seed_database())
