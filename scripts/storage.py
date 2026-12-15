"""Initialize or import one account into PostgreSQL. No field data is printed."""
import argparse
from utils import config  # Load .env before selecting an account.
from utils.accounts import account_scope, configured_accounts
from utils.storage import initialize, migrate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "preview", "import"])
    parser.add_argument("--account")
    args = parser.parse_args()
    if args.command == "init":
        initialize()
        print("Workspace table ready.")
        return
    accounts = configured_accounts()
    if (accounts and args.account not in accounts) or (not accounts and args.account):
        parser.error("Select one configured account in shared mode only.")
    with account_scope(args.account):
        print(args.command, migrate(apply=args.command == "import"))


if __name__ == "__main__":
    main()
