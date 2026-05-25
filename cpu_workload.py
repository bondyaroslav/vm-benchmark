import hashlib
import os

DATA_SIZE_MB = 200
ITERATIONS = 30

def main():
    data = os.urandom(DATA_SIZE_MB * 1024 * 1024)

    for i in range(ITERATIONS):
        result = hashlib.sha256(data).hexdigest()

    print(f"done: {result[:16]}...")

if __name__ == "__main__":
    main()
