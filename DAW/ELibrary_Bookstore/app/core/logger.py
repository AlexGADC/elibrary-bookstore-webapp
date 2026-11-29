import logging
import os

LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

file_handler = logging.FileHandler(f"{LOG_DIR}/activity.log", encoding="utf-8")
file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))

logger = logging.getLogger("elibrary_logger")
logger.setLevel(logging.INFO)
logger.addHandler(file_handler)
logger.propagate = False
