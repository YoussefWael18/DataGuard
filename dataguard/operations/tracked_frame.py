"""TrackedFrame: a read-only DataFrame view that records which columns operation code reads."""
from __future__ import annotations

import pandas as pd

# Attributes that expose the whole table at once. Code that uses them can read any
# column without naming it, so the access record is marked incomplete.
_WHOLE_FRAME_ATTRS = frozenset({"values", "to_numpy", "iloc", "loc", "iterrows", "itertuples",
                                "select_dtypes", "apply", "groupby", "to_dict", "to_csv", "to_records",
                                "sample", "describe", "agg", "mean", "sum", "median", "std", "copy"})


class TrackedFrame:
    """Read-only view of a DataFrame that records the columns operation code asks for.

    Explicit column access (tf["x"], tf[["x", "y"]]) is recorded exactly. Whole-table
    access (for example .values or .select_dtypes) cannot be attributed to columns, so
    it sets `whole_frame_access`; the detector treats that as an incomplete record.
    This is an audit of this prototype's own operation code. It is not a sandbox: code
    that reaches the underlying DataFrame some other way is not observed.
    """

    def __init__(self, df) -> None:
        self._df = df
        self.columns_read: set = set()
        self.whole_frame_access = False

    def __getitem__(self, key):
        if isinstance(key, str):
            self.columns_read.add(key)
        elif isinstance(key, (list, tuple, pd.Index)):
            self.columns_read.update(str(k) for k in key)
        else:
            self.whole_frame_access = True
        return self._df[key]

    def __getattr__(self, name):
        if name in _WHOLE_FRAME_ATTRS:
            self.whole_frame_access = True
        return getattr(self._df, name)

    def __len__(self) -> int:
        return len(self._df)

    def access_record(self) -> dict:
        return {"columns": sorted(self.columns_read), "whole_frame": bool(self.whole_frame_access)}
