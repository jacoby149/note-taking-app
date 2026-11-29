"""Business logic, separated from HTTP concerns (`routes/`) and storage
(`models/`).

Services take a `db` session as their first argument and raise domain errors
(`errors.py`) instead of HTTP exceptions — `main.py` maps those to status codes.
"""
