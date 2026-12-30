"""How accounts are listed in the dashboard: named by UID, lowest UID first, "main" selected by default."""
from __future__ import annotations

import pandas as pd


def uid_names(df: pd.DataFrame) -> dict:
    """account -> "UID <uid>"; the internal name is kept when the data has no readable UID."""
    names = {}
    for account in df["account"].dropna().unique():
        uid = df.loc[df["account"] == account, "uid"].dropna() if "uid" in df else []
        if len(uid):
            value = uid.iloc[0]
            names[account] = f"UID {int(value) if isinstance(value, float) else value}"
        else:
            names[account] = str(account)
    return names


def by_uid(names) -> list:
    """Sort "UID <n>" labels by number; shorter numbers are lower."""
    return sorted(names, key=lambda n: (len(str(n)), str(n)))


def ordered_accounts(df: pd.DataFrame) -> tuple:
    """(accounts in UID order, index of the default one) for a selector on the internal account names."""
    names = uid_names(df)
    accounts = sorted(names, key=lambda a: (len(names[a]), names[a]))
    return accounts, accounts.index("main") if "main" in accounts else 0
