"""Interactive CLI for creating local admin and user accounts."""
import argparse
import getpass
import sys

from app.auth import hash_password, USERNAME_PATTERN
from app.auth_db import create_user


def main():
    parser = argparse.ArgumentParser(description="Create a local knowledge-assistant account.")
    parser.add_argument("--username", required=True, help="3-64 characters: letters, numbers, dot, dash, underscore")
    parser.add_argument("--role", required=True, choices=("admin", "user"))
    args = parser.parse_args()
    if not USERNAME_PATTERN.fullmatch(args.username):
        parser.error("username must be 3-64 letters, numbers, dots, dashes, or underscores")
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if len(password) < 12 or len(password) > 1024:
        print("Password must be between 12 and 1,024 characters.", file=sys.stderr)
        return 2
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 2
    try:
        create_user(args.username, hash_password(password), args.role)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    except Exception:
        print("Authentication database is unavailable.", file=sys.stderr)
        return 1
    print(f"Created {args.role} account '{args.username}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
