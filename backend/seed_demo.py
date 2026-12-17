from app.main import _seed
from app.demo_data import DATASET_NOTICE

if __name__ == "__main__":
    _seed()
    print(DATASET_NOTICE)
    print("Demo accounts are created from SEED_ADMIN_* and SEED_FARMER_* environment variables.")
