import os
from dotenv import load_dotenv

load_dotenv()  # load .env

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:YwcInfgrF4nX4HLq@db.tphfozunbnanoenjwmbc.supabase.co:5432/buddy_db"
)

SECRET_KEY = os.getenv("SECRET_KEY", "supersecretkey")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is not set in .env")
